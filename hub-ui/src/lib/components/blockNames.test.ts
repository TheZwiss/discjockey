// The names VoiceOver reads on blocks that join what a page passed: the fold button of a section head, the spectrum's
// picture, a cover's play button and the drop zone. Rendered on the server, as blockAttrs.test.ts.
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import Cover from './Cover.svelte';
import DropZone from './DropZone.svelte';
import ListSection from './ListSection.svelte';
import Spectrum from './Spectrum.svelte';
import { fakeSpectrum } from '../bridge/fake/spectrum';

const label = (body: string, tag: string) =>
  body.match(new RegExp(`<${tag}\\b[^>]*>`))?.[0].match(/\saria-label="([^"]*)"/)?.[1];
const fold = { open: true, toggle: () => {} };
const spectrum = (cutoff_hz: number | null) => fakeSpectrum(cutoff_hz, 1);

describe('ListSection', () => {
  it('names its fold button by the label, with the summary when one was passed', () => {
    expect(label(render(ListSection, { props: { label: 'Folders', summary: '12', fold } }).body, 'button')).toBe('Folders, 12');
    expect(label(render(ListSection, { props: { label: 'Folders', fold } }).body, 'button')).toBe('Folders');
    expect(label(render(ListSection, { props: { label: 'Folders', summary: '', fold } }).body, 'button')).toBe('Folders');
  });
});

describe('Spectrum', () => {
  it('names the picture, with the cutoff in words when there is one', () => {
    expect(label(render(Spectrum, { props: { spectrum: spectrum(16000) } }).body, 'canvas')).toBe('Spectrum, cut off at 16.0 kHz');
    expect(label(render(Spectrum, { props: { spectrum: spectrum(null) } }).body, 'canvas')).toBe('Spectrum');
  });
});

describe('Cover', () => {
  const name = (props: Record<string, unknown>) =>
    label(render(Cover, { props: { url: null, seed: 't1', onplay: () => {}, ...props } as never }).body, 'button');

  it('names its button by what a click does and the track it was passed', () => {
    expect(name({ name: 'Track one' })).toBe('Play Track one');
    expect(name({ name: 'Track one', playing: true })).toBe('Pause Track one');
    expect(name({})).toBe('Play');
  });
});

describe('DropZone', () => {
  it('is a named group, so VoiceOver keeps the name', () => {
    const { body } = render(DropZone, { props: { trackName: 'Track one' } });
    expect(body.match(/<div\b[^>]*data-test="dropzone"[^>]*>/)?.[0]).toContain('role="group"');
    expect(label(body, 'div')).toBe('Drop zone for the bought file of Track one');
  });
});
