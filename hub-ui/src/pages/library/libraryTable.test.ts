// What the track table says to VoiceOver and how it marks a row, rendered on the server with the fake backend's own rows.
import { describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import LibraryTable from './LibraryTable.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { RemovalFlow } from '$lib/decisions';
import { single } from '$lib/components/selectionModel';
import type { LibraryRow } from '$lib/bridge/types';

const rowsOf = async (scenario: string): Promise<LibraryRow[]> => {
  const r = await createFakeBridge(scenario, { speed: 1000 }).library('all', null, '', 'all', null);
  if (!r.ok) throw new Error(r.message);
  return r.rows;
};

/** the table's html with `selected` as its anchor */
function draw(rows: LibraryRow[], selected: string | null = null) {
  const none = () => {};
  return render(LibraryTable, { props: { rows, sort: 'artist', sel: selected ? single(selected) : { keys: [], anchor: null },
    onsort: none, onselect: none, onplay: none, onfinder: none, ontodo: none, ondetails: none } }).body;
}
const tag = (html: string, test: string) => html.match(new RegExp(`<[^>]*data-test="${test}"[^>]*>`))?.[0] ?? '';
const activeOf = (html: string) => html.match(/aria-activedescendant="([^"]*)"/)?.[1] ?? null;

describe('the grid for VoiceOver', () => {
  it("names the anchor's row while it is rendered, each row with its own id", async () => {
    const rows = await rowsOf('normal');
    const html = draw(rows, rows[1].track_id);
    const id = activeOf(html);
    expect(tag(html, `row-${rows[1].track_id}`)).toContain(`id="${id}"`);
    const ids = [...html.matchAll(/<div id="([^"]*)" class="tr/g)].map((m) => m[1]);
    expect(ids).toHaveLength(rows.length);
    expect(new Set(ids).size).toBe(ids.length);
    expect(activeOf(draw(rows))).toBeNull();
  });
  it('names no row that the windowed list has not rendered', async () => {
    const [first] = await rowsOf('normal');
    const many = Array.from({ length: 400 }, (_, i) => ({ ...first, track_id: `n${i}` }));
    expect(activeOf(draw(many, 'n1'))).not.toBeNull();
    expect(activeOf(draw(many, 'n350'))).toBeNull();
  });
  it('makes every cell of a row a gridcell', async () => {
    const [first] = await rowsOf('normal');
    const html = draw([first]);
    const cells = html.slice(html.indexOf('data-test="row-')).match(/class="td\b/g)!;
    expect(html.match(/role="gridcell"/g)).toHaveLength(cells.length);
  });
  it('says why a row is dimmed, hidden from the eye', async () => {
    const [first] = await rowsOf('normal');
    const html = draw([{ ...first, dim: true, dim_text: 'Left every playlist' }]);
    expect(html).toMatch(/<span class="sr-only">, Left every playlist<\/span>/);
    expect(draw([{ ...first, dim_text: null }])).not.toContain('sr-only">,');
  });
});

describe('a file that is away', () => {
  it('wears the sent mark, its word and its tooltip, and no quality badge', async () => {
    const [first] = await rowsOf('normal');
    // words no rule of the window's could make, on a row whose file state says nothing is wrong
    const html = draw([{ ...first, file_state: 'here', wait_mark: null, away: { text: 'Sent word', tip_text: 'Sent line' } }]);
    expect(tag(html, `away-${first.track_id}`)).toContain('title="Sent line"');
    expect(html).toContain('>Sent word<');
    expect(html).not.toContain(`data-test="badge-${first.track_id}"`);
  });
  it('a row the engine marks with nothing keeps its quality badge, whatever its file state says', async () => {
    const [first] = await rowsOf('normal');
    const html = draw([{ ...first, file_state: 'offline', wait_mark: null, away: null }]);
    expect(tag(html, `away-${first.track_id}`)).toBe('');
    expect(html).toContain(`data-test="badge-${first.track_id}"`);
  });
});

describe('the row menu\'s removal', () => {
  it('is left with the table, so no question comes up on another page', async () => {
    // the server render runs what a component does when it goes
    const leave = vi.spyOn(RemovalFlow.prototype, 'leave');
    draw(await rowsOf('normal'));
    expect(leave).toHaveBeenCalledTimes(1);
    leave.mockRestore();
  });
});
