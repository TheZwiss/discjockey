import { describe, expect, it } from 'vitest';
import { lengthText, progressText } from './candidates';

describe("a version's length", () => {
  it('reads in minutes, and "–" when it is unknown', () => {
    expect(lengthText({ duration_s: 268 })).toBe('4:28');
    expect(lengthText({ duration_s: null })).toBe('–');
  });
});

describe('download progress line', () => {
  it('names the step, with the percentage while downloading', () => {
    const progress = { type: 'Progress', track_id: 't17', step: 'download', done: 64, total: 100, unit: 'bytes',
      at: 0, rate: null } as never;
    expect(progressText({ step: 'download', progress })).toBe('Downloading… 64 %');
    expect(progressText({ step: 'check', progress: null })).toBe('Checking the length…');
    expect(progressText({ step: 'convert', progress: null })).toBe('Converting…');
    expect(progressText({ step: null, progress: null })).toBe('Starting…');
  });
});
