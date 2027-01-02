<script lang="ts">
  // The "In rekordbox" card of parked better versions, drawn as the engine sends it (`UpgradeWays`), for one song
  // (UpgradeCards) and for several (UpgradeSelection). It is the only place where the two ways differ, so it is the only
  // choice: with both ways a ChoiceGroup whose picked row lists what happens; otherwise why Same track isn't possible,
  // where it isn't (first: it is the one thing on the card to act on), then what will happen. Its last section says where
  // the old file goes (`kept`) and, where the engine sends one, its tip (quit rekordbox first).
  import type { Outcome, UpgradeWays } from '$lib/bridge/types';
  import { ChoiceGroup, Hint, OutcomeList, Surface, type ChoiceOption } from '$lib/components';
  import type { Way } from './decisionModel';

  let { ways, way, onpick, kept, summary, test, disabled = false }: {
    ways: UpgradeWays;
    /** the way picked (`pickedWay`) */
    way: Way;
    onpick: (way: Way) => void;
    /** where the old file or files go */
    kept: Outcome;
    /** the card's few words without a choice */
    summary: string;
    /** `data-test`s begin with it: `{test}-ways`, `{test}-why`, `{test}-tip` */
    test: 'upgrade' | 'selection';
    /** a job runs: the choice waits */
    disabled?: boolean;
  } = $props();

  const options = $derived(ways.options.map((o): ChoiceOption<Way> => ({ key: o.way, name: o.label, summary: o.summary_text,
    outcomes: o.outcomes, recommended: o.recommended, test: `way-${o.way}` })));
</script>

{#snippet tip()}
  {#if ways.tip_text}<Hint text={ways.tip_text} data-test="{test}-tip" />{/if}
{/snippet}

{#snippet after()}
  <OutcomeList items={[kept]} />
  {@render tip()}
{/snippet}

{#if ways.choice}
  <ChoiceGroup label={ways.title_text} {options} value={way} onchange={onpick} foot={after} {disabled} test="{test}-ways" />
{:else}
  <Surface kind="card" label={ways.title_text} {summary} data-test="{test}-ways" data-choice="false">
    <div class="fixed">
      {#if ways.reason_text}<Hint text={ways.reason_text} wrap class="reason" data-test="{test}-why" />{/if}
      <OutcomeList items={[...ways.options[0].outcomes, kept]} />
      {@render tip()}
    </div>
  </Surface>
{/if}

<style>
  .fixed { display: flex; flex-direction: column; gap: var(--s-2); }
  /* why Same track can't run, and what to do: read as a sentence, not as the faintest line of the card */
  .fixed :global(.reason) { color: var(--text); }
</style>
