import { describe, expect, it } from 'vitest';
import { NAV } from './keys';
import { navTip, railPill } from './sidebarModel';

describe('the sidebar\'s words and marks', () => {
  const quiet = { todo_text: null, limits_warning_text: null };
  const busy = { todo_text: '5 to look at', limits_warning_text: 'a warning sign to look at, or a service paused today' };
  const running = { index: 12, total: 40 };
  it('a quiet page\'s tooltip is its name, and so is every page\'s before the sidebar is read', () => {
    for (const side of [quiet, null]) {
      expect(NAV.map((n) => navTip(n.key, n.label, side, null))).toEqual(NAV.map((n) => n.label));
    }
  });
  it('To-do and Download limits add the signal the engine sends', () => {
    expect(navTip('todo', 'To-do', busy, running)).toBe('To-do · 5 to look at');
    expect(navTip('limits', 'Download limits', busy, running))
      .toBe('Download limits · a warning sign to look at, or a service paused today');
    expect(navTip('library', 'Library', busy, running)).toBe('Library');
  });
  it('a running sync says how far it is', () => {
    expect(navTip('sync', 'Sync', quiet, running)).toBe('Sync · syncing, 12 of 40');
    expect(navTip('sync', 'Sync', quiet, { index: 0, total: null })).toBe('Sync · reading playlists');
  });
  it('the rail\'s pill holds two digits', () => {
    expect([railPill(0), railPill(7), railPill(99), railPill(312)]).toEqual([null, '7', '99', '99+']);
  });
});
