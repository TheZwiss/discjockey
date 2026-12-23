import { describe, expect, it } from 'vitest';
import { problemWords } from './bridge/fake/problemWords';
import { NOT_WHILE_SYNC, PLAYLIST_SERVICE_NAMES, WRITE_BLOCKED } from './copy';

describe('PLAYLIST_SERVICE_NAMES', () => {
  it('names all four services, once', () => {
    expect(PLAYLIST_SERVICE_NAMES).toEqual({ spotify: 'Spotify', qobuz: 'Qobuz', soundcloud: 'SoundCloud',
      youtube_music: 'YouTube Music' });
  });
});

describe('why a change or a network read waits', () => {
  it("says the engine's own headline for that refusal", () => {
    const title = (kind: string) => problemWords(kind, null, null).title_text;
    expect(NOT_WHILE_SYNC).toBe(title('sync_running'));
    expect(WRITE_BLOCKED).toEqual({ busy: title('busy'), console: title('console') });
  });
});
