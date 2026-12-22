<script lang="ts">
  // The selected to-do in the panel (spec §5.3, design system mockup design-system/todo.html), as a Panel: the head
  // holds the track card (cover, name, quality, Hide at the title's end for every kind), what this to-do needs (the
  // rekordbox check's cards, the Other note, the upgrade decision, or what is still being looked for), the cutoff as
  // a number over the spectrum, the current file (player, facts, Wrong song?; not for an upgrade decision, whose Now
  // column says it) and the song's bought file (the artist's free download, buy links, the drop zone, in a card titled
  // by the engine's action). The body scrolls when it is long (Panel). The foot holds the to-do's own action as the
  // screen's one filled button: the item's rekordbox check (Done), else the missing song's buttons, else the parked
  // upgrade (Replace with lossless; the "In rekordbox" pick: Same track = swap, New track = add_new), else what the
  // song's `actions` offer as `primary` and To-do has a place for (Convert or Rename for a CDJ item, Find a version),
  // and Show in Finder whenever it is offered (the "Other" items'); a lossy file has none in the app (it is bought and
  // dropped), so its foot stays empty. The upgrade decision and the rekordbox check are the shared ones (lib/decisions:
  // UpgradeCards + UpgradeFoot, CheckCards + CheckFoot, one UpgradeFlow), as in the Library's details.
  // A file in the CDJ group (issue 33 stage D §6.3) shows the Library's AIFF card, with its warn note of what the CDJs
  // refuse, and "Convert to AIFF" as the foot's filled button (AiffCard + AiffFoot, one AiffFlow); Hide stays at the title's end.
  // A song whose file waits as missing (issue 43 §7.2): the engine's line and hint as a warn NoteCard first, then the facts of the
  // file it last had (no spectrum or player: there is nothing to play; an offline drive keeps its picture, which says to
  // connect it), the drop zone for a playlist song, and the foot's buttons from the engine's `missing`: its `action`,
  // "Download again" (filled) or "Don't want it…" (danger, it confirms first), and for a playlist song whose action is
  // Download again its `also`, "Don't want it…" under it (issue 51); each off with its own engine reason as its tip and
  // a Hint under it. After the job the song leaves the group and the page's selection moves on (MissingFlow, no hold:
  // there is nothing left to decide here); one song's words come as a toast.
  import { untrack } from 'svelte';
  import { get } from 'svelte/store';
  import { dropTarget } from '$lib/stores/drag';
  import type { Spectrum as Spec, TodoItem, TrackDetail } from '$lib/bridge/types';
  import { api, runJob } from '$lib/bridge/client';
  import { networkReadsAllowed } from '$lib/stores/hub';
  import { onEvent } from '$lib/bridge/events';
  import { toasts } from '$lib/stores/toasts';
  import { NOT_WHILE_SYNC, sourceHowWords } from '$lib/copy';
  import { artistTitle, fileAway, fileAwayWords, qualityWords } from '$lib/format';
  import {
    Badge, Button, ExternalLink, Hint, KeyValue, MiddleText, MiniPlayer, NoteCard, QualityBadge, Spectrum, StatCard, Surface,
    TrackHead, WriteButton, envelope,
  } from '$lib/components';
  import {
    AiffCard, AiffFlow, AiffFoot, CheckCards, CheckFoot, MissingFlow, UpgradeCards, UpgradeFlow, UpgradeFoot, canSwap,
  } from '$lib/decisions';
  import { missingFoot, missingNote, type MissingFootButton } from '$lib/decisions/missingModel';
  import { fileName } from '$lib/decisions/decisionModel';
  import { Panel } from '$lib/frames';
  import { cutoffStat, dropDecision, freeHint, qobuzText, upgradeWays } from './todoModel';
  import BoughtFile from './BoughtFile.svelte';

  let { track, item, onhidden, onversions, onlisten, onacted }: {
    track: TrackDetail; item: TodoItem | null;
    /** ▶ in the player: start the to-do list (its rows with a file, in the order shown) from this track */
    onlisten?: () => void;
    /** a decision's job starts here (Replace, Discard, Done, Undo): the page keeps this item in the list and selected */
    onacted?: () => void;
    /** after "Hide" finished */
    onhidden: () => void;
    /** "Wrong song?" / "Find a version" (part B opens the dialog) */
    onversions: (track: TrackDetail) => void;
  } = $props();

  const qobuz = $derived(qobuzText(track.next_qobuz_check));
  // a song whose file waits as missing: its note and foot; its parked better version is no decision here (there is no
  // file to swap: Download again puts it in), and there is no file to measure
  const note = $derived(missingNote(track));
  const gone = $derived(missingFoot(track));
  const cutoff = $derived(track.upgrade || note ? null : cutoffStat(track));
  const hasFile = $derived(track.status !== 'missing');
  // the file isn't there (drive away, folder or file not found): no spectrum to ask for, the pictures say why, the
  // player stays off
  const driveAway = $derived(fileAway(track));
  const awayWords = $derived(fileAwayWords(track));
  // the note already says the file is missing; only a drive or folder that is away has a picture of its own to add
  const goneAway = $derived(note && track.file_state !== 'file_missing' ? awayWords : null);

  // spectra: current (when there is a file) and upgrade; re-fetched when the file changes (audio_url carries ?v=)
  let current = $state<Spec | null>(null);
  let upSpec = $state<Spec | null>(null);
  let specError = $state<string | null>(null);
  let specLoading = $state(false);
  let seq = 0;
  $effect(() => {
    const key = `${track.track_id}|${track.audio_url}|${track.upgrade?.audio_url ?? ''}`;
    untrack(() => void loadSpectra(key));
  });
  let lastKey = '';
  async function loadSpectra(key: string) {
    if (key === lastKey) return;
    const sameTrack = lastKey.split('|')[0] === track.track_id;
    lastKey = key;
    const my = ++seq;
    if (!sameTrack) { current = null; upSpec = null; }
    specError = null;
    specLoading = true;
    const id = track.track_id;
    const [c, u] = await Promise.all([
      hasFile && !driveAway ? api.spectrum(id, 'current') : Promise.resolve(null),
      track.upgrade && !note ? api.spectrum(id, 'upgrade') : Promise.resolve(null),
    ]);
    if (my !== seq) return;
    specLoading = false;
    if (c && c.ok) current = c.spectrum; else { current = null; if (c) specError = c.message; }
    upSpec = u && u.ok ? u.spectrum : null;
  }

  // A file the CDJs refuse (the CDJ group's item) offers Convert to AIFF as the lib/decisions AiffCard with its own foot,
  // while Convert or Rename is among the song's buttons (the engine leaves both out beside a decision and for a file
  // that is away)
  const aiff = $derived.by(() => {
    if (!item?.cdj) return null;
    for (const a of track.actions) if (a.id === 'convert' || a.id === 'rename') return track.aiff;
    return null;
  });
  const aiffFlow = new AiffFlow({ origin: 'todo', onact: () => onacted?.() });
  $effect(() => aiffFlow.follow(track.track_id));
  // rekordbox as it is now, asked while the card shows and when the window gets focus back
  $effect(() => { if (!aiff) return; void track.track_id; return aiffFlow.attach(); });

  // the "In rekordbox" pick, the running action and an undo's refusal; a new track starts over
  const flow = new UpgradeFlow({ onact: () => onacted?.() });
  $effect(() => flow.follow(track.track_id));
  const swap = $derived(canSwap(track.upgrade));
  const way = $derived(flow.way(track.upgrade ? upgradeWays(track.upgrade, swap) : null));

  async function hide() {
    const hiding = !track.hidden;   // read before the job: the details fetched after it say the song is hidden
    flow.busy = 'hide';
    const r = await runJob(api.hide([track.track_id], hiding, track.rev));
    flow.busy = null;
    if (r.ok && hiding) onhidden();
  }
  // A track without a drop zone (e.g. lossless): BoughtFile isn't there and the shell skips To-do, so an
  // unreadable drop on it would show nothing. Toast macOS's message like the shell does on other pages.
  $effect(() => onEvent((e) => {
    if (e.type !== 'FileDropped') return;
    for (const a of track.actions) if (a.id === 'add_bought_file') return;
    const d = dropDecision(e, get(dropTarget), track.track_id);
    if (d.do === 'message') toasts.show({ tone: 'problem', title: "Can't read this file.", body: d.text });
  }));

  function finder() { void api.show_in_finder(track.track_id, 'current'); }

  // Download again / Don't want it… for this song; the pressed button spins, and only for the song it was pressed for
  const missingFlow = new MissingFlow();
  let missingFor = $state<string | null>(null);
  async function missingAct(b: MissingFootButton) {
    if (b.disabled || missingFlow.busy) return;
    const id = track.track_id;
    missingFor = id;
    await (b.action === 'dont_want' ? missingFlow.dontWant([id]) : missingFlow.downloadAgain([id]));
    if (missingFor === id) missingFor = null;
  }
  const missingBusy = $derived(missingFor === track.track_id ? missingFlow.busy : null);
  const offline = $derived($networkReadsAllowed ? undefined : NOT_WHILE_SYNC);
