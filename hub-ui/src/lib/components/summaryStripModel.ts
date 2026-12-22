// What SummaryStrip says (plan library stage 5 A3.4, notes N5, words I7). Pure, so every case is pinned.
import type { Library, Quality } from '../bridge/types';
import { count } from '../format';

export type StripRow = { count: string; link: boolean };
/** One quality of the not-lossless group and its count, for the row's mark (a small bar in those qualities' colours) */
export type MixPart = { quality: Extract<Quality, 'good_lossy' | 'weak' | 'fake'>; n: number };
export type StripView = {
  /** the lossless share as a whole number ("63"); null: "—" (waiting, no tracks, none checked yet) */
  share: string | null;
  /** under the share: "290 of 460 checked tracks" (a read playlist: "9 of 13 checked · 13 of 18 downloaded"); without a share it names it ("lossless · none checked yet") */
  line: string;
  upgrades: StripRow;
  notLossless: StripRow & {
    /** after "Not lossless yet ·", muted: the engine's `to_do_text` ("41 in To-do") */
    todo: string | null;
    /** the row's tooltip: the engine's `to_do_tip_text`, why fewer are in To-do than not lossless */
    tip: string | null;
  };
  /** What "Not lossless yet" holds, in the bar's order (good lossy, weak, fake), only the qualities it has: its mark
   *  is these colours side by side in proportion, the not-lossless part of the bar beside it. Empty: none (or waiting),
   *  the mark is the empty track. */
  mix: MixPart[];
};

const MIX: MixPart['quality'][] = ['good_lossy', 'weak', 'fake'];

const WAIT = '—';

/** `songs` (a read playlist, D10): the caption also says how many of its songs have a file, "9 of 13 checked · 13 of
 *  18 downloaded"; every other view keeps "9 of 13 checked tracks". */
export function stripView(s: Library['summary'] | null, songs: Library['songs'] = null): StripView {
  if (!s) {
    return { share: null, line: 'lossless', upgrades: { count: WAIT, link: false },
      notLossless: { count: WAIT, link: false, todo: null, tip: null }, mix: [] };
  }
  const checked = Object.values(s.by_quality).reduce((n, c) => n + c, 0);
  const share = s.tracks && s.lossless_share !== null ? String(Math.round(s.lossless_share * 100)) : null;
  const checkedPart = !s.tracks ? 'lossless · no tracks yet' : s.lossless_share === null ? 'lossless · none checked yet'
    : `${count(s.by_quality.lossless)} of ${count(checked)} checked${songs ? '' : ' tracks'}`;
  const line = songs ? `${checkedPart} · ${count(songs.with_file)} of ${count(songs.listed)} downloaded` : checkedPart;
  return {
    share, line,
    upgrades: { count: count(s.upgrades_ready), link: s.upgrades_ready > 0 },
    notLossless: { count: count(s.not_lossless), link: s.not_lossless_in_todo > 0, todo: s.to_do_text, tip: s.to_do_tip_text },
    mix: MIX.filter((q) => s.by_quality[q] > 0).map((quality) => ({ quality, n: s.by_quality[quality] })),
  };
}
