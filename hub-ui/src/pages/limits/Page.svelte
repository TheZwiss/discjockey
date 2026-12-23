<script lang="ts">
  // Download limits (design system mockup design-system/limits.html). The page answers three questions in order.
  // Are my accounts okay? The services as SelectCards that carry their state: today's usage (an accent bar) and a
  // status, colour plus shape. How far am I? Today (what's left, the bar, where it comes from) beside the backlog
  // and when it's done, then the last 14 days coloured by pace. Is something wrong? The warning signs, new ones
  // marked NEW until "Got it", each with when it clears, and a slower limit to try when they say "too fast"; on a
  // quiet fortnight they are one line. The panel is the decision: the daily limit on the RiskScale, its verdict in
  // the step's colour, what it does to the backlog and a run, the extra for today, and Back · Save (the one filled
  // button) in the foot. Everything on the scale follows the pointer 1:1; the engine's numbers (days, run) follow
  // limits_what_if, throttled, dimmed while they catch up.
  import { untrack } from 'svelte';
  import {
    Badge, Button, EmptyState, Hint, InfoTip, ListRow, NoteCard, PageHeader, ProblemCard, ProgressBar, RiskScale, Segmented,
    SelectCard, Skeleton, StatCard, StatusMark, Surface, TextField, WriteButton,
  } from '$lib/components';
  import { ListPanelFrame, Panel } from '$lib/frames';
  import { api, runJob } from '$lib/bridge/client';
  import type { Fail, LimitCard, Service, ServiceUsage, WhatIf } from '$lib/bridge/types';
  import { go } from '$lib/router';
  import { dataVersion } from '$lib/stores/hub';
  import { markReady } from '$lib/ready';
  import { view } from '$lib/view';
  import UsageChart from './UsageChart.svelte';
  import {
    HONEST_NOTE, SLIDER_MAX, SUGGESTION_WHY, WHAT_IF_THROTTLE_MS, clampLimit, isChanged, isService,
    pageTitle, saveProblem, type Draft, type SaveProblem,
  } from './limitsModel';

  let { params }: { params: Record<string, string>; query: URLSearchParams } = $props();

  const service = $derived<Service>(isService(params.service) ? params.service : 'qobuz');
  let cards = $state<LimitCard[]>([]);
  let anySetUp = $state(false);
  let usage = $state<ServiceUsage | null>(null);
  let shownFor = $state<Service | null>(null);
  // the service whose numbers are on the page, which lags the route's `service` while that one's read is out or failed:
  // what the page says, saves and asks about is this one
  const shownService = $derived(shownFor ?? service);
  const serviceName = $derived(cards.find((c) => c.service === shownService)?.name ?? '');   // its sent name
  let loaded = $state(view(false, 'loading'));
  let loadError = $state<Fail | null>(null);
  let draft = $state<Draft>({ limit: 60, extra: 0 });
  let whatIf = $state<WhatIf | null>(null);
  let saving = $state(false);
  let saveError = $state<SaveProblem | null>(null);
  let seeing = $state(false);     // "Got it" pressed: the warnings dim at once, before the job confirms
  let retry = $state(0);
  let ready = false;
  let justSaved = false;

  let turn = 0;
  function load() {
    const t = ++turn;
    const want = service;
    void api.limits(want).then((r) => {
      if (t !== turn) return;
      if (r.ok) {
        cards = r.cards;
        anySetUp = r.any_set_up;
        if (!isService(params.service)) {  // #/limits or #/qobuz: open the service the engine names
          void go(`/limits/${r.default_service}`, { replace: true });
          return;
        }
        const keepDraft = usage && shownFor === want && !justSaved && isChanged(draft, usage.setting);
        if (shownFor !== want) { whatIf = null; saveError = null; }
        usage = r.usage;
        shownFor = want;
        loaded = true;
        loadError = null;
        seeing = false;
        if (r.usage && !keepDraft) draft = { limit: r.usage.setting.limit, extra: r.usage.setting.extra_today };
        justSaved = false;
      } else {
        loadError = r;
      }
      if (!ready) { ready = true; markReady('limits'); }
    });
  }
  $effect(() => {
    void $dataVersion;
    void retry;
    void params.service;  // a click on a card loads that service; #/limits loads again once it became #/limits/<service>
    untrack(load);
  });

  // what the draft means: throttled while dragging, only the latest answer counts
  let reqId = 0;
  let lastSent = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    const d = { limit: draft.limit, extra: draft.extra };
    const u = usage;
    if (!u) return;
    untrack(() => {
      if (!isChanged(d, u.setting)) { reqId++; whatIf = u.what_if; return; }
      const wait = Math.max(0, WHAT_IF_THROTTLE_MS - (Date.now() - lastSent));
      timer = setTimeout(() => {
        lastSent = Date.now();
        const id = ++reqId;
        void api.limits_what_if(shownService, d.limit, d.extra).then((r) => { if (id === reqId && r.ok) whatIf = r; });
      }, wait);
    });
    return () => clearTimeout(timer);
  });

  // the number field and the scale edit the same draft
  let limitText = $state('60');
  function syncLimitField() {
    $effect(() => { const v = draft.limit; untrack(() => { if (Number(limitText) !== v) limitText = String(v); }); });
    $effect(() => {
      const v = Number(limitText);
      untrack(() => { if (usage && Number.isFinite(v) && v >= 1 && v !== draft.limit) draft.limit = clampLimit(v, usage.setting.max); });
    });
  }
  syncLimitField();

  async function save() {
    if (!usage) return;
    saving = true;
    saveError = null;
    const r = await runJob(api.save_limits(shownService, draft.limit, draft.extra), { quiet: true });
    saving = false;
    if (!r.ok) {
      saveError = saveProblem(r);
      return;
    }
    justSaved = true;
    // after a failed switch the saved service is the one shown: the route goes back to it, so it is read again
    if (loadError) pick(shownService);
    load();
  }
  function back() {
    if (!usage) return;
    draft = { limit: usage.setting.limit, extra: usage.setting.extra_today };
    saveError = null;
  }
  async function gotIt() {
    seeing = true;
    const r = await runJob(api.mark_warnings_seen(shownService), { success: false });
    if (!r.ok) seeing = false;   // the toast says why; the warnings stay new
  }

  const shown = $derived(whatIf ?? usage?.what_if ?? null);
  const limitChanged = $derived(!!usage && draft.limit !== usage.setting.limit);
  const extraChanged = $derived(!!usage && draft.extra !== usage.setting.extra_today);
  const savesExtra = $derived(extraChanged && draft.extra > 0);   // an extra to save, not one taken back to none
  const changed = $derived(limitChanged || extraChanged);
  // the engine's numbers lag the scale while the answer for the current draft is on its way
  const catching = $derived(!!usage && changed && (shown?.limit !== draft.limit || shown?.extra_today !== draft.extra));
  // the engine suggests at the saved limit; it shows while the draft is still above it
  const tip = $derived(usage?.suggestion && !seeing && draft.limit > usage.suggestion.limit ? usage.suggestion : null);
  const pick = (s: Service) => { if (s !== service) void go(`/limits/${s}`); };
