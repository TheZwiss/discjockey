import * as fmt from '$lib/format';
import { artistTitle as at, plural as p } from '../../lib/format';
import { pluralWords, artistTitle } from '$lib/model';
import { OFFLINE_WORDS, TIMES } from '$lib/format';

export const lines = (r: { artist: string; title: string; n: number }, n: number) => [
  fmt.plural(n, 'track'),
  p(n, 'day', 'days'),
  at(r.artist, r.title),
  artistTitle(r?.artist, r['title']),
  pluralWords(3, 'file', null as unknown as string),
  fmt.plural(-1, 'x', true as unknown as string),
  OFFLINE_WORDS.length,
  (TIMES as unknown as (x: string) => string)('a constant is not a function'),
];
