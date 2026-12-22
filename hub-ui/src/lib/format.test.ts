import { describe, expect, it } from 'vitest';
import type { FileState } from './bridge/types';
import { FILE_STATE_TAG, OFFLINE_WORDS, fileAway, fileAwayWords, ago, artistTitle, keepDots, lengthText, rowAway, titleLines, clock, count, cutoffStat, dateShort, dayMonth, duration, estimate, estimateText, fileFormat, formatWords, fitMiddle, foldText, khz, megabytes, minutesLong, noteParts, secondsLeft, percent, noun, plural, signed, sizeWords,
  qualityWords, runIdFromReport, runWhen, upgradeLabel, headLine, orDash, withCount } from './format';

describe('format', () => {
  it('estimate: one time format for every estimate (spec §11)', () => {
    expect(estimate(5)).toEqual({ value: '~5', unit: 'min' });
    expect(estimate(75)).toEqual({ value: '~75', unit: 'min' });
    expect(estimate(119.4)).toEqual({ value: '~119', unit: 'min' });
    expect(estimate(120)).toEqual({ value: '~2', unit: 'h' });
    expect(estimate(140)).toEqual({ value: '~2.5', unit: 'h' });   // to the half hour
    expect(estimate(-3)).toEqual({ value: '~0', unit: 'min' });
    expect(estimate(null)).toEqual({ value: '—', unit: '' });
    expect(estimateText(75)).toBe('~75 min');
    expect(estimateText(200)).toBe('~3.5 h');
    expect(estimateText(undefined)).toBe('—');
  });
  it('duration', () => {
    expect(duration(192)).toBe('3:12');
    expect(duration(156.4)).toBe('2:36');
    expect(duration(5)).toBe('0:05');
    expect(duration(3725)).toBe('1:02:05');
    expect(duration(null)).toBe('—');
  });
  it('minutesLong', () => {
    expect(minutesLong(25)).toBe('25 min');
    expect(minutesLong(92)).toBe('1 h 32 min');
    expect(minutesLong(120)).toBe('2 h');
  });
  it('count: thousands separators', () => {
    expect(count(0)).toBe('0');
    expect(count(472)).toBe('472');
    expect(count(5318)).toBe('5,318');
  });
  it('sizeWords: the engine\'s size words, GB from a billion bytes, else whole MB (at least 1)', () => {
    expect(sizeWords(1_240_000_000)).toBe('1.2 GB');
    expect(sizeWords(35_400_000)).toBe('35 MB');
    expect(sizeWords(200_000)).toBe('1 MB');
    expect(sizeWords(null)).toBe('—');
  });
  it('megabytes, percent, khz', () => {
    expect(megabytes(19_800_000)).toBe('19.8');
    expect(percent(0.7412)).toBe('74 %');
    expect(percent(null)).toBe('—');
    expect(percent(1)).toBe('100 %');
    expect(khz(16000)).toBe('16.0 kHz');
    expect(khz(20500)).toBe('20.5 kHz');
  });
  it('ago', () => {
    expect(ago(0)).toBe('just now');
    expect(ago(2)).toBe('2 min ago');
    expect(ago(185)).toBe('3 h ago');
    expect(ago(60 * 30)).toBe('yesterday');
    expect(ago(60 * 24 * 4)).toBe('4 days ago');
    expect(ago(null)).toBe('never');
  });
  it('runWhen, dateShort, clock', () => {
    const now = new Date('2026-10-16T22:00:00');
    expect(runWhen('2026-10-16T21:47:00', now)).toBe('Today 21:47');
    expect(runWhen('2026-10-15T21:47:00', now)).toBe('Yesterday 21:47');
    expect(runWhen('2026-10-13T21:47:00', now)).toBe('Tue 13\u00A0Oct');
    expect(dateShort('2026-10-13T21:47:00')).toBe('13\u00A0Oct\u00A02026');
    expect(dateShort('2026-10-13')).toBe('13\u00A0Oct\u00A02026');
    expect(dayMonth('2026-10-03T21:47:00')).toBe('3\u00A0Oct');
    expect(dayMonth(null)).toBe('');
    expect(clock('2026-10-13T09:05:00')).toBe('09:05');
  });
  it('a date never splits across lines: day and month (and year) are joined by no-break spaces', () => {
    const now = new Date('2026-10-16T22:00:00');
    for (const d of [runWhen('2026-11-02T21:47:00', now), dateShort('2026-11-02'), dayMonth('2026-11-02')]) {
      expect(d).not.toMatch(/\d [A-Z][a-z]{2}/);   // no plain blank between a day and its month
      expect(d).toMatch(/2 Nov/);
    }
    expect(dateShort('2026-11-02')).not.toMatch(/Nov 2026/);   // nor between the month and the year
  });
  it('a tooltip of several facts, one a line: a missing one takes no line', () => {
    expect(titleLines('A – T', 'Not in any playlist any more', 'in Techno 2019')).toBe('A – T\nNot in any playlist any more\nin Techno 2019');
    expect(titleLines('A – T', null, 'in Techno 2019')).toBe('A – T\nin Techno 2019');
    expect(titleLines('A – T', null, undefined)).toBe('A – T');
  });
  it('a length cell: a song without a file and no known length shows a dash, not 0:00', () => {
    expect(lengthText(0, { text: 'Waiting' })).toBe('–');
    expect(lengthText(200, { text: 'Waiting' })).toBe('3:20');
    expect(lengthText(0, null)).toBe('0:00');
    expect(lengthText(200, null)).toBe('3:20');
  });
  it('rowAway names why a row\'s file is not there; a file here and a song with none are not away', () => {
    expect([rowAway({ file_state: 'here' }), rowAway({ file_state: 'no_file' })]).toEqual([null, null]);
    expect([rowAway({ file_state: 'offline' }), rowAway({ file_state: 'folder_missing' })]).toEqual(['offline', 'folder_missing']);
  });
  it('plural, artistTitle, runIdFromReport', () => {
    expect(plural(1, 'track')).toBe('1 track');
    expect(plural(3, 'track')).toBe('3 tracks');
    expect(plural(2, 'match', 'matches')).toBe('2 matches');
    expect(noun(1, 'track')).toBe('track');
    expect(noun(0, 'track')).toBe('tracks');
    expect(noun(2, 'match', 'matches')).toBe('matches');
    expect(signed(27)).toBe('+27');
    expect(signed(-4)).toBe('−4');
    expect(signed(0)).toBe('+0');
    expect(artistTitle('Pegassi', 'AEIOU')).toBe('Pegassi – AEIOU');
    expect(artistTitle('', 'AEIOU')).toBe('AEIOU');
    expect(runIdFromReport('/Users/you/Music/Discjockey/.discjockey/reports/2026-10-16_132430.md'))
      .toBe('2026-10-16_132430');
    expect(runIdFromReport(null)).toBeNull();
  });
  it('noteParts turns Markdown links into links, never raw Markdown', () => {
    expect(noteParts('not found · [Beatport](https://www.beatport.com/search?q=a+b) · [Bandcamp](https://bandcamp.com/search?q=a)'))
      .toEqual([{ text: 'not found · ' }, { label: 'Beatport', href: 'https://www.beatport.com/search?q=a+b' },
        { text: ' · ' }, { label: 'Bandcamp', href: 'https://bandcamp.com/search?q=a' }]);
    expect(noteParts('plain')).toEqual([{ text: 'plain' }]);
    expect(noteParts('[x](http://insecure)')).toEqual([{ text: '[x](http://insecure)' }]);
  });
});

