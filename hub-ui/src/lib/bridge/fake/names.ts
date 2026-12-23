// Fake mode only: names compared as the engine compares them (discjockey/names.py).
import { foldText } from '../../format';

/** Python's `casefold`: a letter's capital, made small again, is its folded form ("ß" → "ss", "ﬁ" → "fi", "ς" → "σ").
 *  Letter by letter, so a "Σ" never becomes the final one. The dotless "ı" and the capital "ẞ" don't follow the rule.
 *  Only a letter outside ASCII needs that; the rest is plain lower case (the fake's hottest loop). */
const casefold = (text: string): string => text.replace(/[^\x00-\x7f]/gu,
  (c) => (c === 'ı' ? c : c === 'ẞ' ? 'ss' : c.toUpperCase().toLowerCase())).toLowerCase();

const folded = new Map<string, string>();
/** names.fold: NFC, case ignored as the disk ignores it. The answers are remembered: every plan folds every path the
 *  fake holds, and a batch plans again before each of its items, thousands of times in a library of thousands. */
export function fold(name: string): string {
  let key = folded.get(name);
  if (key === undefined) folded.set(name, (key = casefold(name.normalize('NFC'))));
  return key;
}
/** names.search_fold: `fold` without accents, so "beyonce" finds "Beyoncé". */
export const searchFold = (text: string): string => casefold(foldText(text).normalize('NFC'));
