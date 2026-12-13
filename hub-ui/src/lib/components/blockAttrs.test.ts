// What the blocks write for the rendered check (design language §6): each block puts the tone, dim, list, item and
// sort-view the page passed on the DOM as `data-*`, and nothing for a prop the page left unset (a block's default look
// is no tone the page chose); the default look itself stays what it was. Rendered on the server, as listRowSurface.test.
import { describe, expect, it } from 'vitest';
import { createRawSnippet, type Component } from 'svelte';
import { render } from 'svelte/server';
import Badge from './Badge.svelte';
import Banner from './Banner.svelte';
import Card from './Card.svelte';
import Chip from './Chip.svelte';
import Hint from './Hint.svelte';
import ListRow from './ListRow.svelte';
import NoteCard from './NoteCard.svelte';
import NumberedSteps from './NumberedSteps.svelte';
import OutcomeList from './OutcomeList.svelte';
import ProgressBar from './ProgressBar.svelte';
import Ring from './Ring.svelte';
import SecretField from './SecretField.svelte';
import ServiceMark from './ServiceMark.svelte';
import StatusMark from './StatusMark.svelte';
import Surface from './Surface.svelte';
import Tile from './Tile.svelte';

const html = (text: string) => createRawSnippet(() => ({ render: () => `<span>${text}</span>` }));
const attr = (body: string, name: string, tag?: string) => {
  const scope = tag ? body.match(new RegExp(`<${tag}\\b[^>]*>`))?.[0] ?? '' : body;
  return scope.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1];
};
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const body = (C: Component<any>, props: Record<string, unknown>) => render(C, { props }).body;
/** the attribute on the first `<tag …>` of the render (`''` for a bare one, `undefined` when absent) */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const on = (C: Component<any>, props: Record<string, unknown>, name: string, tag: string) => attr(body(C, props), name, tag);

