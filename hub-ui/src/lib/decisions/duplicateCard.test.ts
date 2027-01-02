// What "Which file stays?" draws from the group's answer (DuplicateChoice, DuplicateFoot, the files' ▶), rendered on the
// server: every word and the recommendation are the answer's. The made-up words below say what no path could.
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import DuplicateChoice from './DuplicateChoice.svelte';
import DuplicateFoot from './DuplicateFoot.svelte';
import { DuplicateFlow } from './flows.svelte';
import type { DuplicateFile, DuplicateItem, DuplicatePair } from '$lib/bridge/types';
import type { DuplicatePick } from './decisionModel';

const file = (file_id: number, over: Partial<DuplicateFile> = {}): DuplicateFile => ({
  file_id, id: `file:${file_id}`, song_key: null, path: `/Users/dj/Music/x${file_id}.bin`, name: `Sent name ${file_id}`,
  folder_text: `Sent folder ${file_id}`, format_text: `FMT${file_id}`, artist: 'Neon Riot', title: 'Neonfieber',
  duration_s: 200, quality: 'lossless', quality_label: `LABEL${file_id}`, sound_checked: true, online: true, audio_url: `u${file_id}`,
  in_playlist: false, recommended: false, keep_text: `Sent keep ${file_id}`, ...over });

function item(over: Partial<DuplicatePair> = {}): DuplicateItem {
  const pair: DuplicatePair = { group_id: 'dup:1-2', why: 'same_audio', recommended: 2, recommended_why: 'Sent reason', hint_text: null,
    files: [file(1, { in_playlist: true }), file(2, { recommended: true, folder_text: '' })],
    keep_all_text: 'Sent keep all', keep_all_hint_text: 'Sent keep all hint', ...over };
  return { pair } as DuplicateItem;
}
const noWinner = () => item({ recommended: null, recommended_why: null, hint_text: 'Sent no-winner hint', files: [file(1), file(2)] });

/** the card's and the foot's html at a pick (undefined: the group's own) */
function draw(it: DuplicateItem, pick?: DuplicatePick) {
  const flow = new DuplicateFlow();
  if (pick !== undefined) flow.chosen = pick;
  const card = render(DuplicateChoice, { props: { item: it, flow } }).body;
  const foot = render(DuplicateFoot, { props: { item: it, flow } }).body;
  /** the html of each choice row, in order */
  const rows = card.split(/(?=data-test="(?:duplicate-file|duplicates-keep-all)")/).slice(1);
  const button = foot.match(/<button[^>]*data-test="duplicates-keep"[^>]*>/)?.[0] ?? '';
  return { card, foot, rows, off: button.includes('aria-disabled="true"') };
}

describe('"Which file stays?" draws what the engine sent', () => {
  it('a file\'s row: quality, format, folder (else its name), "in your playlists", the reason on the recommended one', () => {
    const { rows, card } = draw(item());
    expect(rows).toHaveLength(3);
    for (const sent of ['LABEL1', 'FMT1', 'Sent folder 1 · in your playlists']) expect(rows[0]).toContain(sent);
    expect(rows[0]).not.toContain('Sent reason');
    expect(rows[1]).toContain('Sent name 2');
    expect(rows[1]).toContain('Sent reason');
    expect(rows[1]).not.toContain('in your playlists');
    expect(rows[2]).toContain('Sent keep all');
    expect(rows[2]).toContain('Sent keep all hint');
    expect(card).not.toContain('no clear winner');
  });
  it('each file\'s ▶ is named by the sent name', () => {
    const { rows } = draw(item());
    expect(rows[0]).toMatch(/aria-label="[^"]*Sent name 1"/);
    expect(rows[1]).toMatch(/aria-label="[^"]*Sent name 2"/);
  });
  it('every file that won\'t stay says where it goes, once one is picked', () => {
    expect(draw(item(), 1).rows.map((r) => r.includes('Goes to Superseded/'))).toEqual([false, true, false]);
    expect(draw(item(), 'all').card).not.toContain('Goes to Superseded/');
  });
  it('the foot: the picked file\'s words and the line about the others', () => {
    const own = draw(item());
    expect(own.foot).toContain('Sent keep 2');
    expect(own.foot).toContain('Not deleted: kept in Superseded/');
    expect(own.off).toBe(false);
    expect(draw(item(), 1).foot).toContain('Sent keep 1');
  });
  it('the foot: keep all says the group\'s words and no line', () => {
    const d = draw(item(), 'all');
    expect(d.foot).toContain('Sent keep all');
    expect(d.foot).not.toContain('Superseded');
    expect(d.off).toBe(false);
  });
  it('without a clear winner it says so, and the button is off until a pick', () => {
    const d = draw(noWinner());
    expect(d.card).toContain('no clear winner');
    expect(d.card).toContain('Sent no-winner hint');
    expect(d.foot).toContain('Choose the file that stays');
    expect(d.foot).not.toContain('Superseded');
    expect(d.off).toBe(true);
    // a pick of a file the group no longer has asks again
    expect(draw(noWinner(), 9).off).toBe(true);
  });
});
