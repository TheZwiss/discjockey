<script lang="ts">
  // Settings (spec settings-setup §3, mockup design-system/settings.html): the one home for every login and option.
  // The main column answers "where does my music come from?" first (the source ladder, its rungs lit by what is
  // signed in), then lists every setting in three groups, each row with the one line that says its state. The panel
  // is the selected row: an AccountPanel for the download services (what the login gives, its state, the sign-in),
  // YouTube Music's own panel (its Liked music choice), the Upgrades panel (its one switch), a RowPanel for the rest. Every service row leads with its
  // own logo (ServiceMark), the others with a glyph. `#/settings` opens the first row that needs the user. A click on a ladder rung or chip
  // opens its row, so the ladder doubles as a map of the settings below it.
  import { untrack } from 'svelte';
  import { api } from '$lib/bridge/client';
  import type { DownloadsView, DownloadsViewSpotify, ProblemKind, SetupTools, StateTone } from '$lib/bridge/types';
  import {
    AccountFlow, AccountPanel, ListRow, ListSection, PageHeader, ProblemCard, ServiceMark, Skeleton, SourceLadder,
    StatusMark, Surface, WatchedFoldersFlow, accountBlocked,
  } from '$lib/components';
  import { ListPanelFrame } from '$lib/frames';
  import { go } from '$lib/router';
  import { bumpData, dataVersion, hub, refreshHub, writeBlockedReason } from '$lib/stores/hub';
  import { markReady } from '$lib/ready';
  import { sayInBody } from '$lib/stores/shell';
  import FoldersPanel from './FoldersPanel.svelte';
  import RowPanel from './RowPanel.svelte';
  import UpgradesPanel from './UpgradesPanel.svelte';
  import YouTubeMusicPanel from './YouTubeMusicPanel.svelte';
  import { ROW_GROUPS, ROW_LEADS, ROW_NAMES, isAccountRow, isSettingsRow, type SettingsRow } from './settingsModel';

  let { params }: { params: Record<string, string>; query: URLSearchParams } = $props();

  const row = $derived<SettingsRow | null>(isSettingsRow(params.row) ? params.row : null);

  let downloads = $state<DownloadsView | null>(null);
  let spotify = $state<DownloadsViewSpotify | null>(null);
  let downloadsError = $state<{ kind: ProblemKind; message: string } | null>(null);
  let tools = $state<SetupTools | null>(null);
  let toolsError = $state<{ kind: ProblemKind; message: string } | null>(null);
  let reports = $state<number | null>(null);
  let retry = $state(0);
  let ready = false;

  // only the newest answer of each read counts
  let turn = 0;
  function load(): Promise<void> {
    const t = ++turn;
    if (!tools) toolsError = null;  // Try again shows the skeleton until it answers
    return Promise.all([api.downloads_view(), api.setup_check_tools(), api.runs()]).then(([d, tl, r]) => {
      if (t !== turn) return;
      if (d.ok) { downloads = d.downloads; spotify = d.spotify; downloadsError = null; } else downloadsError = { kind: d.kind, message: d.message };
      if (tl.ok) { const { ok: _ok, ...rest } = tl; tools = rest; toolsError = null; }
      else toolsError = { kind: tl.kind, message: tl.message };
      if (r.ok) reports = r.runs.length;
      if (!ready) { ready = true; markReady('settings'); }
    });
  }
  $effect(() => {
    void $dataVersion;
    void retry;
    untrack(load);
  });

  // a finished job (a sign-in, a check, a sign-out) bumps dataVersion, which reads everything again; changes that
  // aren't jobs (Qobuz "I don't have Qobuz") poke it the same way
  const changed = () => bumpData();
  const flows = { qobuz: new AccountFlow('qobuz', changed), youtube: new AccountFlow('youtube', changed),
    soundcloud: new AccountFlow('soundcloud', changed) };
  // the shown account's flow looks for logins and follows its sign-in; leaving the row stops following
  $effect(() => {
    const r = row;
    if (!r || !isAccountRow(r)) return;
    return untrack(() => flows[r].mount());
  });

  // the watched folders: read here, so the row's line follows the import while another row is open
  const folders = new WatchedFoldersFlow();
  $effect(() => untrack(() => folders.mount()));

  // each row's mark and line are the engine's (`setup_status`' `rows`); the Watched folders row is the exception: it says
  // a running import's live text (no mark), else the watched folders' own row
  type Line = { tone: StateTone | null; text: string };
  const sentRow = (r: SettingsRow) => $hub.setup?.rows.find((l) => l.id === r);
  const foldersLine = $derived.by((): Line => {
    const job = $hub.job;
    if (job?.kind === 'import' && job.running) return { tone: null, text: job.last?.ImportProgress?.text ?? '' };
    const sent = folders.data?.row;
    return { tone: sent?.tone ?? null, text: sent?.line_text ?? '' };
  });
  const lineOf = (r: SettingsRow): Line => {
    if (r === 'folders') return foldersLine;
    const sent = sentRow(r);
    return { tone: sent?.tone ?? null, text: sent?.line_text ?? '' };
  };
  // #/settings: the row the engine says needs the user first, once the setup status is there
  $effect(() => {
    const attention = $hub.setup?.attention;
    if (!row && attention) untrack(() => void go(`/settings/${attention}`, { replace: true }));
  });

  // the Spotify panel says Spotify's state and offers Connect itself, so the shell's banner stays off there
  $effect(() => { if (row === 'spotify') return sayInBody({ readStatus: true }); });

  // Check again and a finished change read the programs again; the Programs row is the setup status', so that is read too
  const recheck = () => { void refreshHub(); return load(); };
  const blockedAccount = $derived(accountBlocked($hub));
  const open = (r: SettingsRow) => { if (r !== row) void go(`/settings/${r}`); };
