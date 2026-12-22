<script lang="ts">
  // A problem as the engine says it (`said`, spec §8): its headline, what is left of the message under it, and the way
  // on. The card words nothing itself; `kind` picks no words but the crashed sync's headline, and marks the card
  // (`data-kind`) for the shots and tests.
  // The card is a `Surface` card with the problem tone (design system §4: everything sits in a container; §5 look),
  // and `data-note` marks it as explanation for the rule checker, like NoteCard: its hint and message lines may be
  // long. `compact` is the one-line form that sits inside another control or row (ReadStatus in the page header,
  // a playlist row, a dialog's search): no box of its own, since a box inside a row would be a container in a
  // container (§4), but still marked `data-note`.
  // `actions`: the caller's own recovery control for this problem, set
  // beside the card's own action inside the card, so it sits with the problem it answers instead of loose on the
  // background below it (§4, grouping by proximity; spec §11, Task 10B).
  import type { Snippet } from 'svelte';
  import type { ProblemKind, ProblemWords } from '../bridge/types';
  import { SYNC_CRASHED } from '../copy';
  import { api } from '../bridge/client';
  import { gotoLink } from './problemGoto';
  import Button from './Button.svelte';
  import Surface from './Surface.svelte';

  // `sync`: the problem ended or refused a sync, so a crash is headed as the sync's
  let { said, kind, onretry, report, compact = false, sync = false, actions, alert = false, hint }:
    { said: ProblemWords; kind: ProblemKind; onretry?: () => void; report?: { run_id: string } | null; compact?: boolean;
    /** a problem the user's own action just caused (a start, a search): announced at once (`role=alert`); a card
     *  drawn with its page has no role, so VoiceOver doesn't interrupt on load (final review M11) */
    alert?: boolean;
      sync?: boolean; actions?: Snippet;
    /** the page's own line under the headline: what the problem affects */
    hint?: string } = $props();
  const title = $derived(sync && kind === 'crashed' ? SYNC_CRASHED : said.title_text);
  // the problem's own button, only where this card can carry it out (else Try again)
  const link = $derived(gotoLink(said.action));
  const retry = $derived(said.action?.goto === 'retry' && onretry ? said.action.label : null);
  const openReport = $derived(said.action?.goto === 'report' && report ? { label: said.action.label, run_id: report.run_id } : null);
  // the detail line, minus a lone "Try again." next to a Try again button
  const button = $derived(link?.label ?? retry ?? openReport?.label ?? (onretry && !compact ? 'Try again' : ''));
  const detail = $derived.by(() => {
    const d = said.detail_text ?? '';
    const norm = (x: string) => x.trim().replace(/[.…]+$/, '').toLowerCase();
    return button && norm(d) === norm(button) ? '' : d;
  });
</script>

{#snippet body()}
  <div class="text">
    <p class="title">{title}</p>
    {#if hint}<p class="hint">{hint}</p>{/if}
    {#if detail}<p class="message">{detail}</p>{/if}
  </div>
  {#if button || actions}
    <div class="actions">
      {#if link}<Button size="sm" href={link.href}>{link.label}</Button>
      {:else if retry}<Button size="sm" onclick={onretry}>{retry}</Button>
      {:else if openReport}<Button size="sm" onclick={() => api.open_report(openReport.run_id)}>{openReport.label}</Button>
      {:else if onretry && !compact}<Button size="sm" onclick={onretry}>Try again</Button>{/if}
      {@render actions?.()}
    </div>
  {/if}
{/snippet}

{#if compact}
  <div class="problem compact" role={alert ? 'alert' : undefined} data-kind={kind} data-note="problem">{@render body()}</div>
{:else}
  <Surface kind="card" tone="problem" role={alert ? 'alert' : undefined} data-kind={kind} data-note="problem">
    <div class="problem">{@render body()}</div>
  </Surface>
{/if}

<style>
  .problem { display: flex; gap: var(--s-3); align-items: flex-start; min-width: 0; }
  .compact { align-items: center; }
  .text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .title { color: var(--q-weak); font-weight: var(--fw-semi); }
  .compact .title { font-size: var(--fs-small); }
  .hint { color: var(--text); }
  .message { color: var(--text-muted); font-size: var(--fs-small); user-select: text; -webkit-user-select: text; }
  .compact .message { display: none; }
  .actions { display: flex; gap: var(--s-2); flex-shrink: 0; }
</style>
