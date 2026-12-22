<script lang="ts">
  // Settings' panel for the rows that aren't download accounts (spec settings-setup §3.2): Spotify (connected as,
  // Connect again, Sign out, the Client ID under Advanced), Programs (ffmpeg, ffprobe, deno; the download tools'
  // versions, their update and Go back), the music folder (Change… closes the app), About (the version, the licences) and the reports. Each card says its state first; the one filled button
  // of the panel is in the foot, and only when there is something to do.
  import { untrack } from 'svelte';
  import { get } from 'svelte/store';
  import { api, runJob } from '$lib/bridge/client';
  import type { CardTone, ProblemKind, SetupStatus, SetupTools, ToolsChange } from '$lib/bridge/types';
  import {
    Button, CopyCode, ExternalLink, FolderField, Hint, KeyValue, NoteCard, ProblemCard, SecretField, Skeleton, Spinner, StatusMark, Surface, WriteButton,
    confirm, confirmOptions,
  } from '$lib/components';
  import { Panel } from '$lib/frames';
  import { SAVED_MESSAGE, chooseFolder, useFolder } from '$lib/musicFolderFlow';
  import { go } from '$lib/router';
  import { hub } from '$lib/stores/hub';
  import { waitForJob } from '$lib/stores/jobs';
  import { takeSecret } from '../setup/setupModel';
  import { cardJob, updateOutcome, type SettingsRow } from './settingsModel';

  // `toolsError`: the last read of the programs failed (the cards give way to a retry while there are no versions to
  // show, else a note says the versions are the last ones read). Spotify's state and the Reports line come with `status`
  // (the setup status), as the Spotify panel's buttons do; `cardTone`: the colour of the row's panel card, from the
  // setup status' rows (the Music folder's); `onrecheck` answers once the programs are read again.
  let { row, status, cardTone = 'default', tools, toolsError = null, disabledWhy = null, onchanged, onrecheck }: {
    row: Exclude<SettingsRow, 'qobuz' | 'youtube' | 'soundcloud' | 'folders' | 'youtube_music' | 'upgrades'>; status: SetupStatus | null;
    cardTone?: CardTone;
    tools: SetupTools | null; toolsError?: { kind: ProblemKind; message: string } | null;
    disabledWhy?: string | null; onchanged: () => void; onrecheck: () => Promise<void>;
  } = $props();

  // ---- Spotify ----
  let connecting = $state(false);
  let spotifyError = $state<string | null>(null);
  let idEl = $state<HTMLInputElement | HTMLTextAreaElement>();
  let idFilled = $state(false);
  let idError = $state<string | null>(null);
  let savingId = $state(false);

  async function connect() {
    connecting = true;
    spotifyError = null;
    const r = await runJob(api.setup_spotify_login(), { quiet: true, success: false });
    connecting = false;
    if (!r.ok && r.kind !== 'stopped') spotifyError = r.message;
    onchanged();
  }
  async function signOut() {
    const yes = await confirm({ title: 'Sign out of Spotify?', body: 'Discjockey stops reading your playlists until you '
      + 'connect again.', confirmLabel: 'Sign out', tone: 'danger' });
    if (!yes) return;
    spotifyError = null;
    const r = await runJob(api.spotify_sign_out(), { quiet: true });
    if (!r.ok && r.kind !== 'stopped') spotifyError = r.message;
    onchanged();
  }
  async function saveId() {
    const value = takeSecret(idEl).trim();
    idFilled = false;
    idError = null;
    savingId = true;
    const r = await runJob(api.setup_save_client_id(value), { quiet: true, success: false });
    savingId = false;
    if (!r.ok) idError = r.message;
    onchanged();
  }

  // ---- Programs ----
  let updating = $state(false);
  let goingBack = $state(false);
  let lines = $state<string[] | null>(null);
  let updateError = $state<string | null>(null);
  let quitting = $state(false);
  function showUpdate(o: { lines: string[] | null; error: string | null }) {
    lines = o.lines;
    updateError = o.error;
  }
  // the busy flag stays up until the programs are read again, so the reopen step is there the moment the change is shown
  async function change(start: () => ReturnType<typeof api.update_tools>,
    busy: (on: boolean) => void) {
    busy(true);
    updateError = null;
    lines = null;
    const r = await runJob<ToolsChange>(start(), { quiet: true, success: false });
    showUpdate(updateOutcome(r.ok ? { ok: true, result: r.result } : { ok: false, problem: r.kind, message: r.message }));
    await onrecheck();  // the versions, "waiting" and Go back come from setup_check_tools
    busy(false);
  }
  const update = () => change(() => api.update_tools(), (on) => (updating = on));
  async function goBack() {
    if (!tools?.back_confirm) return;
    if (await confirm(confirmOptions(tools.back_confirm))) await change(() => api.rollback_tools(), (on) => (goingBack = on));
  }
  async function quit() {
    quitting = true;
    const r = await api.quit();
    if (!r.ok) { quitting = false; updateError = r.message; }
  }

  // ---- About ----
  let licencesError = $state<string | null>(null);
  async function openLicences() {
    licencesError = null;
    const r = await api.open_licenses();
    if (!r.ok) licencesError = r.message;
  }
  // ---- Music folder ----
  let changing = $state(false);
  let musicNote = $state<{ tone: 'info' | 'problem'; text: string } | null>(null);
  async function changeMusic() {
    musicNote = null;
    changing = true;
    const picked = await chooseFolder(status?.music.path ?? null);
    const r = !picked.ok ? picked : picked.path ? await useFolder(picked.path) : null;
    changing = false;
    if (!r) return;  // the dialog was cancelled
    if (!r.ok) musicNote = { tone: 'problem', text: r.message };
    else if (r.result === 'saved') musicNote = { tone: 'info', text: SAVED_MESSAGE };
  }
  async function showMusic() {
    const r = await api.reveal('.');
    musicNote = r.ok ? null : { tone: 'problem', text: r.message };
  }

  let revealError = $state<string | null>(null);
  async function openReports() {
    const r = await api.reveal('.discjockey/reports');
    revealError = r.ok ? null : r.message;
  }

  const off = $derived(!!disabledWhy);
  // Spotify's state, its words and the facts behind its buttons: one part of the setup status
  const spotify = $derived(status?.spotify ?? null);

  // A panel opened while its job runs, or after it ended elsewhere, picks it up (the job lives in the hub, the
  // panel only while its row is open): Spotify's browser login with its Cancel, the update or Go back with its
  // before → after lines and the Quit step.
  $effect(() => untrack(() => {
    let gone = false;
    const job = get(hub).job;
    const login = cardJob(job, 'setup_spotify_login');
    if (login?.running) {
      connecting = true;
      void waitForJob(login.id).then((fin) => {
        if (gone) return;
        connecting = false;
        if (!fin.ok && fin.problem !== 'stopped') spotifyError = fin.message;
        onchanged();
      });
    }
    for (const kind of ['update_tools', 'rollback_tools'] as const) {
      const own = cardJob(job, kind);
      const setBusy = (on: boolean) => { if (kind === 'update_tools') updating = on; else goingBack = on; };
      if (own?.running) {
        setBusy(true);
        void waitForJob(own.id).then((fin) => {
          if (gone) return;
          showUpdate(updateOutcome(fin));
          void onrecheck().then(() => { if (!gone) setBusy(false); });
        });
      } else if (own) showUpdate(updateOutcome(own.finished));
    }
    return () => { gone = true; };
  }));
