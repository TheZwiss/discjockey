// What ProblemCard draws, rendered on the server (no DOM needed): which button, which lines.
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import ProblemCard from './ProblemCard.svelte';
import type { ProblemAction } from '../bridge/types';

const words = (action: ProblemAction | null, detail_text: string | null = 'Why it failed.') =>
  ({ title_text: 'It failed.', detail_text, action });
const draw = (props: Record<string, unknown>) =>
  render(ProblemCard, { props: { kind: 'failed', said: words(null), ...props } as never }).body;
/** The buttons and links the card draws, by their words. */
const buttons = (body: string) => [...body.matchAll(/<(a|button)\b[^>]*>(.*?)<\/\1>/gs)]
  .map((m) => m[2].replace(/<!--.*?-->|<[^>]*>/g, '').trim());

describe('ProblemCard', () => {
  it('says the headline, the detail and the page\'s own hint, and marks itself with the kind', () => {
    const body = draw({ hint: 'Your playlists wait.' });
    expect(body).toContain('It failed.');
    expect(body).toContain('Why it failed.');
    expect(body).toContain('Your playlists wait.');
    expect(body).toContain('data-kind="failed"');
    expect(body).not.toContain('role="alert"');
    expect(draw({ alert: true })).toContain('role="alert"');
    expect(buttons(body)).toEqual([]);
  });

  it('links where the engine says', () => {
    const body = draw({ said: words({ label: 'Open setup →', goto: 'setup' }), onretry: () => {} });
    expect(body).toContain('href="#/setup"');
    expect(buttons(body)).toEqual(['Open setup →']);
  });

  it("draws the engine's Retry only where it can carry it out", () => {
    const said = words({ label: 'Retry', goto: 'retry' });
    expect(buttons(draw({ said, onretry: () => {} }))).toEqual(['Retry']);
    expect(buttons(draw({ said }))).toEqual([]);
  });

  it('opens the report when there is one, else offers to try again', () => {
    const said = words({ label: 'Open report', goto: 'report' });
    expect(buttons(draw({ said, report: { run_id: 'r1' }, onretry: () => {} }))).toEqual(['Open report']);
    expect(buttons(draw({ said, onretry: () => {} }))).toEqual(['Try again']);
    expect(buttons(draw({ said }))).toEqual([]);
  });

  it('leaves out a detail line that only repeats the button', () => {
    const said = words(null, 'Try again.');
    expect(draw({ said, onretry: () => {} })).not.toContain('class="message');
    expect(draw({ said })).toContain('class="message');
  });

  it('is one line when compact: no box, the detail for screen readers only', () => {
    const body = draw({ compact: true });
    expect(body).toContain('problem compact');
    expect(buttons(body)).toEqual([]);
    expect(body).toMatch(/<p class="message[^"]*sr-only[^"]*">Why it failed.<\/p>/);
  });

  it('offers the way on in both forms: Try again for a caller that can, else only what the engine names', () => {
    for (const compact of [false, true]) {
      expect(buttons(draw({ compact, onretry: () => {} }))).toEqual(['Try again']);
      expect(buttons(draw({ compact, said: words({ label: 'Retry', goto: 'retry' }), onretry: () => {} }))).toEqual(['Retry']);
      expect(buttons(draw({ compact, said: words({ label: 'Open setup →', goto: 'setup' }), onretry: () => {} })))
        .toEqual(['Open setup →']);
      expect(buttons(draw({ compact }))).toEqual([]);
    }
    expect(draw({ compact: true, said: words(null, 'Try again.'), onretry: () => {} })).not.toContain('class="message');
  });
});
