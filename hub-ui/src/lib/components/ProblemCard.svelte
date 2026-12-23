<script lang="ts">
  // A problem as the engine says it (`said`, spec §8): its headline, what is left of the message under it, and the way
  // on. The card words nothing itself; `kind` picks no words, it only marks the card (`data-kind`) for the shots and
  // tests.
  // The card is a `Surface` card with the problem tone (design system §4: everything sits in a container; §5 look),
  // and `data-note` marks it as explanation for the rule checker, like NoteCard: its hint and message lines may be
  // long. `compact` is the one-line form that sits inside another control or row (ReadStatus in the page header,
  // a playlist row, a dialog's search): no box of its own, since a box inside a row would be a container in a
  // container (§4), but still marked `data-note`. It has room for the headline only, so the detail is the headline's
  // tooltip, and VoiceOver reads it where it stands.
  // A card given `onretry` offers it in both forms ("Try again", or the engine's own words for a retry), unless the
  // engine names another way on. A caller whose own control beside the card does the same passes none (ReadStatus's
  // Read playlists, the add row's Add).
  import type { ProblemKind, ProblemWords } from '../bridge/types';
  import { api } from '../bridge/client';
  import { gotoLink } from './problemGoto';
  import Button from './Button.svelte';
  import Surface from './Surface.svelte';
  import { tip } from './tip';

  let { said, kind, onretry, report, compact = false, alert = false, hint }:
    { said: ProblemWords; kind: ProblemKind; onretry?: () => void; report?: { run_id: string } | null; compact?: boolean;
    /** a problem the user's own action just caused (a start, a search): announced at once (`role=alert`); a card
     *  drawn with its page has no role, so VoiceOver doesn't interrupt on load (final review M11) */
    alert?: boolean;
    /** the page's own line under the headline: what the problem affects */
    hint?: string } = $props();
  // the problem's own button, only where this card can carry it out (else Try again)
  const link = $derived(gotoLink(said.action));
  const retry = $derived(said.action?.goto === 'retry' && onretry ? said.action.label : null);
  const openReport = $derived(said.action?.goto === 'report' && report ? { label: said.action.label, run_id: report.run_id } : null);
  // the detail line, minus a lone "Try again." next to a Try again button
  const button = $derived(link?.label ?? retry ?? openReport?.label ?? (onretry ? 'Try again' : ''));
  const detail = $derived.by(() => {
    const d = said.detail_text ?? '';
    const norm = (x: string) => x.trim().replace(/[.…]+$/, '').toLowerCase();
    return button && norm(d) === norm(button) ? '' : d;
  });
</script>

{#snippet body()}
  <div class="text">
    <p class="title" use:tip={compact ? detail : null}>{said.title_text}</p>
    {#if hint}<p class="hint">{hint}</p>{/if}
    {#if detail}<p class="message" class:sr-only={compact}>{detail}</p>{/if}
  </div>
  {#if button}
    <div class="actions">
      {#if link}<Button size="sm" href={link.href}>{link.label}</Button>
      {:else if retry}<Button size="sm" onclick={onretry}>{retry}</Button>
      {:else if openReport}<Button size="sm" onclick={() => api.open_report(openReport.run_id)}>{openReport.label}</Button>
      {:else}<Button size="sm" onclick={onretry}>Try again</Button>{/if}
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
  /* one line: the button follows the headline, not the far edge of a wide page. `relative` holds the detail's
     `.sr-only` box, which would otherwise be placed against the page */
  .compact .text { flex: 0 1 auto; position: relative; }
  .text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .title { color: var(--q-weak); font-weight: var(--fw-semi); }
  .compact .title { font-size: var(--fs-small); }
  .hint { color: var(--text); }
  .message { color: var(--text-muted); font-size: var(--fs-small); user-select: text; -webkit-user-select: text; }
  .actions { display: flex; gap: var(--s-2); flex-shrink: 0; }
</style>
