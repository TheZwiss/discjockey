<script lang="ts">
  // The import of the user's own music as one card (plan library stage 4, W6), shared by Settings → Watched folders
  // and Setup's "Your existing music": while it runs, its phase line over a live bar with Stop at the card head's
  // end; once stopped, how many files are left; at its end, how many came in. The import starts by itself (D14);
  // this card only follows it. Presentational: `status` is the engine's `import_status` (its state, line, bar and
  // card tone as sent); `job` is the hub's write job, whose last `ImportProgress` event says the phase between two
  // reads while this window's own import runs, and whose `stopping` is the window's own state.
  // `oncontinue`: Continue import inside the card (Setup, whose step actions sit in their cards); Settings keeps it in
  // its panel foot instead and passes none.
  import type { ImportStatus, JobSnap } from '$lib/bridge/types';
  import Button from './Button.svelte';
  import ProgressBar from './ProgressBar.svelte';
  import StatusMark from './StatusMark.svelte';
  import Surface from './Surface.svelte';
  import WriteButton from './WriteButton.svelte';

  let { status, job = null, onstop, oncontinue, continueFilled = false, starting = false, test = 'import-card' }: {
    status: ImportStatus; job?: JobSnap | null; onstop?: () => void; oncontinue?: () => void; continueFilled?: boolean;
    starting?: boolean; test?: string;
  } = $props();

  // this window's own running import: its newest event is fresher than the last read
  const live = $derived(job?.kind === 'import' && job.running ? job.last?.ImportProgress ?? null : null);
  const line = $derived(live?.text ?? status.state_text ?? '');
  const share = $derived(live ? live.share : status.share);
  const stopping = $derived(job?.kind === 'import' && job.running && job.stopping);
</script>

<Surface kind="card" label="Import" tone={status.tone} data-test={test} data-kind={status.state}>
  {#snippet header()}
    {#if status.state === 'running' && onstop}
      <Button size="sm" busy={stopping} busyLabel="Stopping" disabled={stopping} onclick={onstop}
        data-test="{test}-stop">Stop</Button>
    {/if}
  {/snippet}
  {#if status.state === 'running'}
    <div class="run">
      <span class="line" data-test="{test}-line">{line}</span>
      <ProgressBar value={share} pace="live" label={line} />
    </div>
  {:else}
    <div class="state">
      {#if status.state === 'done'}<StatusMark tone="good" />{:else if status.state === 'failed'}<StatusMark tone="problem" />
      {:else}<StatusMark tone="warn" />{/if}
      <span class="text" data-test="{test}-line">{line}</span>
    </div>
    {#if status.can_continue && oncontinue}
      <div><WriteButton variant={continueFilled ? 'filled' : 'primary'} size="sm" busy={starting} onclick={oncontinue}
        data-test="{test}-continue">Continue import</WriteButton></div>
    {/if}
  {/if}
</Surface>

<style>
  .run { display: flex; flex-direction: column; gap: var(--s-2); min-width: 0; }
  .line { color: var(--text-strong); font-variant-numeric: tabular-nums; min-width: 0; overflow: hidden;
    text-overflow: ellipsis; white-space: nowrap; }
  .state { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: var(--s-2); align-items: start; min-width: 0; }
  /* the stopped and done lines are sentences: they wrap inside the card, beside the mark's gutter */
  .text { color: var(--text-strong); line-height: 1.45; overflow-wrap: anywhere; }
</style>
