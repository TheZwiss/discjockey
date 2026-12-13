<script lang="ts">
  // End screen (design system §8 End), on ColumnFrame: the page header with Full report, stat cards (added with its
  // quality bar, then moved · need you as a pair: the up-to-date panel's numbers and composition), the notes the cards can't
  // count (stopped, the sync's Auto-upgrade line, upgrades to review, waiting), then Needs you, one list per playlist
  // folder of the new files (under a hint to add them in rekordbox; Show in Finder opens each), the sync's Auto-upgrade
  // (issue 33 stage C: one list in up to three parts, split by each track's state in the run's block: "Upgraded" with
  // how each went, "Still waiting" with a short sub ("Waits for rekordbox to be closed" / "Waits for your next sync")
  // and Review →, and "Couldn't go in" with To-do's short reason as the sub, the full sentence as the row's tooltip and
  // Fix →; an empty part is left out, a run whose switch was off has none; issue 43 adds a card of its own after that list,
  // headed by the engine's section label ("Better versions put in (their files were missing)") with its own count: a missing
  // song whose parked better version went in, with the engine's sentence as its sub (wrapping, never cut) and the
  // quality it has now as its badge, also in a run whose switch was off) and Other
  // changes, all list Surfaces of ListRows. Every list keeps the action's slot, so the badges share one right edge. The foot holds Done, the one
  // filled button, or Sync the rest → with Done beside it.
  // A failed sync JobFinished shows its ProblemCard (a problem-tone card) in the same frame; Back to the plan in the
  // foot is the way on. A crash is filed with a crash note as the run's report, so its card opens it (Open report).
  import { onMount } from 'svelte';
  import { Badge, Button, Cover, ExternalLink, Hint, ListRow, ListSection, PageHeader, ProblemCard, QualityBar, StatCard,
    Surface } from '$lib/components';
  import { ColumnFrame } from '$lib/frames';
  import { api } from '$lib/bridge/client';
  import type { Result, RunDetail } from '$lib/bridge/types';
  import type { Readable } from 'svelte/store';
  import type { RunState } from '$lib/stores/run';
  import { markReady } from '$lib/ready';
  import { go } from '$lib/router';
  import { artistTitle, noteParts, plural } from '$lib/format';
  import { dismissJob, endRunId } from './view';
  import { fixHref, rowBadge } from './results';
  import { endModel, endTitle, otherDetail } from './endModel';

  // `run`: the sync whose end this may be (the window's own or the Terminal's, liveSource.ts); its live facts (a failure,
  // the plan's new songs) count only when `run_id` is its report: a past run opened by its id is the report alone
  let { run_id, run }: { run_id: string | null; run: Readable<RunState> } = $props();
  let detail = $state<RunDetail | null>(null);
  let loadError = $state<string | null>(null);

  const mine = $derived($run.job_kind === 'sync' && ($run.phase === 'finished' || $run.phase === 'failed')
    && endRunId($run) === run_id);
  const failed = $derived(mine && $run.phase === 'failed' && !!$run.job_finished);
  const jobResult = $derived(($run.job_finished?.result ?? null) as { report?: string; new_since_plan?: string[] } | null);
  const newSince = $derived(mine && run_id ? jobResult?.new_since_plan?.length ?? null : null);
  const m = $derived(detail ? endModel(detail, newSince) : null);
  // the Auto-upgrade parts in one list (Upgraded, Still waiting, Couldn't go in); the placed ones have a card of their own
  const autoMain = $derived(m?.auto.filter((p) => p.key !== 'placed') ?? []);
  const autoPlaced = $derived(m?.auto.find((p) => p.key === 'placed') ?? null);
  // a failed sync names its outcome like every other end title; the card under it says why
  const title = $derived(failed ? "Sync didn't finish" : m?.title ?? endTitle(mine ? $run.run_finished?.exit_code : null));
  const problem = $derived($run.job_finished?.problem ?? 'crashed');
  const REVIEW = '#/todo?filter=upgrade_ready';
  const COLS = '--row-cols: 40px minmax(0, 1fr) auto';

  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
  onMount(() => {
    if (failed || !run_id) { markReady('sync'); return; }
    void (async () => {
      let r = await api.run(run_id);
      // the run is filed right after its JobFinished; one retry covers that moment
      if (!r.ok) { await wait(500); r = await api.run(run_id); }
      if (r.ok) detail = r.run; else loadError = r.message;
      markReady('sync');
    })();
  });

  function dismiss() { if ($run.job_id !== null) dismissJob($run.job_id); }
  function back() { dismiss(); void go('/sync'); }
  function done() { dismiss(); void go('/'); }
