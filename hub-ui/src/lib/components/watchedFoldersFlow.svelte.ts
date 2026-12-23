// The watched folders' controller (plan library stage 4, I11), shared by Settings → Watched folders and Setup's
// "Your existing music": the only part of them that talks to the bridge. The blocks (WatchedFolderList,
// ImportCard, UnreadableList) render from what it holds: the folders (`data`) and the import card (`status`, the
// engine's `import_status`), read together. The page creates one flow and calls `mount()` once, which reads both and
// reads them again after every finished job and while an import runs (each phase change, and at most once a second
// while it counts), so the rows' counts and the card follow the import. An import another process runs (a Terminal
// `import run`) sends this window no event: the flow reads it again when the hub learns of a holder and once a second
// while the card says one runs, and Stop ends it by the job id the status names.
// Add folder…: the Mac's folder dialog → check_import_folder → its refusal as the line under the button, or
// add_watched_folder, which imports in the same job; the folders it takes over are said with the engine's merge
// lines. The import itself is never started here on its own (D14: the hub starts it); Continue import and Stop are
// the user's.
import { get } from 'svelte/store';
import { api, runJob } from '$lib/bridge/client';
import { onEvent } from '$lib/bridge/events';
import { newerOnly } from '$lib/latest';
import type { Fail, ImportStatus, JobSnap, WatchedFolderRow, WatchedFolders } from '$lib/bridge/types';
import { chooseFolder } from '$lib/musicFolderFlow';
import { filesVersion, hub } from '$lib/stores/hub';
import { confirm, confirmOptions } from './confirm';

/** The line under Add folder…: a refusal (the engine's words) or what the add took over (its merge lines). */
export type AddNote = { tone: 'problem' | 'info'; lines: string[] };

/** How often the rows are read again while an import counts (a phase change reads them at once). */
const REREAD_MS = 1000;

/** The status names a running import that is not this window's own job: no event of the window follows it, so it is read again. */
export function followsForeign(status: ImportStatus | null, job: JobSnap | null): boolean {
  return status?.state === 'running' && status.job_id !== null && status.job_id !== job?.id;
}

export class WatchedFoldersFlow {
  data = $state<WatchedFolders | null>(null);
  /** the import card as the engine says it; read with the folders */
  status = $state<ImportStatus | null>(null);
  error = $state<Fail | null>(null);
  note = $state<AddNote | null>(null);
  /** Add folder… is between the dialog and the add's answer */
  adding = $state(false);
  /** Continue import was pressed and the hub hasn't answered yet */
  starting = $state(false);
  /** the folder whose removal is asked or under way */
  removing = $state<number | null>(null);

  private reads = newerOnly();
  private lastPath: string | null = null;

  /** Reads the folders and the import's status together. An older answer never goes over a newer one; a later read that
   *  is still out drops nothing, since a crate switch waits for this one to show what it stored (`crateSaves`). */
  load = async (): Promise<void> => {
    const t = this.reads.next();
    const [r, s] = await Promise.all([api.watched_folders(), api.import_status()]);
    if (!this.reads.isNewer(t)) return;
    this.reads.applied(t);
    if (r.ok) {
      const { ok: _ok, ...rest } = r;
      this.data = rest;
    }
    if (s.ok) {
      const { ok: _ok, ...rest } = s;
      this.status = rest;
    } else {
      this.status = null;    // an old card beside the error card would say what the import was doing before the read failed
    }
    const failed = r.ok ? (s.ok ? null : s) : r;
    this.error = failed;
  };

  /** Starts reading and following; returns the cleanup. */
  mount(): () => void {
    let phase: string | null = null;
    let lastRead = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const reread = () => { lastRead = Date.now(); timer = null; void this.load(); };
    const offEvents = onEvent((e) => {
      if (e.type === 'JobStarted' && e.kind === 'import') { phase = null; reread(); return; }
      if (e.type !== 'ImportProgress') return;
      if (e.phase !== phase) { phase = e.phase; if (timer) clearTimeout(timer); reread(); return; }
      if (!timer) timer = setTimeout(reread, Math.max(0, REREAD_MS - (Date.now() - lastRead)));
    });
    // filesVersion calls at once (the first read), after every finished job and when a drive comes or goes
    const offData = filesVersion.subscribe(() => void this.load());
    // another process's import: the hub learns of its holder (ConsoleBusy, read here only) and the card follows it
    let holder: string | null | undefined;
    const offHub = hub.subscribe((h) => {
      const now = h.console ? (h.console.job ?? h.console.kind ?? '') : null;
      const changed = holder !== undefined && now !== null && now !== holder;
      holder = now;
      if (changed) reread();
    });
    const follow = setInterval(() => { if (followsForeign(this.status, get(hub).job)) void this.load(); }, REREAD_MS);
    return () => { offEvents(); offData(); offHub(); clearInterval(follow); if (timer) clearTimeout(timer); this.reads.close(); };
  }

  /** Add folder…: pick, check, add (the add starts the import). */
  add = async (): Promise<void> => {
    this.note = null;
    this.adding = true;
    try {
      const picked = await chooseFolder(this.lastPath);
      if (!picked.ok) { this.note = { tone: 'problem', lines: [picked.message] }; return; }
      if (picked.path === null) return;
      this.lastPath = picked.path;
      const c = await api.check_import_folder(picked.path);
      if (!c.ok) { this.note = { tone: 'problem', lines: [c.message] }; return; }
      if (!c.usable) { this.note = { tone: 'problem', lines: [c.message ?? ''] }; return; }
      const r = await api.add_watched_folder(c.path);
      if (!r.ok) { this.note = { tone: 'problem', lines: [r.message] }; return; }
      if (c.merge_hints.length) this.note = { tone: 'info', lines: [...c.merge_hints] };
      await this.load();
    } finally {
      this.adding = false;
    }
  };

  /** Remove: what goes (removal_preview), asked in the dialog with the engine's question; the files themselves stay. */
  remove = async (f: WatchedFolderRow): Promise<void> => {
    if (f.kind !== 'import') return;
    this.note = null;
    this.removing = f.id;
    try {
      const p = await api.removal_preview(f.id);
      if (!p.ok) { this.note = { tone: 'problem', lines: [p.message] }; return; }
      if (!(await confirm(confirmOptions(p.confirm)))) return;
      const r = await runJob(api.remove_watched_folder(f.id), { quiet: true, success: false });
      if (!r.ok && r.kind !== 'stopped') this.note = { tone: 'problem', lines: [r.message] };
      await this.load();
    } finally {
      this.removing = null;
    }
  };

  /** Continue import: the stopped import carries on where it stopped. */
  continueImport = async (): Promise<void> => {
    this.note = null;
    this.starting = true;
    const r = await api.start_import();
    this.starting = false;
    if (!r.ok) this.note = { tone: 'problem', lines: [r.message] };
  };

  /** Stop: the running import's job (this window's or another process's), then the card as the engine says it now. */
  stop = async (): Promise<void> => {
    this.note = null;
    const r = await api.stop(this.status?.job_id ?? undefined);
    if (!r.ok) { this.note = { tone: 'problem', lines: [r.message] }; return; }
    await this.load();    // `stopping` from the engine, or the end it had already reached
  };
}
