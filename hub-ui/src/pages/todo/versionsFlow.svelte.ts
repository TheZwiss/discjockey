// What "Wrong song?" / "Find a version" holds while it is open: the search's answer, the preview clip that loads or
// plays, and the download the dialog started. The dialog draws it; what a version says and offers is the engine's.
import { api, runJob, type JobOutcome } from '$lib/bridge/client';
import type { Action, Candidate, Candidates, Fail, TrackDetail } from '$lib/bridge/types';
import { confirm } from '$lib/components/confirm';
import { latestOnly } from '$lib/latest';
import { CANT_PLAY, claimSound, releaseSound } from '$lib/stores/player';
import { NONE_CONFIRM } from './candidates';

/** A preview stops here, whatever the length of the file it is cut from. */
const CLIP_S = 20;

export class VersionsFlow {
  res = $state<Candidates | null>(null);
  problem = $state<Fail | null>(null);
  searching = $state(false);
  job = $state<'use' | 'link' | 'none' | null>(null);
  usingKey = $state<string | null>(null);
  message = $state<string | null>(null);
  link = $state('');
  previewKey = $state<string | null>(null);     // preview being fetched
  playingKey = $state<string | null>(null);     // preview playing now
  private gone = $state.raw(new Set<string>()); // DRM-protected: taken off the list (the backend remembers them)

  // The clips have their own element, not the player's: a clip pauses a queue (claimSound) and the queue's track
  // keeps its place, which swapping the shared element's src would lose.
  private readonly sound = Symbol('clip');
  private clip: HTMLAudioElement | null = null;
  private asked = latestOnly();                 // the preview whose answer may still start playing

  /** `track`: the song the dialog is for (the page keys the dialog by it, so it never becomes another song). */
  constructor(private readonly track: () => TrackDetail) {}

  get shown(): Candidate[] {
    return this.res ? this.res.candidates.filter((c) => !this.gone.has(c.key)) : [];
  }

  /** The list has no row: nothing was found, or the last one was just refused as protected. */
  get nothingListed(): boolean {
    return !this.shown.length;
  }

  /** Whether "None of these" (the song's `reject_current`) is off: the engine blocks it, or a download runs. */
  noneOff(a: Action): boolean {
    return a.blocked || (this.job !== null && this.job !== 'none');
  }

  async search(): Promise<void> {
    this.searching = true;
    this.problem = null;
    const r = await api.search_candidates(this.track().track_id);
    this.searching = false;
    if (r.ok) this.res = r; else this.problem = r;
  }

  /** Called whenever "may the network be read" changes, the first time included: searches when the dialog opens, and
   *  again when a sync that blocked the search has finished. Reads the flow's state, so call it untracked. */
  searchWhen(allowed: boolean): void {
    if (allowed && !this.res && !this.searching && (!this.problem || this.problem.kind === 'sync_running')) {
      void this.search();
    }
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
    const r = await api.preview(this.track().track_id, c);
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
    if (!o.ok) this.message = o.message || o.said.title_text;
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
    const t = this.track();
    return this.after(await runJob(api.use_candidate(t.track_id, c, t.rev), { quiet: true }));
  }

  async useLink(): Promise<boolean> {
    if (!this.link.trim()) return false;
    this.begin('link');
    const t = this.track();
    return this.after(await runJob(api.use_link(t.track_id, this.link.trim(), t.rev), { quiet: true }));
  }

  /** "None of these": asks first. */
  async none(): Promise<boolean> {
    if (!(await confirm(NONE_CONFIRM))) return false;
    this.begin('none');
    const t = this.track();
    return this.after(await runJob(api.reject_current(t.track_id, t.rev), { quiet: true }));
  }
}