</script>

{#snippet spotifyHead()}
  <div class="col" data-test="settings-spotify">
    {#if !spotify}
      <Skeleton lines={3} />
    {:else}
      <Surface kind="card" label="Spotify" tone={spotify.card_tone}>
        <div class="state">
          <StatusMark tone={spotify.tone} />
          <span class="strong" data-test="spotify-state">{spotify.title_text}</span>
        </div>
        <p class="note">{spotify.note_text}</p>
        {#if connecting}
          <div class="state"><Spinner size={12} label="Waiting" /><span class="muted">Waiting for the Spotify login in
            your browser…</span></div>
          <div><Button size="sm" onclick={() => void api.stop()} data-test="spotify-cancel">Cancel</Button></div>
        {:else if spotify.state === 'connected'}
          <div class="row">
            <WriteButton size="sm" disabled={off} title={disabledWhy ?? undefined} onclick={connect}
              data-test="spotify-connect-again">Connect again</WriteButton>
            <span class="grow"></span>
            <Button variant="link" size="sm" disabled={off} onclick={signOut} data-test="spotify-sign-out">Sign out</Button>
          </div>
        {/if}
        {#if spotifyError}<NoteCard tone="problem">{spotifyError}</NoteCard>{/if}
      </Surface>
      {#if !spotify.app}
        <NoteCard title="The Spotify app comes first">Setup walks you through making it (a few minutes, once).
          <div class="row top"><Button variant="primary" size="sm" onclick={() => void go('/setup/spotify')}
            data-test="spotify-open-setup">Open setup</Button></div></NoteCard>
      {:else}
        <Surface kind="card" label="Spotify app (Client ID)" foldable open={false} data-test="spotify-advanced">
          <p class="note">Only when you made a new app in Spotify's developer dashboard.</p>
          <SecretField bind:el={idEl} type="text" mono placeholder="Client ID" label="Spotify Client ID"
            test="settings-client-id" oninput={(v) => { idFilled = v.trim() !== ''; idError = null; }}
            onenter={saveId} />
          {#if idError}<NoteCard tone="problem">{idError}</NoteCard>{/if}
          <div><WriteButton size="sm" busy={savingId} disabled={!idFilled || off} onclick={saveId}
            data-test="settings-save-client-id">Save the Client ID</WriteButton></div>
        </Surface>
      {/if}
    {/if}
  </div>
{/snippet}

{#snippet programsHead()}
  <div class="col" data-test="settings-programs">
    {#if !tools && toolsError}
      <ProblemCard kind={toolsError.kind} message={toolsError.message} onretry={onrecheck} />
    {:else}
    <!-- the versions below are the last ones read: the engine's words for why the new read failed, until Check again answers -->
    {#if toolsError}<NoteCard tone="warn" data-test="tools-stale">{toolsError.message}</NoteCard>{/if}
    <Surface kind="card" label="On this Mac">
      {#snippet header()}<Button variant="link" size="sm" onclick={onrecheck} data-test="programs-check">Check
        again</Button>{/snippet}
      {#if !tools}
        <Skeleton lines={3} />
      {:else}
        <div class="tools">
          {#each tools.programs as p (p.name)}
            <div class="tool" data-test="tool-{p.name}">
              <StatusMark tone={p.tone} />
              <span class="two"><span class="strong">{p.name}</span><span class="note">{p.purpose_text}</span></span>
            </div>
            <!-- one line per command, as Setup shows it: ffprobe comes with ffmpeg -->
            {#if p.fix}
              <div class="fix"><CopyCode text={p.fix} test="tool-fix-{p.name}" /></div>
            {/if}
          {/each}
        </div>
        {#if tools.fix_text}<p class="note">{tools.fix_text}</p>{/if}
      {/if}
    </Surface>
    <Surface kind="card" label="Download tools">
      {#if !tools}
        <Skeleton lines={2} />
      {:else}
        {#if tools.download_tools}
          <div class="facts" data-test="tool-versions">
            {#each tools.download_tools as t (t.name)}<KeyValue plain keyWidth={80} k={t.name} v={t.value_text} />{/each}
          </div>
        {:else}
          <NoteCard tone="warn" data-test="tools-unread">{tools.download_tools_problem}</NoteCard>
        {/if}
        <p class="note">yt-dlp downloads from YouTube and SoundCloud: update it when those stop working. streamrip
          downloads from Qobuz and comes with Discjockey.</p>
        <!-- while a version waits for a reopen, Go back would only cancel it: reopen first -->
        {#if tools.back_text && !updating && !goingBack}
          <div><Button variant="link" size="sm" disabled={off} title={disabledWhy ?? undefined} onclick={goBack}
            data-test="tools-back">{tools.back_text}</Button></div>
        {/if}
        {#if updating || goingBack}<div class="state"><Spinner size={12} label="Working" /><span class="muted"
          data-test="updating">{updating ? 'Updating… this can take a minute' : 'Going back…'}</span></div>{/if}
        {#if lines}
          <ul class="lines" data-test="update-lines">{#each lines as l (l)}<li>{l}</li>{/each}</ul>
        {/if}
        {#if tools.needs_reopen}
          <NoteCard title={tools.reopen_title ?? undefined} data-test="tools-waiting">{quitting ? tools.reopen_quit_text
            : tools.reopen_text}</NoteCard>
        {/if}
        {#if updateError}<NoteCard tone="problem" data-test="update-error">{updateError}</NoteCard>{/if}
      {/if}
    </Surface>
    {/if}
  </div>
{/snippet}

{#snippet aboutHead()}
  <div class="col" data-test="settings-about">
    <Surface kind="card" label="About Discjockey">
      {#if status}
        <div class="state"><span class="strong" data-test="about-version">Version {status.version}</span></div>
        {#if $hub.app_update?.link_text && $hub.app_update.url}
          <div class="state" data-test="about-update-link"><ExternalLink href={$hub.app_update.url}>{$hub.app_update.link_text}</ExternalLink></div>
          <p class="note">Drag the new Discjockey onto Applications: your music, logins and settings stay.</p>
        {:else if $hub.app_update?.panel_text}
          <div class="state"><span class="muted" data-test="about-update">{$hub.app_update.panel_text}</span></div>
        {/if}
      {:else}
        <div class="state wait"><Skeleton lines={1} width="40%" /></div>
      {/if}
      <p class="note">Free software under the GPL-3.0. It includes ffmpeg, deno, yt-dlp, streamrip and other parts,
        each under its own licence.</p>
      {#if licencesError}<NoteCard tone="problem">{licencesError}</NoteCard>{/if}
    </Surface>
  </div>
{/snippet}

{#snippet musicHead()}
  <div class="col" data-test="settings-music">
    <Surface kind="card" label="Music folder" tone={cardTone}>
      {#if !status}<Skeleton lines={2} />{:else}
        <FolderField path={status.music.path} pathText={status.music.path_text} onchoose={changeMusic} label="Change…" busy={changing}
          disabledWhy={changing ? null : disabledWhy} test="music-folder" />
        <p class="note">Your music, its playlist folders and the sync reports. Change… closes Discjockey to use the new
          folder; your music stays where it is.</p>
        <div><Button variant="link" size="sm" onclick={showMusic} data-test="music-reveal">Show in Finder</Button></div>
        {#if musicNote}<NoteCard tone={musicNote.tone} data-test="music-note">{musicNote.text}</NoteCard>{/if}
      {/if}
    </Surface>
  </div>
{/snippet}

{#snippet reportsHead()}
  <div class="col" data-test="settings-reports">
    <Surface kind="card" label="Reports">
      <div class="state wait">{#if status}<span class="strong" data-test="reports-count">{status.reports_text}</span>
        {:else}<Skeleton lines={1} width="40%" />{/if}</div>
      <p class="note">Every sync writes a report: what came in, from where, and what's still missing.</p>
      <div><Button variant="link" size="sm" onclick={() => void go('/runs')} data-test="settings-all-runs">See all runs
        →</Button></div>
      {#if revealError}<NoteCard tone="problem">{revealError}</NoteCard>{/if}
    </Surface>
  </div>
{/snippet}

{#snippet spotifyFoot()}
  <WriteButton variant="filled" wide busy={connecting} disabled={off} title={disabledWhy ?? undefined} onclick={connect}
    data-test="spotify-connect">Connect Spotify</WriteButton>
{/snippet}
{#snippet programsFoot()}
  <!-- a version waiting for the next start makes Quit the panel's one filled button -->
  {#if tools?.needs_reopen}
    <Button variant="filled" wide busy={quitting} onclick={quit} data-test="quit">Quit Discjockey</Button>
  {:else}
    <WriteButton variant="filled" wide busy={updating} disabled={off || goingBack} title={disabledWhy ?? undefined}
      onclick={update} data-test="update-tools">Update download tools</WriteButton>
  {/if}
{/snippet}
{#snippet aboutFoot()}
  <Button wide onclick={openLicences} data-test="open-licenses">Show licences</Button>
{/snippet}
{#snippet reportsFoot()}
  <Button wide onclick={openReports} data-test="open-reports">Open the reports folder</Button>
{/snippet}
{#snippet why()}{#if disabledWhy}<Hint text={disabledWhy} />{/if}{/snippet}

{#if row === 'spotify'}
  <Panel head={spotifyHead} after={why}
    foot={spotify && spotify.app && spotify.state !== 'connected' && !connecting ? spotifyFoot : undefined} />
{:else if row === 'music'}
  <!-- no foot: a bound folder is nothing to do, and Change… sits on the folder it changes -->
  <Panel head={musicHead} />
{:else if row === 'programs'}
  <Panel head={programsHead} after={why} foot={programsFoot} />
{:else if row === 'about'}
  <Panel head={aboutHead} foot={aboutFoot} />
{:else}
  <Panel head={reportsHead} foot={reportsFoot} />
{/if}

<style>
  .col { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; }
  .state { display: flex; align-items: center; gap: var(--s-2); min-width: 0; }
  /* the version line's height, so the card does not change height when the status arrives */
  .wait { min-height: 19px; }
  .strong { color: var(--text-strong); }
  .muted { color: var(--text-muted); }
  .row { display: flex; align-items: center; gap: var(--s-2); }
  .row.top { margin-top: var(--s-2); }
  .grow { flex: 1; }
  .tools { display: flex; flex-direction: column; }
  .tool { display: grid; grid-template-columns: 16px minmax(0, 1fr); align-items: center; gap: var(--s-2);
    min-height: var(--h-row); padding: var(--s-1) 0; }
  .two { display: flex; flex-direction: column; min-width: 0; }
  /* a card's explanation: muted, wrapping (AccountPanel's sub line); a one-line Hint would cut it in the panel */
  .note { margin: 0; color: var(--text-muted); font-size: var(--fs-small); line-height: 1.45; overflow-wrap: anywhere; }
  .fix { padding-left: calc(16px + var(--s-2)); padding-bottom: var(--s-2); }
  .facts { display: flex; flex-direction: column; }
  .lines { margin: 0; padding-left: 18px; color: var(--text-strong); font-variant-numeric: tabular-nums;
    font-size: var(--fs-small); display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
</style>
