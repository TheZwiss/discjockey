<script lang="ts">
  // "Playlists read 2 min ago  [↻ Read playlists]" (reads hub.read_status, the read status of every playlist service;
  // named for what it shows, not for one service, plan stage 5 D13). While reading: a
  // spinner, "Reading · 3 of 7" and Stop. Stop ends the read at once (the backend's JobFinished comes right away);
  // then "Stopped reading." until the next read. The button is disabled during the hub's own sync.
  // Placed only by PageHeader's `readStatus` slot (design system §5a; the rules checker fails it anywhere else).
  // `inBody`: the page shows the read in progress and the read's problems as cards in its body (Sync before the
  // start), so the slot says neither again: while reading it holds only "Stop reading", otherwise the last read and
  // Read playlists without the OFFLINE badge or the compact problem line. The control always stays in the slot.
  // A stored problem the slot says itself takes the place of the last read; Read playlists stays beside it.
  // While a read can't run, the engine says why (`blocked_text`: a service to connect first, else setup to finish) and
  // the shell's banner or the first-run page says the rest, so the slot doesn't repeat it (§5a: a state said once):
  // only the last read, if any (a never-read slot holds only the disabled button), and Read playlists disabled with
  // that reason.
  import { api } from '../bridge/client';
  import { readPlaylists } from '../readPlaylists';
  import { hub, hubSyncRunning, bumpData } from '../stores/hub';
  import { ago } from '../format';
  import Badge from './Badge.svelte';
  import Button from './Button.svelte';
  import ProblemCard from './ProblemCard.svelte';
  import Skeleton from './Skeleton.svelte';
  import Spinner from './Spinner.svelte';
  import type { ReadStatus } from '../bridge/types';

  // `status` only for the gallery: shows a given state instead of the live one
  let { status, inBody = false }: { status?: ReadStatus | null; inBody?: boolean } = $props();

  let now = $state(Date.now());
  $effect(() => { const t = setInterval(() => (now = Date.now()), 30_000); return () => clearInterval(t); });
  const sp = $derived(status !== undefined ? status : $hub.read_status);
  const progress = $derived(status === undefined ? $hub.read_progress : null);
  // the read's age on this window's own 30 s clock, between two answers
  const minutes = $derived(sp?.read_at ? (now - Date.parse(sp.read_at)) / 60000 : null);
  // a problem the slot says itself: not offline (a badge) and not what Read playlists gives as its reason
  const problem = $derived(sp?.problem && !sp.offline && !sp.blocked_text ? sp.problem : null);

  async function stop() { const r = await api.stop_refresh(); if (r.ok) bumpData(); }
</script>

{#snippet readButton(reason?: string)}
  <Button size="sm" disabled={reason !== undefined} title={reason} onclick={() => void readPlaylists()}
    data-test="read-read">↻ Read playlists</Button>
{/snippet}

<!-- Read playlists as it can be used now: off with the engine's reason, or while a sync of this window runs -->
{#snippet readControl()}
  {#if sp?.blocked_text}{@render readButton(sp.blocked_text)}
  {:else if $hubSyncRunning}{@render readButton('Not while a sync runs.')}
  {:else}{@render readButton()}{/if}
{/snippet}

<span class="sp" data-test="read-status" data-read-status>
  {#if !sp}
    <span class="sk"><Skeleton height={10} width="140px" /></span>
  {:else if sp.reading && inBody}
    <Button size="sm" variant="secondary" onclick={stop} data-test="read-stop">Stop reading</Button>
  {:else if sp.reading}
    <span class="txt reading" data-test="read-reading"><Spinner size={10} label="Reading playlists" />
      {#if progress}Reading · {progress.index} of {progress.total}{:else}Reading playlists…{/if}</span>
    <Button size="sm" variant="secondary" onclick={stop} data-test="read-stop">Stop reading</Button>
  {:else if problem && sp.said && !inBody}
    <ProblemCard kind={problem} said={sp.said} compact />
    {@render readControl()}
  {:else}
    {#if sp.offline && !inBody}<Badge tone="muted" text="OFFLINE" />{/if}
    {#if $hub.read_stopped}<span class="txt" data-test="read-stopped">Stopped reading.</span>{/if}
    {#if !sp.blocked_text || sp.read_at}
      <span class="txt" data-test="read-when">{#if sp.lines_changed && !sp.offline}Your playlists changed since.{:else if sp.read_at}Playlists read {ago(minutes)}{:else}Playlists haven't been read yet{/if}</span>
    {/if}
    {@render readControl()}
  {/if}
</span>

<style>
  .sp { display: inline-flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: var(--s-2);
    color: var(--text-label); font-size: var(--fs-small); font-weight: 400; white-space: nowrap; }
  .sk { width: 140px; display: inline-block; }
  .reading { display: inline-flex; align-items: center; gap: 6px; color: var(--accent-text); font-weight: var(--fw-semi); }
</style>