describe('keepDots', () => {
  it('keeps each dot with the words before it, so a line never starts with one', () => {
    expect(keepDots('33 tracks · 5 questions · 1 upgrade')).toBe('33 tracks\u00a0· 5 questions\u00a0· 1 upgrade');
    expect(keepDots('No dot here')).toBe('No dot here');
  });
});

describe('qualityWords', () => {
  it('says what the badge means without repeating it', () => {
    expect(qualityWords('good_lossy', '20.1 kHz')).toBe('lossy, hard to hear');
    expect(qualityWords('good_lossy', 'LOSSY')).toBe('hard to hear');
    expect(qualityWords('lossless', 'LOSSLESS')).toBe('verified lossless');
  });
  it('says the sound is not checked yet, whatever the codec guessed', () => {
    expect(qualityWords('lossless', 'LOSSLESS', false)).toBe('sound not checked yet');
    expect(qualityWords('good_lossy', 'LOSSY', false)).toBe('sound not checked yet');
  });
  it('cutoffStat shows nothing for a file whose sound is not checked yet', () => {
    expect(cutoffStat({ status: 'not_lossless', cutoff_hz: null, sound_checked: false })).toBeNull();
    expect(cutoffStat({ status: 'not_lossless', cutoff_hz: null, sound_checked: true })).not.toBeNull();
  });
  it('cutoffStat names the format a fake lossless file really is, from its path', () => {
    const fake = (path: string | null) => cutoffStat({ status: 'fake_lossless', cutoff_hz: 16000, path })!.label;
    expect(fake('/Volumes/Example/x.wav')).toBe('where the highs end · a lossy file inside the WAV');
    expect(fake('Library/A/x.FLAC')).toBe('where the highs end · a lossy file inside the FLAC');
    expect(fake('/m/x.aiff')).toBe('where the highs end · a lossy file inside the AIFF');
    expect(fake('/m/x.aif')).toContain('the AIFF');
    expect(fake('/m/no-extension')).toBe('where the highs end · a lossy file inside a lossless file');
    expect(fake(null)).toBe('where the highs end · a lossy file inside a lossless file');
    expect(fileFormat('/m/x.mp3')).toBeNull();
  });
  it('OFFLINE_WORDS are the folder state line\'s words', () => expect(OFFLINE_WORDS).toBe('Offline: connect the drive'));
  it('says why a file isn\'t there, by the file state', () => {
    const t = (status: 'lossless' | 'missing', file_state: FileState | 'no_file') => ({ status, file_state });
    expect(fileAwayWords(t('lossless', 'here'))).toBeNull();
    expect(fileAwayWords(t('lossless', 'offline'))).toBe('Offline: connect the drive');
    expect(fileAwayWords(t('lossless', 'folder_missing'))).toBe('Folder not found');
    expect(fileAwayWords(t('lossless', 'file_missing'))).toBe("This file isn't there any more.");
    expect(fileAway(t('lossless', 'file_missing'))).toBe(true);
    expect(fileAwayWords(t('missing', 'offline'))).toBeNull();   // no file, nothing to be away
    expect(fileAway(t('missing', 'offline'))).toBe(false);
    expect(fileAwayWords(t('missing', 'no_file'))).toBeNull();   // the song has no file at all (not "here", not away)
    expect(fileAway(t('missing', 'no_file'))).toBe(false);
  });
  it('a row\'s AwayTag says "Missing" for a file that waits as missing (issue 43, plan §5.4)', () => {
    expect(FILE_STATE_TAG).toEqual({ offline: 'Offline', folder_missing: 'Folder not found', file_missing: 'Missing' });
  });
  it('upgradeLabel: "Upgrade ready", plus what it is when it is not lossless', () => {
    expect(upgradeLabel('lossless version')).toBe('Upgrade ready');
    expect(upgradeLabel(undefined)).toBe('Upgrade ready');
    expect(upgradeLabel('256 kbps version')).toBe('Upgrade ready · 256 kbps version');
  });
});

