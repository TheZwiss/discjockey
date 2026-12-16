// view(): the marker for state that stays in the window (design §9.1: layout and geometry, which panel is open,
// focus, selection, scroll, hover, audio playback, timers, an unsent draft, per-window view preferences; `loading`
// is §8.4's). The logic check (`scripts/logic.mjs`, rule `derive`) lets a value reach the screen unchanged when it
// is view state, and view state is exactly what is declared as
//
//     let open = $state(view(false, 'open_panel'));
//     sel = $state.raw(view<Row | null>(null, 'selection'));
//
// Only `$state(view(…))` and `$state.raw(view(…))` declarations make view values. Wrapping a computation in `view()`
// exempts nothing: a `view()` anywhere else is an error of the check, and a payload value put into view state is
// still a payload value where it is read.
//
// At run time `view()` returns its value; the reason is read by the checker only. VIEW_REASONS is the one source
// of the reasons, in this order: the checker's messages, the allow file's view entries and the shots' view reasons
// are all checked against it (this file is also loaded by vitest, which must not need the TypeScript program).
export const VIEW_REASONS = ['layout', 'width', 'open_panel', 'selection', 'focus', 'hover', 'scroll', 'player',
  'timer', 'draft', 'view_pref', 'loading'] as const;
export type ViewReason = (typeof VIEW_REASONS)[number];

export function view<T>(value: T, reason: ViewReason): T {
  void reason;
  return value;
}
