// The spectrum pictures of a song's details, on both pages (the Library's and To-do's panels): the file's own and, for
// an upgrade decision, the parked better version's. Each box waits and fails on its own, so one that is still being
// fetched or that couldn't be read says so instead of "No file yet"; a song's picture stays while its next one is
// fetched, and another song's starts empty. A late answer for a box that has moved on is dropped.
import { api } from '$lib/bridge/client';
import type { Spectrum, TrackDetail, Which } from '$lib/bridge/types';

/** One picture box: what is in it, whether it is being fetched, and why that failed. */
export type Picture = { spectrum: Spectrum | null; loading: boolean; error: string | null };
export const NO_PICTURE: Picture = { spectrum: null, loading: false, error: null };

class Box {
  picture = $state.raw<Picture>(NO_PICTURE);
  private of: string | null = null;    // what the picture in the box belongs to: it stays while that does
  private stamp: string | null = null; // the read of it the box holds or waits for
  private turn = 0;

  constructor(private which: Which) {}

  clear(): void {
    this.turn++;
    this.of = this.stamp = null;
    this.picture = NO_PICTURE;
  }

  async load(id: string, of: string, stamp: string): Promise<void> {
    // there or on its way already; one that failed is asked for again
    if (of === this.of && stamp === this.stamp && !this.picture.error) return;
    const kept = of === this.of ? this.picture.spectrum : null;
    this.of = of;
    this.stamp = stamp;
    this.picture = { spectrum: kept, loading: true, error: null };
    const turn = ++this.turn;
    const r = await api.spectrum(id, this.which);
    if (turn !== this.turn) return;
    this.picture = r.ok ? { spectrum: r.spectrum, loading: false, error: null }
      : { spectrum: null, loading: false, error: r.message };
  }
}

export class PicturesFlow {
  private own = new Box('current');
  private better = new Box('upgrade');

  get current(): Picture { return this.own.picture; }
  get upgrade(): Picture { return this.better.picture; }

  /** The song as the panel stands: the engine's `audio_url` (null for a file that isn't there, which has no picture to
   *  fetch), `upgrade` and `missing` say which pictures there are (a file that waits as missing has nothing to swap, so
   *  no panel draws its parked version). `files`: the page's count of changes on disk, where a change
   *  reads them again (a replace can keep the file's name, and so its audio_url, but not its sound). Call it outside an
   *  effect's tracking: it reads what the boxes hold. */
  show(t: Pick<TrackDetail, 'track_id' | 'audio_url' | 'upgrade' | 'missing'>, files = 0): void {
    const id = t.track_id;
    if (t.audio_url) void this.own.load(id, id, `${t.audio_url}|${files}`);
    else this.own.clear();
    // another parked version is another picture: the one before doesn't stand in for it
    if (t.upgrade && !t.missing) void this.better.load(id, `${id}|${t.upgrade.audio_url}`, `${files}`);
    else this.better.clear();
  }

  clear(): void {
    this.own.clear();
    this.better.clear();
  }
}