describe('foldText', () => {
  it('drops case and accents', () => expect(foldText('Kölsch MIX É')).toBe('kolsch mix e'));
});

describe('fitMiddle', () => {
  const upTo = (n: number) => (s: string) => s.length <= n;   // a width measured in characters
  const a = 'Example Artist - Some Long Title (REMIX x GUEST EDIT).wav';
  const b = 'Example Artist - Some Long Title (REMIX x GUEST EDIT)(1).wav';
  it('leaves a text that fits whole', () => {
    expect(fitMiddle(a, upTo(a.length))).toBe(a);
    expect(fitMiddle('ab', upTo(1))).toBe('ab');
  });
  it('gives up the middle, both ends stay, so two names with the same start differ at the end', () => {
    const x = fitMiddle(a, upTo(30)), y = fitMiddle(b, upTo(30));
    expect(x.length).toBeLessThanOrEqual(30);
    expect(x).toMatch(/^Example.*….*EDIT\)\.wav$/);
    expect(y).toMatch(/^Example.*….*EDIT\)\(1\)\.wav$/);
    expect(x).not.toBe(y);
  });
  it('uses the room it has: one more character shows at least as much', () => {
    expect(fitMiddle(a, upTo(31)).length).toBeGreaterThanOrEqual(fitMiddle(a, upTo(30)).length);
    expect(fitMiddle(a, upTo(a.length - 1)).length).toBeGreaterThanOrEqual(a.length - 3);   // a blank beside the … is dropped
  });
  it('keeps a character of each end when nothing fits', () => {
    expect(fitMiddle(a, upTo(0))).toBe('E…v');
  });
  it('leaves no blank beside the ellipsis', () => {
    expect(fitMiddle('Artist - Title', upTo(9))).not.toMatch(/ …|… /);
  });
  describe('a place (sep "›"): whole folders give way first', () => {
    const place = 'Rekordbox Library › Old Sets › Bounce › 2019';
    it('stays whole while it fits', () => {
      expect(fitMiddle(place, upTo(place.length), '›')).toBe(place);
    });
    it('drops the middle folders from the front, keeping the first and the last', () => {
      expect(fitMiddle(place, upTo(40), '›')).toBe('Rekordbox Library › … › Bounce › 2019');
      expect(fitMiddle(place, upTo(30), '›')).toBe('Rekordbox Library › … › 2019');
    });
    it('then gives way by characters, in the middle of the shortest form', () => {
      const x = fitMiddle(place, upTo(20), '›');
      expect(x.length).toBeLessThanOrEqual(20);
      expect(x).toMatch(/^Rekord.*….*2019$/);
      // one ellipsis, never the dropped folders' "…" beside the cut's
      for (const w of [12, 16, 20, 24, 27]) expect(fitMiddle(place, upTo(w), '›').split('…').length).toBe(2);
    });
    it('two folders have no middle to drop: characters at once', () => {
      const two = 'Rekordbox Library › Hardtechno';
      expect(fitMiddle(two, upTo(20), '›')).toBe(fitMiddle(two, upTo(20)));
    });
  });
});

