// TrackHead's width rule (sources round I4, notes problem 5). Pure, so every case is pinned.

/** Whether the badge's word went onto the hidden second line: the word shows whole beside the badge or not at all
 *  (then the badge's Tip says it). `badgeTop` and `wordTop` are their offsets in the line's box; a word that wrapped
 *  sits a line lower. */
export function wordHidden(badgeTop: number, wordTop: number): boolean {
  return wordTop - badgeTop > 1;
}
