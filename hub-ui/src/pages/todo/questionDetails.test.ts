// What "Is this the same song?" draws (QuestionDetails): the engine's `lines` and the song's `link`, as sent, rendered
// on the server with a question of the fake backend.
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import QuestionDetails from './QuestionDetails.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { isQuestion } from '$lib/bridge/types';
import type { CompareLine, QuestionItem, TrackLink } from '$lib/bridge/types';

async function question(): Promise<QuestionItem> {
  const r = await createFakeBridge('todo_same_song', { speed: 1000 }).todo('all', true);
  if (!r.ok) throw new Error(r.message);
  const found = r.groups.flatMap((g) => g.items).find(isQuestion);
  if (!found) throw new Error('no question in todo_same_song');
  return found;
}
const line = (key: CompareLine['key'], more: Partial<CompareLine> = {}): CompareLine =>
  ({ key, song_text: `song ${key}`, file_text: `file ${key}`, differs: false, tip_text: null, ...more });
const PATH = '/Volumes/Example Drive/Music/Old/Some File.aiff';
const LINES = [line('title'), line('artist', { differs: true }), line('length', { song_text: '—' }),
  line('where', { file_text: 'Example Drive\u00A0› Music/Old', tip_text: PATH })];

async function draw(link: TrackLink | null): Promise<string> {
  const item = await question();
  const pair = { ...item.pair, lines: LINES, track: { ...item.pair.track, link } };
  return render(QuestionDetails, { props: { item: { ...item, pair } } }).body;
}
/** the two value cells of a line: their tips and the text they show */
function cells(html: string, key: string): { tip: string; text: string }[] {
  const row = html.match(new RegExp(`data-line="${key}">([\\s\\S]*?)(?=<div class="line)`))![1];
  return [...row.matchAll(/<span class="v[^"]*" role="cell" title="([^"]*)">([\s\S]*?)(?=<span class="v|<\/div>)/g)]
    .map(([, tip, inner]) => ({ tip, text: inner.replace(/<!--[\s\S]*?-->|<[^>]*>/g, '').trim() }));
}

describe('"Is this the same song?" line for line', () => {
  it("shows the sent words, each as its cell's tip unless a line has its own, and marks the why's line", async () => {
    const html = await draw(null);
    expect(cells(html, 'title')).toEqual([{ tip: 'song title', text: 'song title' },
      { tip: 'file title', text: 'file title' }]);
    expect(cells(html, 'length')[0].text).toBe('—');
    const marked = [...html.matchAll(/class="([^"]*)" role="row" data-line="(\w+)"/g)]
      .filter(([, cls]) => cls.split(' ').includes('differs')).map(([, , key]) => key);
    expect(marked).toEqual(['artist']);
  });
  it('a file on another drive: its place as sent, the whole path as its tip', async () => {
    expect(cells(await draw(null), 'where')[1]).toEqual({ tip: PATH, text: 'Example Drive\u00A0› Music/Old' });
  });
  it("links the song's page under the sent words, on any service, and draws no link for a song without one", async () => {
    const html = await draw({ url: 'https://soundcloud.com/a/b', label: 'Open in SoundCloud', service: 'soundcloud' });
    expect(html).toContain('href="https://soundcloud.com/a/b"');
    expect(html).toContain('Open in SoundCloud');
    const none = await draw(null);
    expect(none).not.toContain('<a ');
    expect(none).not.toContain('Open in');
  });
});