</script>

{#snippet main()}
  <PageHeader title={pageTitle} sub="your own safety limits, not official quotas" />
  {#if loaded}
    <div class="cards" role="tablist" aria-label="Services">
      {#each cards as c (c.service)}
        <SelectCard title={c.name} selected={c.service === (loadError ? shownService : service)} off={!c.set_up} onclick={() => pick(c.service)}
          test="service-card-{c.service}">
          {#if c.status}
            <span class="use"><b>{c.used}</b> of {c.allowance} today</span>
            <ProgressBar value={c.used / Math.max(1, c.allowance)} height={6} label="{c.name} today" />
            <span class="status" data-test="status-{c.service}"><StatusMark tone={c.status.tone} />{c.status.text}</span>
          {:else}
            <span class="use muted">not set up</span>
          {/if}
        </SelectCard>
      {/each}
    </div>
  {/if}

  <!-- a failed read is said above the last numbers read, which would otherwise go stale unnoticed -->
  {#if loadError}
    <ProblemCard kind={loadError.kind} said={loadError.said} onretry={() => retry++} />
  {/if}
  {#if loaded && !usage}
    <Surface kind="card" data-test="limits-not-set-up">
      {#if anySetUp}
        <EmptyState title="{serviceName} is not set up"
          body="It finds better files for tracks Qobuz doesn't have, with its own daily limit."
          action={{ label: `Set up ${serviceName}`, href: `#/settings/${shownService}` }} />
      {:else}
        <EmptyState title="No daily limits to set" body="Only the free sources are in use, so downloads have no daily limit."
          action={{ label: 'Set up Qobuz', href: '#/settings/qobuz' }} />
      {/if}
    </Surface>
  {:else if !usage}
    {#if !loadError}
      <div class="pair" data-test="limits-loading">
        <StatCard value={null} label="today" /><StatCard value={null} label="Backlog" />
      </div>
      <Surface kind="card"><Skeleton height={90} /></Surface>
    {/if}
  {:else}
    <div class="pair">
      <StatCard value={usage.left_today} unit="left of {usage.today.allowance}" label="{usage.name} today"
        data-test="today-card">
        <div class="under">
          <ProgressBar value={usage.today.used / Math.max(1, usage.today.allowance)} height={8} label="Used today" />
          {#if usage.paused}<Hint tone="problem" text="Paused until midnight" />{:else}<span class="line"><Hint text={usage.today_text} /><InfoTip label="When it resets">Resets at midnight{#if usage.last_download_text}{' '}· {usage.last_download_text}{/if}.</InfoTip></span>{/if}
        </div>
      </StatCard>
      <StatCard value={usage.backlog.count} unit={usage.backlog.unit_text} label="Backlog" data-test="still-to-load">
        {#if usage.backlog.done}<span class="done"><StatusMark tone="good" />{usage.backlog.line_text}</span>{:else}<Hint text={usage.backlog.line_text} />{/if}
      </StatCard>
    </div>

    {@const zones = usage.setting.zones}
    <Surface kind="card" label="Last 14 days" summary={usage.days_used_text} data-test="usage">
      {#snippet header()}
        <span class="legend" aria-hidden="true">{#each zones as z (z.name)}<i class={z.tone}></i>{z.name}{/each}</span>
      {/snippet}
      <UsageChart days={usage.days} limit={usage.setting.limit} draft={draft.limit} height={84} />
    </Surface>

    {#if !usage.warning_kinds}
      <Surface kind="card" data-test="warnings-ok">
        <div class="ok"><StatusMark tone="good" /><b>No warning signs</b><Hint text="in the last 14 days" />
          <InfoTip label="What Discjockey watches">{usage.watched_text}</InfoTip></div>
      </Surface>
    {:else}
      {@const fresh = usage.any_new && !seeing}
      {@const kinds = usage.warning_kinds}
      {#snippet warningsSummary()}{kinds} in 14 days {#if !fresh}· seen{/if}{/snippet}
      <Surface kind="list" label="Warning signs" summary={warningsSummary}
        tone={seeing ? usage.signals_seen_tone : usage.signals_tone}
        grow={{ rows: usage.signals_by_kind.length + (tip ? 1 : 0), tall: true }}
        style="--row-cols: 16px minmax(0, 1fr) auto"
        data-test="signals">
        {#snippet header()}
          {#if fresh}<Button size="sm" onclick={gotIt} data-test="got-it">Got it</Button>{/if}
        {/snippet}
        {#if tip}
          <ListRow height={52} test="suggestion">
            {#snippet lead()}<StatusMark tone={tip.tone} />{/snippet}
            {#snippet name()}{tip.text}{/snippet}
            {#snippet sub()}{SUGGESTION_WHY}{/snippet}
            {#snippet trailing()}
              <Button variant="primary" size="sm" onclick={() => (draft.limit = tip.limit)} data-test="try-limit">Try {tip.limit} a day</Button>
            {/snippet}
          </ListRow>
        {/if}
        {#each usage.signals_by_kind as r (r.kind)}
          {#if r.ok}
            <ListRow height={40} test="signal-{r.kind}">
              {#snippet lead()}<StatusMark tone={r.tone} quiet />{/snippet}
              {#snippet name()}<span class="quiet">{r.title}</span>{/snippet}
            </ListRow>
          {:else}
            <ListRow height={52} class={r.new && !seeing ? '' : 'seen'} test="signal-{r.kind}">
              {#snippet lead()}<StatusMark tone={r.tone} />{/snippet}
              {#snippet name()}<b>{r.title}</b>{#if r.new && !seeing}<span class="new"><Badge tone="accent" text="NEW" /></span>{/if}{/snippet}
              {#snippet sub()}{r.latest_text}{/snippet}
              {#snippet trailing()}
                <span class="clears">{r.clears_text}</span><span class="count">{r.count}×</span>
              {/snippet}
            </ListRow>
          {/if}
        {/each}
      </Surface>
    {/if}
  {/if}
{/snippet}

{#snippet head()}
  {#if usage && shown}
    <Surface kind="card" label="Daily limit" data-test="limit">
      {#snippet header()}<span class="field"><TextField bind:value={limitText} type="number" name="limit" label="Daily limit" /></span>{/snippet}
      <div class="value"><span class="v" data-test="limit-value">{draft.limit}</span>
        <span class="per">a day {#if limitChanged}· saved {usage.setting.limit}{/if}</span></div>
      <RiskScale zones={usage.setting.zones} value={Math.min(draft.limit, SLIDER_MAX)} saved={usage.setting.limit} max={SLIDER_MAX}
        label="Daily limit" test="limit-scale"
        onchange={(v) => (draft.limit = v)} />
    </Surface>
    <Surface kind="card" tone={shown.assessment.tone} data-test="verdict">
      <div class="verdict" class:catching><StatusMark tone={shown.assessment.tone} />
        <span class="vt"><b class={shown.assessment.tone}>{shown.assessment.title_text}</b><span>{shown.assessment.sub_text}</span></span>
        <InfoTip label="How sure is this?">{HONEST_NOTE[shownService]}</InfoTip></div>
    </Surface>
    <div class="pair" class:catching>
      <StatCard value={shown.days_compare?.value_text ?? null} unit={shown.days_compare?.unit_text} label="Backlog done in" data-test="days">
        {#if shown.days_compare}
          {#if shown.days_compare.was_text}<span class="was" class:better={shown.days_compare.better}>{shown.days_compare.was_text}</span>{/if}
        {:else if shown.days_to_load_text}<Hint text={shown.days_to_load_text} />{/if}
      </StatCard>
      <StatCard value={shown.run_compare.value_text} unit={shown.run_compare.unit_text} label="One run takes" data-test="run">
        {#if shown.run_compare.was_text}<span class="was" class:better={shown.run_compare.better}>{shown.run_compare.was_text}</span>{/if}
      </StatCard>
    </div>
    <Surface kind="card" label="Extra just for today" data-test="extra">
      {#snippet header()}<Hint text="ends at midnight" />{/snippet}
      <Segmented label="Extra just for today" value={String(draft.extra)} test="extra"
        options={usage.setting.extra_options.map((o) => ({ key: String(o.amount), label: o.label }))}
        onchange={(k) => (draft.extra = Number(k))} />
    </Surface>
  {:else if loaded && !usage}
    <EmptyState title={anySetUp ? `Set up ${serviceName} to give it a daily limit.`
      : 'Each paid service you set up gets its own daily limit.'} />
  {:else if !loadError}
    <Surface kind="card"><Skeleton lines={4} /></Surface>
  {/if}
{/snippet}

{#snippet foot()}
  {#if saveError}
    <NoteCard tone="problem" title={saveError.title ?? undefined} data-test="save-error">{saveError.message}</NoteCard>
  {/if}
  {#if usage}
    <div class="footer" data-test="footer">
      <Button wide data-test="back" onclick={back} disabled={!changed || saving}>
        {#if limitChanged}Back to {usage.setting.limit}{:else}Undo{/if}
      </Button>
      <WriteButton wide variant="filled" data-test="save" busy={saving} disabled={!changed} onclick={save}>
        {#if limitChanged}Save {draft.limit} a day
        {:else if savesExtra}Save +{draft.extra} for today
        {:else}Save{/if}
      </WriteButton>
    </div>
  {/if}
{/snippet}

{#snippet side()}<Panel {head} {foot} />{/snippet}

<div class="page" data-test="limits-page"><ListPanelFrame {main} panel={side} /></div>

<style>
  .page { height: 100%; min-height: 0; }
  .cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--s-3); }
  .use { color: var(--text-muted); font-size: var(--fs-small); font-variant-numeric: tabular-nums; }
  .use b { color: var(--text-strong); font-size: var(--fs-title); font-weight: var(--fw-bold); margin-right: 2px; }
  .muted { color: var(--text-label); }
  .status { display: inline-flex; align-items: center; gap: var(--s-1); font-size: var(--fs-label);
    font-weight: var(--fw-semi); color: var(--text); white-space: nowrap; }
  .pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--s-3); }
  .under { display: flex; flex-direction: column; gap: var(--s-2); }
  .line { display: flex; align-items: center; gap: var(--s-1); min-width: 0; }
  .line > :global(:first-child) { min-width: 0; }
  .done { display: inline-flex; align-items: center; gap: var(--s-2); color: var(--risk-safe); font-weight: var(--fw-semi); }
  .legend { display: inline-flex; align-items: center; gap: var(--s-1); font-size: var(--fs-label); color: var(--text-muted); }
  .legend i { width: 8px; height: 8px; border-radius: 2px; margin-left: var(--s-2); }
  .legend i.good { background: var(--risk-safe); }
  .legend i.warn { background: var(--risk-notice); }
  .legend i.problem { background: var(--risk-high); }
  .ok { display: flex; align-items: center; gap: var(--s-2); }
  .ok b { color: var(--text-strong); font-weight: var(--fw-semi); }
  .quiet { color: var(--text-muted); }
  .new { margin-left: var(--s-2); }
  .clears { color: var(--text-label); font-size: var(--fs-label); white-space: nowrap; }
  .count { min-width: 28px; text-align: right; font-weight: var(--fw-semi); font-variant-numeric: tabular-nums; }
  :global([data-test='signals'] .seen) { opacity: .55; transition: opacity var(--t-state) var(--ease); }
  .field { width: 76px; }
  .value { display: flex; align-items: baseline; gap: var(--s-2); }
  .v { font-size: var(--fs-stat); font-weight: var(--fw-bold); color: var(--text-strong); line-height: 1;
    letter-spacing: var(--ls-stat); font-variant-numeric: tabular-nums; }
  .per { color: var(--text-muted); }
  .verdict { display: flex; align-items: flex-start; gap: var(--s-2); }
  .vt { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
  .vt b { color: var(--text-strong); font-weight: var(--fw-semi); }
  .vt b.problem { color: var(--risk-high); }
  .vt span { color: var(--text-muted); font-size: var(--fs-small); }
  .catching :global(.stat-card .num) { opacity: .55; transition: opacity var(--t-press) var(--ease); }
  .verdict .vt { transition: opacity var(--t-press) var(--ease); }
  .verdict.catching .vt { opacity: .55; }
  .was { color: var(--text-muted); font-size: var(--fs-small); }
  .was.better { color: var(--risk-safe); }
  .footer { display: flex; gap: var(--s-2); }
  .footer > :global(*) { flex: 1; }
</style>