describe('data-tone', () => {
  it('Badge writes the tone on both roots, and none when unset', () => {
    expect(on(Badge, { text: 'a', tone: 'lossless' }, 'data-tone', 'span')).toBe('lossless');
    expect(on(Badge, { text: 'a', tone: 'weak' }, 'data-tone', 'span')).toBe('weak');
    expect(on(Badge, { text: 'a', tone: 'lossless', more: 2 }, 'data-tone', 'span')).toBe('lossless');
    expect(on(Badge, { text: 'a', tone: 'weak', more: 2 }, 'data-tone', 'span')).toBe('weak');
    expect(on(Badge, { text: 'a' }, 'data-tone', 'span')).toBeUndefined();
    expect(on(Badge, { text: 'a', more: 1 }, 'data-tone', 'span')).toBeUndefined();
  });
  it('Banner', () => {
    expect(on(Banner, { text: 'a', tone: 'warn' }, 'data-tone', 'div')).toBe('warn');
    expect(on(Banner, { text: 'a', tone: 'info' }, 'data-tone', 'div')).toBe('info');
    expect(on(Banner, { text: 'a' }, 'data-tone', 'div')).toBeUndefined();
  });
  it('Card', () => {
    expect(on(Card, { tone: 'problem', children: html('x') }, 'data-tone', 'section')).toBe('problem');
    expect(on(Card, { tone: 'accent', children: html('x') }, 'data-tone', 'section')).toBe('accent');
    expect(on(Card, { children: html('x') }, 'data-tone', 'section')).toBeUndefined();
  });
  it('Hint', () => {
    expect(on(Hint, { text: 'a', tone: 'problem' }, 'data-tone', 'p')).toBe('problem');
    expect(on(Hint, { text: 'a', tone: 'muted' }, 'data-tone', 'p')).toBe('muted');
    expect(on(Hint, { text: 'a' }, 'data-tone', 'p')).toBeUndefined();
  });
  it("NoteCard writes its own tone, not Surface's, and none when unset", () => {
    expect(on(NoteCard, { tone: 'info', children: html('x') }, 'data-tone', 'div')).toBe('info');
    expect(on(NoteCard, { tone: 'warn', children: html('x') }, 'data-tone', 'div')).toBe('warn');
    expect(on(NoteCard, { children: html('x') }, 'data-tone', 'div')).toBeUndefined();
  });
  it('NumberedSteps', () => {
    expect(on(NumberedSteps, { tone: 'warn', children: html('x') }, 'data-tone', 'ol')).toBe('warn');
    expect(on(NumberedSteps, { tone: 'neutral', children: html('x') }, 'data-tone', 'ol')).toBe('neutral');
    expect(on(NumberedSteps, { children: html('x') }, 'data-tone', 'ol')).toBeUndefined();
  });
  it('ProgressBar writes it on the root, not the fill', () => {
    expect(on(ProgressBar, { value: 0.5, tone: 'lossless' }, 'data-tone', 'div')).toBe('lossless');
    expect(on(ProgressBar, { value: 0.5, tone: 'muted' }, 'data-tone', 'div')).toBe('muted');
    expect(on(ProgressBar, { value: 0.5 }, 'data-tone', 'div')).toBeUndefined();
    expect(body(ProgressBar, { value: 0.5, tone: 'muted' }).match(/<div class="pb[ "]/)).toBeTruthy();
  });
  it('Ring writes it on the root, not the circle', () => {
    expect(on(Ring, { value: 1, max: 2, tone: 'muted' }, 'data-tone', 'div')).toBe('muted');
    expect(on(Ring, { value: 1, max: 2, tone: 'accent' }, 'data-tone', 'div')).toBe('accent');
    expect(on(Ring, { value: 1, max: 2 }, 'data-tone', 'div')).toBeUndefined();
    expect(body(Ring, { value: 1, max: 2, tone: 'muted' }).match(/<div class="ring[ "]/)).toBeTruthy();
  });
  it('SecretField', () => {
    expect(on(SecretField, { tone: 'ok' }, 'data-tone', 'div')).toBe('ok');
    expect(on(SecretField, { tone: 'bad' }, 'data-tone', 'div')).toBe('bad');
    expect(on(SecretField, {}, 'data-tone', 'div')).toBeUndefined();
  });
  it('StatusMark', () => {
    expect(on(StatusMark, { tone: 'good' }, 'data-tone', 'span')).toBe('good');
    expect(on(StatusMark, { tone: 'problem' }, 'data-tone', 'span')).toBe('problem');
  });
  it('Tile', () => {
    expect(on(Tile, { label: 'a', value: 1, tone: 'accent' }, 'data-tone', 'div')).toBe('accent');
    expect(on(Tile, { label: 'a', value: 1, tone: 'problem' }, 'data-tone', 'div')).toBe('problem');
    expect(on(Tile, { label: 'a', value: 1 }, 'data-tone', 'div')).toBeUndefined();
  });
  it("Surface writes the page's tone; a caller's own data-tone wins", () => {
    expect(on(Surface, { tone: 'warn', children: html('x') }, 'data-tone', 'div')).toBe('warn');
    expect(on(Surface, { children: html('x') }, 'data-tone', 'div')).toBeUndefined();
    expect(on(Surface, { tone: 'warn', 'data-tone': 'info', children: html('x') }, 'data-tone', 'div')).toBe('info');
  });
});

describe('data-list and data-sort-view', () => {
  it('Surface marks a list, not a card or a table', () => {
    expect(on(Surface, { kind: 'list', children: html('x') }, 'data-list', 'div')).toBe('');
    expect(on(Surface, { kind: 'card', children: html('x') }, 'data-list', 'div')).toBeUndefined();
    expect(on(Surface, { kind: 'table', children: html('x') }, 'data-list', 'div')).toBeUndefined();
    expect(on(Surface, { children: html('x') }, 'data-list', 'div')).toBeUndefined();
  });
  it("Surface writes sortView, and nothing without it", () => {
    expect(on(Surface, { kind: 'list', sortView: 'selection', children: html('x') }, 'data-sort-view', 'div')).toBe('selection');
    expect(on(Surface, { kind: 'list', children: html('x') }, 'data-sort-view', 'div')).toBeUndefined();
  });
  it('OutcomeList marks its root a list', () => {
    expect(on(OutcomeList, { items: [{ tone: 'kept', text: 'a' }] }, 'data-list', 'span')).toBe('');
  });
});