describe('formatWords', () => {
  it('a bit depth keeps its hyphen on one line (U+2011); nothing else changes', () => {
    expect(formatWords('FLAC · 24-bit · 96 kHz')).toBe('FLAC · 24\u2011bit · 96 kHz');
    expect(formatWords('a 16-bit/44.1 kHz AIFF')).toBe('a 16\u2011bit/44.1 kHz AIFF');
    expect(formatWords('AIFF 24-bit or above 44.1 kHz → 16-bit')).toBe('AIFF 24\u2011bit or above 44.1 kHz → 16\u2011bit');
    expect(formatWords('Artist - Title [bit-crushed]')).toBe('Artist - Title [bit-crushed]');
    expect(formatWords('Clean name only')).toBe('Clean name only');
  });
});

describe('secondsLeft', () => {
  it('counts down from what was left at the start, on the clock it is given', () => {
    expect(secondsLeft(34, 1_000, 1_000)).toBe(34);
    expect(secondsLeft(34, 1_000, 3_500)).toBe(31.5);
  });
  it('stops at 0 and never grows when the clock is set back', () => {
    expect(secondsLeft(34, 1_000, 99_000)).toBe(0);
    expect(secondsLeft(34, 5_000, 1_000)).toBe(34);
  });
});

describe('headLine', () => {
  it('joins the known parts of a track head line, in order', () => {
    expect(headLine('Lio Sander', 268, 'Hard_Bounce')).toBe('Lio Sander · 4:28 · Hard_Bounce');
    expect(headLine('Lio Sander', null, 'Hard_Bounce')).toBe('Lio Sander · Hard_Bounce');
    expect(headLine('', 268, '')).toBe('4:28');
  });
});

describe('withCount', () => {
  it('joins a label and its count with a dot, a count of 0 included', () => {
    expect(withCount('Weak', 7)).toBe('Weak · 7');
    expect(withCount('Fake', 0)).toBe('Fake · 0');
  });
  it('leaves the label alone when no count was sent', () => {
    expect(withCount('All', undefined)).toBe('All');
    expect(withCount('All', null)).toBe('All');
  });
});

describe('orDash', () => {
  it('shows a sent value as it is, 0 included', () => {
    expect(orDash(0)).toBe('0');
    expect(orDash('74 %')).toBe('74 %');
  });
  it('shows a dash for a value that was not sent', () => {
    expect(orDash(null)).toBe('—');
    expect(orDash(undefined)).toBe('—');
    expect(orDash('')).toBe('—');
  });
});
