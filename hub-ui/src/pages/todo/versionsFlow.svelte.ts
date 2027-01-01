// What "Wrong song?" / "Find a version" holds while it is open: the song as it is now, the search's answer, the preview
// clip that loads or plays, and the question or download the dialog started. The dialog draws it; what a song or a
// version says and offers is the engine's.
import { api, runJob, type JobOutcome } from '$lib/bridge/client';
import type { Action, Candidate, Candidates, Fail, TrackDetail } from '$lib/bridge/types';
import { confirm } from '$lib/components/confirm';
import { latestOnly } from '$lib/latest';
import { CANT_PLAY, claimSound, releaseSound } from '$lib/stores/player';

/** A preview stops here, whatever the length of the file it is cut from. */
const CLIP_S = 20;

export class VersionsFlow {
  res = $state<Candidates | null>(null);
  problem = $state<Fail | null>(null);
  searching = $state(false);
  job = $state<'use' | 'link' | 'none' | null>(null);
  asking = $state(false);                       // "None of these" is fetching or showing its question
  usingKey = $state<string | null>(null);
  message = $state<string | null>(null);
  link = $state('');
  previewKey = $state<string | null>(null);     // preview being fetched
  playingKey = $state<string | null>(null);     // preview playing now
  private gone = $state.raw(new Set<string>()); // DRM-protected: taken off the list (the backend remembers them)
  private live = $state.raw<TrackDetail | null>(null);  // the song as last read again, null until a change asked for it
  private seen: number | null = null;           // the library's version the song is known at
  private allowed = true;                       // whether the network may be read, as `searchWhen` was last told
  private tried: string | null = null;          // the song's `marks_rev` at the last search
  private rereads = latestOnly();
  private left = false;                         // the dialog is gone

  // The clips have their own element, not the player's: a clip pauses a queue (claimSound) and the queue's track
  // keeps its place, which swapping the shared element's src would lose.
  private readonly sound = Symbol('clip');
  private clip: HTMLAudioElement | null = null;
  private asked = latestOnly();                 // the preview whose answer may still start playing

  /** `opened`: the song the dialog was opened for (the page keys the dialog by it, so it never becomes another song). */
  constructor(private readonly opened: () => TrackDetail) {}

  /** The song as it is now: as the dialog was opened, until a change to the library had it read again. */
  get song(): TrackDetail {
    return this.live ?? this.opened();
  }

  /** Called with the library's version whenever it changes, the first time included (which is the version the song was
   *  opened at): a later one means the song may have changed, so it is read again. Reads the flow's state, so call it
   *  untracked. */
  rereadWhenChanged(version: number): void {
    if (this.seen !== null && version !== this.seen) void this.reread();
    this.seen = version;
  }

  /** The song's buttons and the `rev` they send are then today's, and a change of its marks searches again. A failed
   *  read keeps the song as it was, and only the newest read's answer counts, as long as the dialog is still there. */
  async reread(): Promise<void> {
    const ticket = this.rereads.next();
    const r = await api.track(this.song.track_id);
    if (r.ok && this.rereads.isLatest(ticket) && !this.left) {
      this.live = r.track;
      this.searchIfMarksChanged();
    }
  }

  get shown(): Candidate[] {
    return this.res ? this.res.candidates.filter((c) => !this.gone.has(c.key)) : [];
  }

  /** The list has no row: nothing was found, or the last one was just refused as protected. */
  get nothingListed(): boolean {
    return !this.shown.length;
  }

  /** Whether "None of these" (the song's `reject_current`) is off: the engine blocks it, its question is on the way,
   *  or a download runs. */
  noneOff(a: Action): boolean {
    return a.blocked || this.asking || (this.job !== null && this.job !== 'none');
  }

  /** The list on screen, if there is one, stays until the answer is there; a failed search leaves it. */
  async search(): Promise<void> {
    this.searching = true;
    this.problem = null;
    this.tried = this.song.marks_rev;
    const r = await api.search_candidates(this.song.track_id);
    this.searching = false;
    if (!r.ok) this.problem = r;
    else {
      this.res = r;
      // the clip of a version the list no longer has would play on with no button to stop it
      if (this.playingKey && !this.shown.some((c) => c.key === this.playingKey)) this.stopPreview();
    }
    this.searchIfMarksChanged();                // the song may have changed while it ran
  }