</script>

<!-- a song with an open check is not hidden from here (the check comes first); a hidden one can still be unhidden -->
{#snippet hideLink()}
  {#each track.actions as a (a.id)}
    {#if a.id === 'hide' && (!item?.check || track.hidden)}
      <WriteButton variant="link" muted size="sm" busy={flow.busy === 'hide'} onclick={hide} data-test="hide">
        {a.label}</WriteButton>
    {/if}
  {/each}
{/snippet}

{#snippet head()}
  <div class="details" data-test="details" data-track={track.track_id}>
    <Surface kind="card">
      <TrackHead {track} place={track.folder} action={hideLink} link={track.track_link}
        word={qualityWords(track.quality, track.quality_label)}>
        {#snippet badge(tipped)}<span data-test="details-state"><QualityBadge quality={track.quality} label={track.quality_label}
          upgrade={track.upgrade_ready} titled={!tipped} /></span>{/snippet}
      </TrackHead>
    </Surface>

    {#if note}
      <NoteCard tone="warn" title={note.title} data-test="missing-note">{note.text}</NoteCard>
    {/if}
    {#if aiff}<AiffCard {aiff} rekordbox={aiffFlow.rekordbox} problem={aiffFlow.problem} />{/if}
    {#if item?.check}<CheckCards {item} />{/if}
    {#if item?.group === 'other'}
      <NoteCard data-test="other">{item.detail}</NoteCard>
    {/if}

    {#if track.upgrade && !note}
      <UpgradeCards {track} {current} upgrade={upSpec} loading={specLoading} {swap} {way}
        onway={(w) => (flow.picked = w)} busy={flow.busy !== null} />
    {/if}

    {#if !hasFile}
      <Surface kind="card" label="Still looking" data-test="still-looking">
        <div class="facts">
          {#if qobuz}<KeyValue keyWidth={76} k="Qobuz" v={qobuz} />{/if}
          {#if item?.detail}<KeyValue keyWidth={76} k="Others" v={item.detail} />{/if}
        </div>
      </Surface>
    {/if}

    {#if cutoff}
      <StatCard value={cutoff.value} unit={cutoff.value ? 'kHz' : undefined} label={cutoff.label} wrap data-test="cutoff">
        <Spectrum spectrum={current} height={64} loading={specLoading} error={specError} cutoffLabel={false}
          away={awayWords} />
      </StatCard>
    {/if}

    {#if note}
      <!-- the file it last had: what it was and its name, to look for it; no player (nothing to play) and no Wrong song?
           (no file to be wrong) -->
      <Surface kind="card" label="Last known file" data-test="current-file">
        {#if goneAway}<Spectrum spectrum={null} height={64} away={goneAway} />{/if}
        <div class="facts">
          {#if track.format_line}<KeyValue keyWidth={76} k="Format" v={track.format_line} />{/if}
          {#if track.source_full || track.source_url}
            <KeyValue keyWidth={76} k="Source" sub={sourceHowWords(track.source_how)}>
              {#if track.source_url}<ExternalLink href={track.source_url} label={track.source_full ?? track.source_url} />
              {:else}{track.source_full}{/if}{#if track.source_format_line}{' · '}<span class="fmt">{track.source_format_line}</span>{/if}
            </KeyValue>
          {/if}
          <KeyValue keyWidth={76} k="File">{#if track.path}<MiddleText text={fileName(track.path)} />{:else}–{/if}</KeyValue>
        </div>
      </Surface>
    {:else if hasFile && !track.upgrade}
      <Surface kind="card" label="Current file" data-test="current-file">
        {#snippet header()}
          {#each track.actions as a (a.id)}
            {#if a.id === 'search_candidates'}
              <Button variant="link" size="sm" disabled={!!offline} title={offline} onclick={() => onversions(track)}
                data-test="wrong-song">{a.label}</Button>
            {/if}
          {/each}
        {/snippet}
        {#if !cutoff}
          <Spectrum spectrum={current} height={64} loading={specLoading} error={specError} away={awayWords} />
        {/if}
        {#if track.path}
          <MiniPlayer url={track.audio_url} title={artistTitle(track.artist, track.title)} track_id={track.track_id}
            envelope={envelope(current)} length_s={track.duration_s} start={onlisten} />
        {/if}
        {#if track.format_line || track.source_full || track.source_url || qobuz}
          <div class="facts">
            {#if track.format_line}<KeyValue keyWidth={76} k="Format" v={track.format_line} />{/if}
            {#if track.source_full || track.source_url}
              <!-- what the file was made from, and how it was found under it (sources round problems 4, 6), as in Library -->
              <KeyValue keyWidth={76} k="Source" sub={sourceHowWords(track.source_how)}>
                {#if track.source_url}<ExternalLink href={track.source_url} label={track.source_full ?? track.source_url} />
                {:else}{track.source_full}{/if}{#if track.source_format_line}{' · '}<span class="fmt">{track.source_format_line}</span>{/if}
              </KeyValue>
            {/if}
            {#if qobuz}<KeyValue keyWidth={76} k="Qobuz" v={qobuz} />{/if}
          </div>
        {/if}
      </Surface>
    {/if}

    <!-- where a bought file goes, when one helps; a missing song's card puts its file back, with nothing to buy -->
    {#each track.actions as a (a.id)}
      {#if a.id === 'add_bought_file'}
        <Surface kind="card" label={a.label} data-test="get-better">
          {#if !track.missing}
            {#if track.free_downloads.length}
              <div class="frees" data-test="free-downloads">
                {#each track.free_downloads as f (f.url)}
                  <div class="free">
                    <div class="fline"><Badge tone="accent" text="FREE" /><ExternalLink href={f.url}
                        label={f.direct ? 'Download on SoundCloud' : f.host} /></div>
                    <Hint text="{f.title}{f.uploader ? ` · from ${f.uploader}` : ''}" />
                    <Hint text={freeHint([f])} />
                  </div>
                {/each}
              </div>
            {/if}
            <div class="buy">
              <span class="label">{track.free_downloads.length ? 'or buy' : 'Buy'}</span>
              <ExternalLink href={track.buy_links.beatport} label="Beatport" />
              <ExternalLink href={track.buy_links.bandcamp} label="Bandcamp" />
            </div>
          {/if}
          <BoughtFile {track} />
        </Surface>
      {/if}
    {/each}
  </div>
{/snippet}

<!-- one of the missing song's buttons with its reason under it; while one runs the other waits -->
{#snippet missingButton(b: MissingFootButton, test: string, whyTest: string)}
  <WriteButton variant={b.variant} wide busy={missingBusy === b.action} disabled={b.disabled || (!!missingBusy && missingBusy !== b.action)}
    title={b.tip ?? undefined} onclick={() => missingAct(b)} data-test={test} data-action={b.action}>{b.label}</WriteButton>
  {#if b.hint}<div class="reason"><Hint text={b.hint} wrap data-test={whyTest} /></div>{/if}
{/snippet}

{#snippet foot()}
  {#if item?.check}
    <CheckFoot {item} {flow} />
  {:else if gone}
    {@render missingButton(gone, 'missing-action', 'missing-why')}
    {#if gone.also}{@render missingButton(gone.also, 'missing-also', 'missing-also-why')}{/if}
  {:else if track.upgrade}
    <UpgradeFoot track_id={track.track_id} rev={track.rev} upgrade={track.upgrade} {way} {flow} />
  {:else}
    <!-- the song's buttons in the engine's order: the ones this foot has a place for. Show in Finder is the Other
         items' own action, filled also where a Convert, which To-do offers only for a CDJ item, is the primary one -->
    {#each track.actions as a (a.id)}
      {#if (a.id === 'convert' || a.id === 'rename') && a.primary && aiff}
        <AiffFoot track_id={track.track_id} {aiff} flow={aiffFlow} />
      {:else if a.id === 'search_candidates' && a.primary}
        <Button variant="filled" wide disabled={!!offline} title={offline} onclick={() => onversions(track)}
          data-test="wrong-song">{a.label}</Button>
      {:else if a.id === 'show_in_finder'}
        <Button variant="filled" wide onclick={finder} data-test="show-in-finder">{a.label}</Button>
      {/if}
    {/each}
  {/if}
{/snippet}

<Panel {head} {foot} />

<style>
  /* the format reads as one piece ("Opus · 135 kbps"): a narrow panel wraps before it, never inside it */
  .fmt { white-space: nowrap; }
  .details { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; }
  .facts { display: flex; flex-direction: column; }
  .frees { display: flex; flex-direction: column; gap: var(--s-3); }
  .free { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .fline { display: flex; align-items: center; gap: var(--s-2); }
  .buy { display: flex; align-items: baseline; gap: var(--s-3); flex-wrap: wrap; font-size: var(--fs-small); }
  .label { color: var(--text-label); }
  .reason :global(.hint) { text-align: center; }
</style>
