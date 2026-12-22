<script lang="ts">
  // A state as colour plus shape (design language §2): ✓ in green, ! in yellow, ▪ in red, a 16 px mark in front of
  // the words that name it ("All good", "Search failed"). `quiet` draws a fine ✓ as an outline, for a check that
  // passed among ones that didn't (Download limits' warning signs). `none` is the neutral "nothing here yet": an empty
  // dashed circle of the same size (the source ladder's account not set up). `back` is a neutral ↩ in a grey ring: a
  // move that will be undone (Playlists' undo confirmation). Decorative: the words beside it carry the state.
  // `tone` is a mark tone as the engine sends it (`StateTone`: good, warn, problem or none) or `back`; a tone with no
  // mark here is a type error, so an engine tone the window cannot draw shows at build time, not as an empty mark.
  import type { StateTone } from '../bridge/types';
  let { tone, quiet = false }: { tone: StateTone | 'back'; quiet?: boolean } = $props();
  const GLYPH: Record<StateTone | 'back', string> = { good: '✓', warn: '!', problem: '▪', none: '', back: '↩' };
</script>

<span class="mark {tone}" class:quiet aria-hidden="true" data-tone={tone}>{GLYPH[tone]}</span>

<style>
  .mark { display: inline-grid; place-items: center; flex: none; width: 16px; height: 16px; border-radius: 50%;
    font-size: var(--fs-label); font-weight: var(--fw-bold); line-height: 1; color: var(--text-on-accent); }
  .good { background: var(--risk-safe); }
  .warn { background: var(--risk-notice); }
  .problem { background: var(--risk-high); }
  .none { border: var(--bw) dashed var(--line-control-hover); }
  .back { color: var(--text-muted); box-shadow: inset 0 0 0 var(--bw) var(--line-control-hover); font-weight: var(--fw-semi); }
  .quiet { background: none; color: var(--risk-safe); box-shadow: inset 0 0 0 var(--bw-accent) var(--risk-safe-line); }
</style>
