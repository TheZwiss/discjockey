import { describe, expect, it } from 'vitest';
import { musicGate, newFolderPath, parentOf } from './musicFolder';
import type { MusicState, SetupStatus } from './bridge/types';

const setup = (state: MusicState) =>
  ({ music: { state, path: state === 'not_chosen' ? null : '/Volumes/DJ SSD/Discjockey', suggested: '/Users/you/Music/Discjockey' } }) as unknown as SetupStatus;

describe('musicGate', () => {
  it('waits for the first answer', () => expect(musicGate(null)).toBeNull());
  it('ok is the app as usual', () => expect(musicGate(setup('ok'))).toBeNull());
  it('not chosen sends to Setup', () => expect(musicGate(setup('not_chosen'))).toBe('setup'));
  it('missing shows the missing screen', () => expect(musicGate(setup('missing'))).toBe('missing'));
});

describe('newFolderPath', () => {
  it('adds Discjockey to the parent', () => {
    expect(newFolderPath('/Users/you/Music')).toBe('/Users/you/Music/Discjockey');
    expect(newFolderPath('/Volumes/DJ SSD/')).toBe('/Volumes/DJ SSD/Discjockey');
    expect(newFolderPath('/')).toBe('/Discjockey');
  });
});

describe('parentOf', () => {
  it('drops the last part', () => {
    expect(parentOf('/Users/you/Music/Discjockey')).toBe('/Users/you/Music');
    expect(parentOf('/Volumes/DJ SSD/Discjockey')).toBe('/Volumes/DJ SSD');
    expect(parentOf('/Users/you/Music/')).toBe('/Users/you');
    expect(parentOf('/Volumes')).toBe('/');
    expect(parentOf('/')).toBe('/');
  });
});
