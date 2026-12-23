// The gallery's engine words. A gallery shot has no bridge call to record: the page is handed props the fake's builders
// made (`../bridge/fake/*Words.ts`, the TypeScript copy of what views.py says). Each builder is wrapped here so what it
// returns is also logged to `window.__fakeBuilt`; scripts/rules.mjs reads that log into a gallery shot's pool, the way
// it reads a recorded bridge answer, so these words are the engine's and not "made by the window".
// Lives in lib/dev and is imported only there (scripts/rules.test.mjs pins that): a real page's pool is the fake's
// recorded answers and events alone, so nothing a real page shows passes because of this log.
import { folderCheckLine as folderCheckLine0, folderTexts as folderTexts0, importView as importView0 } from '../bridge/fake/importWords';
import { signInOffer as signInOffer0, withOffers as withOffers0, withWords as withWords0 } from '../bridge/fake/accountWords';
import { failed as failed0, readWords as readWords0 } from '../bridge/fake/problemWords';
import { stripWords as stripWords0, toDoWords as toDoWords0 } from '../bridge/fake/library';

declare global {
  interface Window { __fakeBuilt?: unknown[] }
}

/** Logs a clone of `payload` (what the page is handed) and returns it itself. */
export function built<T>(payload: T): T {
  (window.__fakeBuilt ??= []).push(JSON.parse(JSON.stringify(payload)));
  return payload;
}

const logged = <A extends unknown[], R>(build: (...args: A) => R) => (...args: A): R => built(build(...args));

export const signInOffer = logged(signInOffer0);
export const withOffers = logged(withOffers0);
export const withWords = logged(withWords0);
export const folderCheckLine = logged(folderCheckLine0);
export const folderTexts = logged(folderTexts0);
export const importView = logged(importView0);
export const readWords = logged(readWords0);
export const failed = logged(failed0);
export const toDoWords = logged(toDoWords0);
export const stripWords = logged(stripWords0);

export type { DownloadsFacts } from '../bridge/fake/accountWords';
export type { FolderFacts, UnreadableFacts } from '../bridge/fake/importWords';
