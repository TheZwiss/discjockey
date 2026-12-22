import { describe, expect, it } from 'vitest';
import { PLAN_COUNT_WORDS, PLAYLIST_SERVICE_NAMES } from './copy';

describe('PLAN_COUNT_WORDS', () => {
  it('names each plan count once, for the Dashboard and Sync', () => {
    expect(PLAN_COUNT_WORDS.map(([k]) => k)).toEqual(['new', 'retries', 'redownloads', 'bought',
      'weekly_checks']);
  });
});

describe('PLAYLIST_SERVICE_NAMES', () => {
  it('names all four services, once', () => {
    expect(PLAYLIST_SERVICE_NAMES).toEqual({ spotify: 'Spotify', qobuz: 'Qobuz', soundcloud: 'SoundCloud',
      youtube_music: 'YouTube Music' });
  });
});