</script>

<!-- one result: cover · Artist – Title over its detail line · badge · action slot (Fix → or Review →) -->
{#snippet row(r: Result, detailLine: string, action: 'fix' | 'review' | 'review-row' | null, shops = false, badged = true, tip = '', wrap = false)}
  {@const b = rowBadge(r)}
  {@const fix = action === 'fix' ? fixHref(r) : null}
  {@const reviewRow = action === 'review-row' ? fixHref(r) : null}
  <ListRow item={r.track_id} test="end-row" data-section={r.section} title={artistTitle(r.artist, r.title)} height={52} {wrap}>
    {#snippet lead()}<Cover url={r.cover_url ?? null} seed={r.track_id ?? r.title} size={40} />{/snippet}
    {#snippet name()}{artistTitle(r.artist, r.title)}{/snippet}
    {#snippet sub()}
      {#if detailLine}<span title={tip || detailLine}>{detailLine}</span>{/if}
      {#if shops}
        {#each noteParts(r.note) as p, j (j)}{#if 'href' in p}<span class="shop"><ExternalLink href={p.href} label={p.label} /></span>{/if}{/each}
      {/if}
    {/snippet}
    {#snippet trailing()}
      {#if badged}<Badge tone={b.tone} text={b.text} />{/if}
      <span class="act">
        {#if fix}<Button variant="link" size="sm" href={fix} data-test="end-fix">Fix →</Button>
        {:else if reviewRow}<Button variant="link" size="sm" href={reviewRow} data-test="end-review">Review →</Button>
        {:else if action === 'review'}<Button variant="link" size="sm" href={REVIEW}>Review →</Button>{/if}
      </span>
    {/snippet}
  </ListRow>
{/snippet}

{#snippet header()}
  <PageHeader {title} sub={failed ? undefined : m?.sub}>
    {#snippet actions()}
      {#if m && run_id && !failed}
        <Button variant="link" size="sm" onclick={() => run_id && api.open_report(run_id)} data-test="open-report">
          Full report ↗</Button>
      {/if}
    {/snippet}
  </PageHeader>
{/snippet}

{#snippet content()}
  {@render header()}
  {#if failed && $run.job_finished}
    <div data-test="sync-failed" data-problem={problem}>
      <!-- a crash under "Sync didn't finish" is "Something went wrong": the sync wording ("The sync stopped
           unexpectedly") would say the title again -->
      <ProblemCard kind={problem} message={$run.job_finished.message} sync={problem !== 'crashed'}
        service={$run.job_finished.service ?? null} report={run_id ? { run_id } : null} />
    </div>
  {:else if loadError}
    <ProblemCard kind="refused" message={loadError} />
  {:else if !m}
    <!-- the stat cards themselves with "—" and a waiting bar: the blocks hold their own shape and height, so nothing
         jumps when the numbers draw (final review I4) -->
    <div class="stats" aria-busy="true" data-test="sync-totals-wait">
      <StatCard value={null} label="added"><QualityBar by_quality={null} height={6} legend /></StatCard>
      <div class="pair"><StatCard value={null} label="moved" /><StatCard value={null} label="need you" /></div>
    </div>
  {:else}
    <div class="stats" data-test="sync-totals">
      <StatCard value={m.stats.added} label="added" valueTest="end-added">
        {#if m.stats.byQuality}<QualityBar by_quality={m.stats.byQuality} height={6} legend />{/if}
      </StatCard>
      <div class="pair">
        <StatCard value={m.stats.moved} label="moved" valueTest="end-moved" />
        <StatCard value={m.stats.needs} label={m.stats.needs === 1 ? 'needs you' : 'need you'} valueTest="end-needs" />
      </div>
    </div>

    {#if m.notes.length}
      <Surface kind="list" data-test="sync-notes" style="--row-cols: minmax(0, 1fr) auto">
        {#each m.notes as n (n.test)}
          <ListRow test={n.test} title={n.text}>
            {#snippet name()}{n.text}{/snippet}
            {#snippet trailing()}{#if n.review}<Button variant="link" size="sm" href={REVIEW}>Review →</Button>{/if}{/snippet}
          </ListRow>
        {/each}
      </Surface>
    {/if}

    {#if m.needs.length}
      <Surface kind="list" label="Needs you" summary={String(m.needs.length)} data-test="sync-needs-you" style={COLS}>
        {#each m.needs as r, i (i)}{@render row(r, r.folder, 'fix', true)}{/each}
      </Surface>
    {/if}

    {#if m.added.length}
      <div class="added" data-test="sync-added">
        <Hint text="Add the new files in rekordbox: Show in Finder opens each folder." data-test="end-rekordbox" />
        {#each m.added as g (g.folder)}
          <Surface kind="list" label={g.folder} summary={plural(g.rows.length, 'new track')} data-test="end-group"
            data-folder={g.folder} style={COLS}>
            {#snippet header()}
              <Button variant="link" size="sm" onclick={() => api.reveal(g.reveal)}
                title="Open the folder to add the new files in rekordbox" data-test="end-reveal">Show in Finder ↗</Button>
            {/snippet}
            {#each g.rows as r, i (r.track_id ?? i)}{@render row(r, r.note, null)}{/each}
          </Surface>
        {/each}
      </div>
    {/if}

    {#if autoMain.length}
      <!-- the first part names the list; the others are sections among its rows. No quality badge on the waiting and
           refused rows: they are not files of this sync, the reason is their second line -->
      <Surface kind="list" label={autoMain[0].label} summary={String(autoMain[0].rows.length)}
        summaryTest={`sync-auto-${autoMain[0].key}`} data-test="sync-auto-upgrade-list" style={COLS}>
        {#each autoMain as part, k (part.key)}
          {#if k > 0}
            <ListSection label={part.label} summary={String(part.rows.length)} test={`sync-auto-${part.key}`} />
          {/if}
          {#each part.rows as x, i (x.r.track_id ?? i)}
            {@render row(x.r, x.sub, part.key === 'waiting' ? 'review-row' : part.key === 'refused' ? 'fix' : null, false,
              part.key === 'upgraded', x.tip)}
          {/each}
        {/each}
      </Surface>
    {/if}

    {#if autoPlaced}
      <!-- the missing songs whose parked better version went in: their own card, headed by the engine's section label
           with the count of the rows it sent; the engine's sentence is the row's sub, whole (it wraps) -->
      <Surface kind="list" label={autoPlaced.label} summary={String(autoPlaced.rows.length)}
        summaryTest="sync-auto-placed" data-test="sync-auto-placed-list" style={COLS}>
        {#each autoPlaced.rows as x, i (x.r.track_id ?? i)}
          {@render row(x.r, x.sub, null, false, true, x.tip, true)}
        {/each}
      </Surface>
    {/if}

    {#if m.other.length}
      <Surface kind="list" label="Other changes" summary={String(m.other.length)} data-test="sync-other" style={COLS}>
        {#each m.other as r, i (r.track_id ?? i)}
          {@render row(r, otherDetail(r), r.section === 'upgrade_ready' ? 'review' : null)}
        {/each}
      </Surface>
    {/if}
  {/if}
{/snippet}

{#snippet foot()}
  <div class="acts">
    {#if failed}
      <Button onclick={back} data-test="back-to-plan">Back to the plan</Button>
      <Button variant="filled" onclick={done} data-test="sync-done-button">Done</Button>
    {:else if m?.syncRest}
      <Button onclick={done} data-test="sync-done-button">Done</Button>
      <Button variant="filled" onclick={back} data-test="back-to-plan">Sync the rest →</Button>
    {:else}
      <Button variant="filled" onclick={done} data-test="sync-done-button">Done</Button>
    {/if}
  </div>
{/snippet}

<div class="end" data-test="sync-end" data-run={run_id ?? ''} data-state={failed ? 'failed' : detail ? 'loaded' : 'loading'}>
  <ColumnFrame {content} {foot} />
</div>

<style>
  .end { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  /* the up-to-date panel's composition (same numbers, §11): added with its quality bar across, then moved · need you
     as a pair, each card as tall as what it holds, so none is an empty box */
  .stats { display: flex; flex-direction: column; gap: var(--s-3); }
  .pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--s-3); }
  .added { display: flex; flex-direction: column; gap: var(--s-3); }
  .shop { margin-left: var(--s-3); }
  /* the action's slot, in every list of the view, so the badges share one right edge whether or not a row has an
     action; the same 64 px as the running view's (RunList) */
  .act { display: inline-flex; justify-content: flex-end; min-width: var(--w-row-action); }
  /* the actions sit at the foot's right edge, the filled one last (macOS: the default button at the right) */
  .acts { margin-left: auto; display: flex; align-items: center; gap: var(--s-2); }
</style>
