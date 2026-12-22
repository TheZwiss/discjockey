<script lang="ts">
  // Setup, the short first-run guide (spec settings-setup §8, mockup design-system/settings.html "Setup"): built from
  // Settings' blocks in a ColumnFrame. The header (title, Finish later), the step strip (done ✓ · on screen ·
  // next · waiting), the step, and the foot: Back · why Continue is off · Continue. One filled button per screen:
  // the step's own main action until the step is done, then Continue.
  // Opens at #/setup/<next_step> (main.ts while a required step is open). A done setup has nothing to guide: arriving
  // at a step then opens its place in Settings (or Playlists) instead; finishing the guide keeps going to its end.
  import { untrack } from 'svelte';
  import { api } from '$lib/bridge/client';
  import type { ProblemKind, SetupStatus, SetupTools } from '$lib/bridge/types';
  import { Banner, Button, PageHeader, ProblemCard, Skeleton, StepStrip, WatchedFoldersFlow } from '$lib/components';
  import { ColumnFrame } from '$lib/frames';
  import { dataVersion, hub } from '$lib/stores/hub';
  import { BANNER, consoleBanner } from '$lib/copy';
  import { go } from '$lib/router';
  import { markReady } from '$lib/ready';
  import StepDownloads from './StepDownloads.svelte';
  import StepExisting from './StepExisting.svelte';
  import StepFooter from './StepFooter.svelte';
  import StepMusic from './StepMusic.svelte';
  import StepPlaylists from './StepPlaylists.svelte';
  import StepSpotify from './StepSpotify.svelte';
  import StepTools from './StepTools.svelte';
  import { doneRedirect, isStep, neighbour, setupRoute, stepRow, stripFrom, type WizardStep } from './setupModel';

  let { params }: { params: Record<string, string>; query: URLSearchParams } = $props();

  let status = $state<SetupStatus | null>(null);
  let loadError = $state<{ kind: ProblemKind; message: string } | null>(null);
  let tools = $state<SetupTools | null>(null);
  let toolsError = $state<string | null>(null);
  let checking = $state(false);
  let retry = $state(0);
  /** the step on screen waits for something it started (Spotify's browser login, a download sign-in): Back,
   *  Continue and the step strip wait too */
  let stepBusy = $state(false);
  let arrived = false;
  /** Your existing music's folders: the page owns the flow, the step shows it */
  const existing = new WatchedFoldersFlow();

  const asked = $derived<WizardStep | null>(isStep(params.step) ? params.step : null);
  // no music folder yet: the music step only, whatever the address says (the later steps read the library); a bare
  // `#/setup` opens at the engine's next step (the effect below puts the step in the address)
  const step = $derived<WizardStep | null>(status && !status.music.ready ? 'music' : asked);

  // only the newest answer counts
  let turn = 0;
  function loadStatus() {
    const t = ++turn;
    void api.setup_status().then((r) => {
      if (t !== turn) return;
      if (!r.ok) { loadError = { kind: r.kind, message: r.message }; markReady('setup'); return; }
      const { ok: _ok, ...s } = r;
      status = s;
      loadError = null;
      if (!arrived) {
        arrived = true;
        const to = doneRedirect(s, asked);
        if (to) { void go(to, { replace: true }); return; }
      }
      markReady('setup');
    });
  }
  function checkTools() {
    checking = true;
    void api.setup_check_tools().then((r) => {
      checking = false;
      if (r.ok) { const { ok: _ok, ...rest } = r; tools = rest; toolsError = null; } else toolsError = r.message;
    });
  }
  // a finished job reads the status again, and so does a job's start: an added folder counts for "Your existing
  // music" at once, not only when its import is through
  $effect(() => {
    void $dataVersion;
    void $hub.job?.id;
    void retry;
    untrack(loadStatus);
  });
  checkTools();
  $effect(() => {
    const to = status ? setupRoute(status, asked) : null;
    if (to) untrack(() => void go(to, { replace: true }));
  });

  /** the shown step's row of the status: Continue's gate and fill are the engine's */
  const row = $derived(status && step ? stepRow(status, step) : undefined);
  /** the strip: each step's sent `done` and `reachable`; the one on screen is the route's */
  const strip = $derived(stripFrom(status?.steps ?? [], step));
  const back = $derived(step ? neighbour(step, -1) : null);
  /** the step after this one; none after the last, where Continue reads Finish and opens the Sync page */
  const onward = $derived(step ? neighbour(step, 1) : null);
  function goto(s: WizardStep | null) { if (s && s !== step) void go(`/setup/${s}`); }
  /** a step in the strip: not while the step on screen waits (Back is held for the same reason) */
  function pickStep(s: WizardStep) { if (!stepBusy) goto(s); }
  const finish = () => void go('/');
  /** Continue: on Your existing music it is the skip (setup_skip_import; the engine changes nothing while a folder is
   *  watched or after an earlier skip); a refused skip (another change runs) doesn't hold the user, the step stays
   *  open in the strip */
  async function onContinue() {
    if (step === 'existing') {
      const r = await api.setup_skip_import();
      if (r.ok) loadStatus();
    }
    if (onward) goto(onward); else finish();
  }
</script>

{#snippet content()}
  <PageHeader title="Set up Discjockey">
    {#snippet actions()}
      <!-- nothing to go back to before a music folder is chosen -->
      {#if status?.music.ready}
        <Button variant="link" muted onclick={finish} data-test="finish-later">Finish later</Button>
      {/if}
    {/snippet}
  </PageHeader>
  {#if status && step}
    <StepStrip steps={strip} onpick={pickStep} label="Setup steps" test="setup-steps" />
  {/if}
  {#if $hub.console}
    <Banner tone="warn" text={consoleBanner($hub.console.text, BANNER.console_tail_setup)} />
  {/if}
  <div class="step" data-test="setup-step" data-step={step}>
    <!-- a failed read says so (Retry) beside the last good status, whose rows would otherwise go stale unnoticed -->
    {#if loadError}
      <ProblemCard kind={loadError.kind} message={loadError.message} onretry={() => retry++} />
    {/if}
    {#if !status || !step}
      {#if !loadError}<div data-test="setup-loading"><Skeleton shape="card" height={160} /></div>{/if}
    {:else if step === 'music'}
      <StepMusic {status} />
    {:else if step === 'existing'}
      <StepExisting {status} flow={existing} />
    {:else if step === 'tools'}
      <StepTools {tools} error={toolsError} {checking} onrecheck={() => { checkTools(); loadStatus(); }} />
    {:else if step === 'spotify'}
      <StepSpotify {status} {tools} onchanged={loadStatus} bind:busy={stepBusy} />
    {:else if step === 'downloads'}
      <StepDownloads {status} bind:busy={stepBusy} />
    {:else}
      <StepPlaylists onchanged={loadStatus} />
    {/if}
  </div>
{/snippet}

{#snippet foot()}
  {#if status && step && row}
    <StepFooter onback={back ? () => goto(back) : null} backOff={stepBusy} why={stepBusy ? null : row.blocked_text}
      blocked={row.blocked} waiting={stepBusy} filled={row.continue_filled} label={onward ? 'Continue' : 'Finish'}
      oncontinue={() => void onContinue()} />
  {/if}
{/snippet}

<div class="page" data-test="setup-page"><ColumnFrame {content} {foot} /></div>

<style>
  .page { height: 100vh; min-height: 0; background: var(--bg); color: var(--text); }
  .step { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; }
</style>
