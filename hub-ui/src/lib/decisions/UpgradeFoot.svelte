<script lang="ts">
  // The upgrade decision's foot (mockup todo-decisions), the same in To-do's and the Library's details: the button of the
  // picked way (`upgrade.ways`, the pick held by the flow UpgradeCards reads too) as the screen's one filled button,
  // the discard (`upgrade.discard`) under it, and when a replace can be undone. Both buttons' words are the engine's.
  // When the sync met rekordbox open for this upgrade (`auto_waits`, stage C plan §6.3), the waiting sentence is a
  // Hint under the actions.
  import type { Upgrade } from '$lib/bridge/types';
  import { Hint, WriteButton } from '$lib/components';
  import { AUTO_WAITS_HINT } from './decisionModel';
  import type { UpgradeFlow } from './flows.svelte';

  let { track_id, rev, upgrade, flow }: { track_id: string; rev: string | null; upgrade: Upgrade; flow: UpgradeFlow } = $props();
  const way = $derived(flow.way(upgrade.ways));
  const replace = $derived(upgrade.ways.options.find((o) => o.way === way)!.button);
  const discard = $derived(upgrade.discard);
</script>

<WriteButton variant="filled" wide busy={flow.busy === way} disabled={replace.blocked || (flow.busy !== null && flow.busy !== way)}
  title={replace.blocked_text ?? replace.tip_text ?? undefined} onclick={() => flow.upgrade(track_id, way, rev)}
  data-test="upgrade-replace" data-mode={way}>{replace.label}</WriteButton>
<WriteButton wide busy={flow.busy === 'discard'} disabled={discard.blocked || (flow.busy !== null && flow.busy !== 'discard')}
  title={discard.blocked_text ?? discard.tip_text ?? undefined} onclick={() => flow.upgrade(track_id, 'discard', rev)}
  data-test="upgrade-discard">{discard.label}</WriteButton>
<div class="centered">
  {#if upgrade.auto_waits}<Hint text={AUTO_WAITS_HINT} wrap data-test="auto-waits" />{/if}
  <Hint text="You can undo a replace until you press Done" />
</div>

<style>
  .centered { display: flex; flex-direction: column; gap: var(--s-1); }
  .centered :global(.hint) { text-align: center; }
</style>
