<script lang="ts">
  // The selected track in the panel (design system mockup design-system/library.html), as a Panel with the same
  // cards in the same order as To-do's: the track card (cover, name, "Artist · length · place", quality and its
  // words), then the decision the track waits for (`detail.decision`, the engine's), the very panel To-do shows and
  // decided here the same way (lib/decisions, mockup todo-decisions): the rekordbox check a replace left (its steps, what was
  // replaced; Done and Undo the replace in the foot), "Which file stays?" for a duplicate group one of its files is in
  // (Keep … in the foot), or the upgrade (Now/New and the compare player stand in for the file's own spectrum and
  // player, "In rekordbox"; Replace with lossless and Discard in the foot). Without an upgrade the cutoff follows as a
  // number over the spectrum, then Current file (the player, Format, Source, Added, File) with Show in Finder as its
  // link (not for a file that isn't there: the pictures say why). The foot holds the decision's buttons (its one
  // filled button); without one, the song's `actions` in the engine's order, of which the Library draws Convert or
  // Give it its clean name and Open in To-do (outline); else nothing (an empty foot takes no room, Panel). A file that
  // has one of the two (it can run, or says why it can't) has the AIFF card after the track card, its button in the
  // foot (issue 33 stage D, plan §6.1; lib/decisions AiffCard, AiffFoot). The head's place line
  // says where the file sits, in the Folder and Subfolder columns' words ("in Hardtechno › 2019", plan library stage 5
  // D11); the playlists it is in are the Playlists row, by name ("–" for none).
  // A playlist song without a file (`pending`, the selected row: a song only just read isn't a track `track()` knows)
  // has no file to show: its head (the dashed cover, "Artist · length · not downloaded yet", the row's Waiting or NOT
  // FOUND mark, its Open in) and one NoteCard with the row's words on what happens next; a song not found also has Open
  // in to-do, where the ways to get it are.
  // A song whose file waits as missing (issue 43 §7.3): the engine's line and hint as a warn NoteCard where the file's
  // picture would say it, the facts of the file it last had (no cutoff, spectrum or player: there is nothing to measure
  // or play; an offline drive keeps its picture, which says to connect it), and Open in To-do in the foot, to its Missing
  // files item: the actions are decided there, the Library draws none of its own for it.
  import type { ComponentProps } from 'svelte';
  import {
    Badge, Button, EmptyState, ExternalLink, KeyValue, MiddleText, MiniPlayer, NoteCard, ProblemCard, QualityBadge, Skeleton,
    Spectrum, StatCard, Surface, TrackHead, envelope,
  } from '$lib/components';
  import {
    AiffCard, AiffFlow, AiffFoot, CheckCards, CheckFoot, DuplicateChoice, DuplicateFlow, DuplicateFoot, UpgradeCards, UpgradeFlow,
    UpgradeFoot, canSwap, upgradeWays,
  } from '$lib/decisions';
  import { Panel } from '$lib/frames';
  import { artistTitle, cutoffStat, dateShort } from '$lib/format';
  import type { Fail, LibraryRow, TrackDetail } from '$lib/bridge/types';
  import { buildHash } from '$lib/router';
  import { missingNote } from '$lib/decisions/missingModel';
  import { NO_FILE_PLACE } from './libraryModel';

  type Spec = ComponentProps<typeof Spectrum>['spectrum'];
  let { detail, playSource, pending = null, loading = false, gone = false, error = null, spectrum = null,
    spectrumLoading = false, spectrumError = null, upgradeSpectrum = null, onretry, onrecheck, onfinder, ontodo, onlisten,
    onacted }: {
    detail: TrackDetail | null;
    /** the foot's link back while a duplicate's file plays: this track in this view */
    playSource?: { label: string; href: string };
    /** the selected row when it is a playlist song without a file */
    pending?: LibraryRow | null;
    loading?: boolean; gone?: boolean; error?: Fail | null; spectrum?: Spec;
    spectrumLoading?: boolean; spectrumError?: string | null; upgradeSpectrum?: Spec;
    onretry: () => void; onfinder: () => void; ontodo: () => void;
    /** ask for this song's details again, with the panel as it stands */
    onrecheck: () => void;
    /** ▶ in the player: start the folder from this track (the page's queue) */
    onlisten?: () => void;
    /** a decision's job starts here: the page keeps this track on its table and selected (its Hold); `keep`: a
     *  duplicate's Keep, the paths of the files that stay */
    onacted?: (keep: string[] | null) => void;
  } = $props();

  const t = $derived(detail);
  // the file isn't there (drive away, folder or file not found): the picture says why, the player stays off, there is
  // nothing to show in Finder
  const away = $derived(t?.file_state_text ?? null);
  // a missing file: the note says it, so only a drive or folder that is away keeps its picture
  const note = $derived(t ? missingNote(t, 'library') : null);
  const noteAway = $derived(note && t?.file_state !== 'file_missing' ? away : null);
  // the AIFF card (Convert, Give it its clean name): it stands while one of the two is among the song's buttons
  const aiff = $derived.by(() => {
    if (!t) return null;
    for (const a of t.actions) if (a.id === 'convert' || a.id === 'rename') return t.aiff;
    return null;
  });
  const aiffFlow = new AiffFlow({ onact: () => onacted?.(null) });
  $effect(() => { if (t) aiffFlow.follow(t.track_id); });
  // rekordbox as it is now, asked while the card shows (for each track) and when the window gets focus back
  $effect(() => { if (!aiff || !t) return; void t.track_id; return aiffFlow.attach(); });
  // the upgrade decision's Now/New and compare player stand in for the cutoff and the file's own spectrum and player
  const cutoff = $derived(t && t.decision?.kind !== 'upgrade' && !note ? cutoffStat(t) : null);
  // the decisions' state (the "In rekordbox" pick, the file that stays, the running job), as in To-do's panel
  const upFlow = new UpgradeFlow({ onact: () => onacted?.(null) });
  const dupFlow = new DuplicateFlow({ onact: (keep) => onacted?.(keep) });
  $effect(() => { if (t) upFlow.follow(t.track_id); });
  const swap = $derived(canSwap(t?.upgrade));
  const way = $derived(upFlow.way(t?.upgrade ? upgradeWays(t.upgrade, swap) : null));
  const check = $derived(t?.decision?.kind === 'check' ? t.decision.item : null);
  const dup = $derived(t?.decision?.kind === 'duplicate' ? t.decision.item : null);
  // every playlist that holds the song, by name, whole (the head only says where the file sits), a switched-off one
  // too: "–" for a song in none, no row while the playlists weren't read yet (`playlists_text` null)
  const playlists = $derived(t ? (t.playlists_text ?? (t.in_playlists ? null : '–')) : null);
