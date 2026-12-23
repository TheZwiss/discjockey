// The two badges of a song with a better version waiting are the same kind of item (issue 57): the ↑ carries its words
// on itself, so no wrapper stands between it and the pair's row and the two share top and bottom. Rendered on the
// server with `Badge` as a stub, since a Tip (an action) leaves no mark in a server render.
import { describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';

const given: Record<string, unknown>[] = [];
vi.mock('./Badge.svelte', () => ({ default: (renderer: { push: (html: string) => void }, props: Record<string, unknown>) => {
  given.push(props);
  renderer.push('<i></i>');
} }));
const { default: QualityBadge } = await import('./QualityBadge.svelte');

/** The render's markup (comments out) and what each `Badge` in it was given. */
function draw(props: Record<string, unknown>) {
  given.length = 0;
  const html = render(QualityBadge, { props: { quality: 'weak', label: '16.0 kHz', ...props } as never }).body
    .replace(/<!--.*?-->/g, '');
  return { html, arrow: given[1] };
}

describe('QualityBadge with a better version waiting', () => {
  it('draws two badges straight in the pair\'s row, the ↑ with the Tip "Upgrade ready"', () => {
    const { html, arrow } = draw({ upgrade: true });
    expect(html).toMatch(/^<span class="qb[^"]*"><i><\/i><i><\/i><\/span>$/);
    expect(arrow).toMatchObject({ text: '↑', tip: 'Upgrade ready' });
  });
  it('gives the ↑ no Tip where `titled` is false (a Tip already says it)', () => {
    expect(draw({ upgrade: true, titled: false }).arrow.tip).toBeNull();
  });
  it('draws one badge without an upgrade', () => {
    expect(draw({}).html).toMatch(/^<span class="qb[^"]*"><i><\/i><\/span>$/);
  });
});
