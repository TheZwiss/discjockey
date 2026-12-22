<script lang="ts">
  // Setup's foot (ColumnFrame `foot`): Back · the reason Continue is off · Continue. Whether Continue is off, why and
  // whether it is the filled button are the engine's (the step's `SetupStepRow`): it is the screen's one filled
  // button once the step is done; before that the step's own main action (Connect, Qobuz's Sign in, Check again) is
  // the filled one. On the last step the same button reads Finish.
  import { Button, Hint } from '$lib/components';
  let { onback = null, backOff = false, why = null, blocked, waiting = false, filled, oncontinue, label = 'Continue' }: {
    onback?: (() => void) | null; backOff?: boolean; why?: string | null;
    /** the engine says Continue is off on this step (`SetupStepRow.blocked`) */
    blocked: boolean;
    /** the step on screen waits for something it started: Continue waits too */
    waiting?: boolean;
    /** Continue is the filled button (`SetupStepRow.continue_filled`: an optional step not done yet lets you go on
     *  while its own main action stays the filled one) */
    filled: boolean;
    oncontinue: () => void;
    /** Continue, or Finish on the last step */
    label?: string;
  } = $props();
</script>

{#if onback}<Button onclick={onback} disabled={backOff} data-test="back">Back</Button>{/if}
<span class="why">{#if why}<Hint text={why} data-test="next-why" />{/if}</span>
<Button variant={filled && !waiting ? 'filled' : 'secondary'} disabled={blocked || waiting} title={why ?? undefined} onclick={oncontinue}
  data-test="next">{label}</Button>

<style>
  /* the reason sits right beside the button it explains (one line, ends in "…" when long) */
  .why { flex: 1; min-width: 0; display: flex; justify-content: flex-end; }
</style>
