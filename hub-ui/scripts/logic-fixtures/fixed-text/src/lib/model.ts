import { plural } from '$lib/format';
import type { Row } from './bridge/data';
import { ok } from './thing';

export { plural as pluralWords, artistTitle } from '$lib/format';

type Kind = 'type-only-a' | 'type-only-b';
export interface Shape { 'quoted-key': string }

export const KEYS = { 'prop-key': 1, plain: 'script literal' };
export const COUNT_ID = '60';
export const PAD = String(5).padStart(2, '0');
export const BADGE = '99+';
export const LATER = () => import('./later');
export const WORDS: Kind = 'type-only-a';
export const TEMPLATED = (a: string) => `${a} x`;
export const PLAIN_TEMPLATE = `plain template`;
export const calls = (r: Row) => [plural(2, 'track'), ok];
