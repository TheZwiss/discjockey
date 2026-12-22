// Fake mode only: names compared as the engine compares them (discjockey/names.py).
import { foldText } from '../../format';

/** Python's `casefold`: a letter's capital, made small again, is its folded form ("ß" → "ss", "ﬁ" → "fi", "ς" → "σ").
 *  Letter by letter, so a "Σ" never becomes the final one. The dotless "ı" and the capital "ẞ" don't follow the rule. */
const casefold = (text: string): string => Array.from(text, (c) =>
  c === 'ı' ? c : c === 'ẞ' ? 'ss' : c.toUpperCase().toLowerCase()).join('');

/** names.fold: NFC, case ignored as the disk ignores it. */
export const fold = (name: string): string => casefold(name.normalize('NFC'));
/** names.search_fold: `fold` without accents, so "beyonce" finds "Beyoncé". */
export const searchFold = (text: string): string => casefold(foldText(text).normalize('NFC'));