describe('data-dim', () => {
  it('Chip writes the prop both ways, nothing when unset (not count === 0)', () => {
    expect(on(Chip, { label: 'a', dim: true }, 'data-dim', 'button')).toBe('true');
    expect(on(Chip, { label: 'a', dim: false }, 'data-dim', 'button')).toBe('false');
    expect(on(Chip, { label: 'a' }, 'data-dim', 'button')).toBeUndefined();
    expect(on(Chip, { label: 'a', count: 0 }, 'data-dim', 'button')).toBeUndefined();
  });
  it('ServiceMark', () => {
    expect(on(ServiceMark, { service: 'qobuz', dim: true }, 'data-dim', 'span')).toBe('true');
    expect(on(ServiceMark, { service: 'qobuz', dim: false }, 'data-dim', 'span')).toBe('false');
    expect(on(ServiceMark, { service: 'qobuz' }, 'data-dim', 'span')).toBeUndefined();
  });
  it('ListRow writes off both ways, nothing when unset', () => {
    expect(on(ListRow, { name: html('a'), off: true }, 'data-dim', 'div')).toBe('true');
    expect(on(ListRow, { name: html('a'), off: false }, 'data-dim', 'div')).toBe('false');
    expect(on(ListRow, { name: html('a') }, 'data-dim', 'div')).toBeUndefined();
  });
});

describe('data-item', () => {
  it('ListRow writes the payload id it was given; none for null or unset', () => {
    expect(on(ListRow, { name: html('a'), item: 't1' }, 'data-item', 'div')).toBe('t1');
    expect(on(ListRow, { name: html('a'), item: 7 }, 'data-item', 'div')).toBe('7');
    expect(on(ListRow, { name: html('a'), item: null }, 'data-item', 'div')).toBeUndefined();
    expect(on(ListRow, { name: html('a') }, 'data-item', 'div')).toBeUndefined();
  });
});

describe('the default look (no tone passed)', () => {
  const cls = (C: Component<any>, props: Record<string, unknown>, tag: string) => attr(body(C, props), 'class', tag); // eslint-disable-line @typescript-eslint/no-explicit-any
  it('keeps the class each block had before the attributes', () => {
    expect(cls(Badge, { text: 'a' }, 'span')).toMatch(/^badge muted( |$)/);
    expect(cls(Banner, { text: 'a' }, 'div')).toMatch(/^banner info( |$)/);
    expect(cls(Card, { children: html('x') }, 'section')).toContain('card default');
    expect(cls(Tile, { label: 'a', value: 1 }, 'div')).toMatch(/^tile default( |$)/);
    expect(cls(Surface, { children: html('x') }, 'div')).toContain('tone-default');
    const note = body(NoteCard, { children: html('x') });
    expect(attr(note, 'class', 'div')).toContain('tone-default');
    expect(note).toMatch(/class="icon info[ "]/);
    expect(body(Ring, { value: 1, max: 2 })).toMatch(/class="val accent[ "]/);
    expect(body(ProgressBar, { value: 0.5 })).toMatch(/class="fill accent[ "]/);
  });
  it('keeps ListRow without off and Chip without dim undimmed', () => {
    expect(cls(ListRow, { name: html('a') }, 'div')).not.toMatch(/\boff\b/);
    expect(cls(Chip, { label: 'a' }, 'button')).not.toMatch(/\bdim\b/);
  });
});