</script>

<!-- a blocked Convert or Rename is the answer of its moment (rekordbox open, closed, readable): asked again with the
     window in front -->
<svelte:window onfocus={() => { if (aiff) onrecheck(); }} />

{#snippet waiting()}<Skeleton lines={6} height={18} gap={10} />{/snippet}
{#snippet isGone()}<div data-test="track-gone"><EmptyState title="This track isn't here any more." /></div>{/snippet}
{#snippet failed()}{#if error}<ProblemCard kind={error.kind} said={error.said} compact {onretry} />{/if}{/snippet}

{#snippet head()}
  {#if t}
    <div class="details" class:fading={loading} data-test="track-details" data-track={t.track_id}>
      <Surface kind="card">
        <TrackHead track={t} place={t.place_text ?? ''} link={t.track_link} word={t.quality_text ?? undefined}>
          {#snippet badge(tipped)}<QualityBadge quality={t.quality} label={t.quality_label} upgrade={t.upgrade_ready}
            checked={t.sound_checked} titled={!tipped} />{/snippet}
        </TrackHead>
      </Surface>

      {#if note}<NoteCard tone="warn" title={note.title} data-test="missing-note">{note.text}</NoteCard>{/if}
      {#if aiff}<AiffCard {aiff} rekordbox={aiffFlow.rekordbox} problem={aiffFlow.problem} />{/if}
      {#if check}<CheckCards item={check} />{/if}
      {#if dup}<DuplicateChoice item={dup} flow={dupFlow} source={playSource} />{/if}

      {#if t.decision?.kind === 'upgrade' && t.upgrade}
        <UpgradeCards track={t} current={spectrum ?? null} upgrade={upgradeSpectrum ?? null} loading={spectrumLoading} {swap}
          {way} onway={(w) => (upFlow.picked = w)} busy={upFlow.busy !== null} />
      {:else if cutoff}
        <StatCard value={cutoff.value} unit={cutoff.value ? 'kHz' : undefined} label={cutoff.label} wrap data-test="cutoff">
          <Spectrum {spectrum} height={64} loading={spectrumLoading} error={spectrumError} {away} cutoffLabel={false} />
        </StatCard>
      {/if}

      {#if t.status !== 'missing'}
        <Surface kind="card" label={note ? 'Last known file' : 'Current file'} data-test="current-file">
          {#snippet header()}
            {#if !away}<Button variant="link" size="sm" onclick={onfinder} data-test="details-finder">Show in Finder</Button>{/if}
          {/snippet}
          {#if note}
            {#if noteAway}<div data-test="spectrum"><Spectrum spectrum={null} height={64} away={noteAway} /></div>{/if}
          {:else if !cutoff && t.decision?.kind !== 'upgrade'}
            <div data-test="spectrum"><Spectrum {spectrum} height={64} loading={spectrumLoading} error={spectrumError}
              {away} /></div>
          {/if}
          {#if t.decision?.kind !== 'upgrade' && !note}
            <MiniPlayer url={t.audio_url} title={artistTitle(t.artist, t.title)} track_id={t.track_id}
              envelope={envelope(spectrum)} length_s={t.duration_s} start={onlisten} />
          {/if}
          <div class="facts">
            {#if t.format_line}<KeyValue keyWidth={76} k="Format" v={t.format_line} />{/if}
            <!-- what the file was made from: where (its page when that isn't the song's own, the head's Open in),
                 its format, and how it was found under it (sources round problems 4, 6) -->
            <KeyValue keyWidth={76} k="Source" sub={t.source_how_text}>
              {#if t.source_url}<ExternalLink href={t.source_url} label={t.source_full ?? t.source_url_text ?? undefined} />
              {:else}{t.source_full ?? t.source_name ?? '–'}{/if}{#if t.source_format_line}{' · '}<span class="fmt">{t.source_format_line}</span>{/if}
            </KeyValue>
            {#if playlists}<KeyValue keyWidth={76} k="Playlists" v={playlists} />{/if}
            <KeyValue keyWidth={76} k="Added" v={dateShort(t.added) || '–'} />
            <KeyValue keyWidth={76} k="File">{#if t.file_name}<MiddleText text={t.file_name} />{:else}–{/if}</KeyValue>
          </div>
        </Surface>
      {/if}
    </div>
  {/if}
{/snippet}

{#snippet noFile()}
  {#if pending}
    <div class="details" data-test="track-details" data-track={pending.track_id} data-wait={pending.wait}>
      <Surface kind="card">
        <TrackHead track={pending} place={NO_FILE_PLACE} empty link={pending.track_link}>
          {#snippet badge()}{#if pending?.wait_mark}<Badge tone={pending.wait_mark.tone} text={pending.wait_mark.text} />{/if}{/snippet}
        </TrackHead>
      </Surface>
      <NoteCard data-test="no-file-note">{pending.no_file_text}</NoteCard>
    </div>
  {/if}
{/snippet}
{#snippet noFileFoot()}<Button wide onclick={ontodo} data-test="details-todo">Open in To-do</Button>{/snippet}

{#snippet foot()}
  {#if t?.decision?.kind === 'upgrade' && t.upgrade}
    <UpgradeFoot track_id={t.track_id} rev={t.rev} upgrade={t.upgrade} {way} flow={upFlow} />
  {:else if check}
    <CheckFoot item={check} flow={upFlow} />
  {:else if dup}
    <DuplicateFoot item={dup} flow={dupFlow} />
  {:else if t}
    <!-- the song's buttons in the engine's order: the ones the Library has a place for -->
    {#each t.actions as a (a.id)}
      {#if (a.id === 'convert' || a.id === 'rename') && t.aiff}
        <AiffFoot track_id={t.track_id} aiff={t.aiff} flow={aiffFlow} />
      {:else if a.id === 'todo' && t.missing?.in_missing_files}
        <!-- to the song's item in Missing files, picked: its Download again or Don't want it is decided there -->
        <Button wide href={buildHash('/todo', {}, { filter: 'missing_file', track: t.track_id })}
          data-test="missing-open-todo">{a.label}</Button>
      {:else if a.id === 'todo'}
        <Button wide onclick={ontodo} data-test="details-todo">{a.label}</Button>
      {/if}
    {/each}
  {/if}
{/snippet}

{#if pending}
  <Panel head={noFile} foot={pending.wait === 'not_found' && !pending.hidden ? noFileFoot : undefined} />
{:else if gone}
  <Panel head={isGone} />
{:else if error && !t}
  <Panel head={failed} />
{:else if !t}
  <Panel head={waiting} />
{:else}
  <Panel {head} {foot} />
{/if}

<style>
  /* the format reads as one piece ("Opus · 135 kbps"): a narrow panel wraps before it, never inside it */
  .fmt { white-space: nowrap; }
  .details { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; transition: opacity var(--t-state) var(--ease); }
  .fading { opacity: .7; }
  .facts { display: flex; flex-direction: column; }
</style>