</script>

{#snippet main()}
  <PageHeader title="Settings" />
  {#if downloadsError && !downloads}
    <ProblemCard kind={downloadsError.kind} message={downloadsError.message} onretry={() => retry++} />
  {:else}
    <SourceLadder {downloads} onpick={open} test="settings-ladder" />
  {/if}
  <Surface kind="list" style="--row-cols: 20px minmax(0, 1fr) 16px" data-test="settings-list">
    {#each ROW_GROUPS as g (g.label)}
      <ListSection label={g.label} test="settings-group-{g.label}" />
      {#each g.rows as r (r)}
        {@const line = lineOf(r)}
        <ListRow height={52} selected={r === row} onclick={() => open(r)} test="settings-row-{r}">
          {#snippet lead()}{@const l = ROW_LEADS[r]}{#if 'logo' in l}<ServiceMark service={l.logo}
            label={ROW_NAMES[r]} />{:else}<span class="glyph" class:heavy={'heavy' in l && l.heavy}>{l.glyph}</span>{/if}{/snippet}
          {#snippet name()}{ROW_NAMES[r]}{/snippet}
          {#snippet sub()}{#if line.text}{line.text}{:else}<Skeleton height={10} width="140px" />{/if}{/snippet}
          {#snippet trailing()}{#if line.tone}<StatusMark tone={line.tone} />{/if}{/snippet}
        </ListRow>
      {/each}
    {/each}
  </Surface>
{/snippet}

{#snippet side()}
  {#if row && isAccountRow(row)}
    {@const flow = flows[row]}
    {#key row}
      <AccountPanel service={row} {downloads} phase={flow.phase(downloads)} actions={flow} logins={flow.logins}
        busy={flow.busy} disabledWhy={blockedAccount} test="settings-panel-{row}" />
    {/key}
  {:else if row === 'youtube_music'}
    <YouTubeMusicPanel status={$hub.setup} disabledWhy={$writeBlockedReason} onchanged={changed} />
  {:else if row === 'folders'}
    <FoldersPanel flow={folders} folder={params.folder} />
  {:else if row === 'upgrades'}
    <UpgradesPanel status={$hub.setup} disabledWhy={$writeBlockedReason} onchanged={changed} />
  {:else if row}
    <RowPanel {row} status={$hub.setup} {spotify} cardTone={sentRow(row)?.card_tone} {tools} {toolsError} {reports}
      disabledWhy={$writeBlockedReason} onchanged={changed} onrecheck={recheck} />
  {/if}
{/snippet}

<div class="page" data-test="settings-page"><ListPanelFrame {main} panel={row ? side : null}
  emptyPanel="Pick a setting to see it." /></div>

<style>
  .page { height: 100%; min-height: 0; }
  /* the sidebar's glyph box: mixed glyphs in one 14 px box line up optically, dimmed like a label */
  .glyph { display: inline-block; width: 14px; text-align: center; font-size: var(--fs-small); color: var(--text-muted); }
  /* the arrow is a thin stroke next to the boxy glyphs of its group: bolder and a size up, so it weighs the same */
  .glyph.heavy { font-size: var(--fs-body); font-weight: var(--fw-bold); line-height: 1; }
</style>
