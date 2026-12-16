import { describe, expect, it } from 'vitest';
import { VIEW_REASONS, view } from './view';

describe('view', () => {
  it('returns the very value it is given, whatever the reason', () => {
    const row = { id: 1 };
    expect(view(row, 'selection')).toBe(row);
    expect(view(42, 'width')).toBe(42);
    expect(view(null, 'hover')).toBeNull();
  });

  it('VIEW_REASONS is the closed list, in this order', () => {
    expect([...VIEW_REASONS]).toEqual(['layout', 'width', 'open_panel', 'selection', 'focus', 'hover', 'scroll',
      'player', 'timer', 'draft', 'view_pref', 'loading']);
  });

  it('a reason outside the list does not compile', () => {
    // @ts-expect-error 'colour' is not a view reason; npm run check holds this line
    expect(view(1, 'colour')).toBe(1);
  });
});