  /** Called whenever "may the network be read" changes, the first time included: searches when the dialog opens, and
   *  when a sync that blocked a search, or changed the song's marks, has finished. Reads the flow's state, so call it
   *  untracked. */
  searchWhen(allowed: boolean): void {
    this.allowed = allowed;
    if (!allowed || this.searching) return;
    if (this.problem?.kind === 'sync_running' || (!this.res && !this.problem)) void this.search();
    else this.searchIfMarksChanged();
  }

  /** The list's "current version" and "turned down" are old once the song's `marks_rev` is another than the list's: it
   *  is then searched again, one more request to Qobuz, so for nothing else. Once for each state of the marks, and never
   *  while a download of the dialog's own runs. */
  private searchIfMarksChanged(): void {
    if (this.left || !this.allowed || this.searching || this.job !== null || !this.res) return;
    const marks = this.song.marks_rev;
    if (marks !== this.res.marks_rev && marks !== this.tried) void this.search();
  }

  stopPreview = (): void => {
    if (this.clip) { this.clip.pause(); this.clip.removeAttribute('src'); this.clip.load(); }
    this.playingKey = null;
    releaseSound(this.sound);
  };

  /** Silence: the clip that plays stops, and the one still being fetched never starts. */
  hush(): void {
    this.asked.next();
    this.previewKey = null;
    this.stopPreview();
  }

  /** The dialog is gone: silence, and an answer still on its way neither asks nor changes anything. */
  leave(): void {
    this.left = true;
    this.hush();
  }

  private clipElement(): HTMLAudioElement {
    if (this.clip) return this.clip;
    const el = new Audio();
    el.addEventListener('timeupdate', () => { if (el.currentTime >= CLIP_S) this.stopPreview(); });
    el.addEventListener('ended', this.stopPreview);
    el.addEventListener('error', () => { if (this.playingKey) { this.message = CANT_PLAY; this.stopPreview(); } });
    return (this.clip = el);
  }

  private drop(key: string): void {
    this.gone = new Set([...this.gone, key]);
  }

  async preview(c: Candidate): Promise<void> {
    if (this.playingKey === c.key) { this.stopPreview(); return; }
    this.message = null;
    this.previewKey = c.key;
    const ticket = this.asked.next();
    const r = await api.preview(this.song.track_id, c);
    if (!r.ok && r.kind === 'protected') this.drop(c.key);   // whether or not anybody still waits for it
    if (!this.asked.isLatest(ticket)) return;
    this.previewKey = null;
    if (!r.ok) { this.message = r.message; return; }
    claimSound(this.sound, this.stopPreview);
    const el = this.clipElement();
    this.playingKey = c.key;
    el.src = r.url;
    el.play().catch(() => { if (this.playingKey === c.key) { this.message = CANT_PLAY; this.stopPreview(); } });
  }

  private after(o: JobOutcome<unknown>): boolean {
    if (!o.ok && o.kind === 'protected' && this.usingKey) this.drop(this.usingKey);
    this.job = null;
    this.usingKey = null;
    if (!o.ok) {
      this.message = o.message || o.said.title_text;
      this.searchIfMarksChanged();              // one that ended well closes the dialog instead
    }
    return o.ok;
  }

  private begin(job: 'use' | 'link' | 'none'): void {
    this.hush();
    this.message = null;
    this.job = job;
  }

  // The three downloads and decisions answer whether they ended well: the dialog then closes (the success toast comes
  // from runJob, the page re-fetches), else it stays and says why.

  async use(c: Candidate): Promise<boolean> {
    this.begin('use');
    this.usingKey = c.key;
    const s = this.song;
    return this.after(await runJob(api.use_candidate(s.track_id, c, s.rev), { quiet: true }));
  }

  async useLink(): Promise<boolean> {
    if (!this.link.trim()) return false;
    this.begin('link');
    const s = this.song;
    return this.after(await runJob(api.use_link(s.track_id, this.link.trim(), s.rev), { quiet: true }));
  }

  /** "None of these": the engine's question first, its refusal said in the dialog instead. Nothing is asked once the
   *  dialog is gone or while a download of its own runs. The change runs on the song the question was asked about (the
   *  dry run's `rev`), never on a later one. */
  async none(): Promise<boolean> {
    if (this.asking) return false;
    this.asking = true;
    this.message = null;
    const id = this.song.track_id;
    const p = await api.reject_preview(id);
    let rev: string | null = null;              // set by a yes to the question about that state of the song
    if (!this.left && this.job === null) {
      if (!p.ok) this.message = p.message;
      else if (await confirm(p.confirm)) rev = p.rev;
    }
    this.asking = false;
    if (rev === null) return false;
    this.begin('none');
    return this.after(await runJob(api.reject_current(id, rev), { quiet: true }));
  }
}
