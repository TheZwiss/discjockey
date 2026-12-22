<script lang="ts">
  // Step 1, Music folder (spec public-release §4): where Discjockey keeps the music, the playlists' folders and the
  // reports. Until it is bound this is the only step Setup shows (every later one may read the library). One of two:
  // a new folder (the suggested ~/Music/Discjockey, or Discjockey inside a folder you pick) or a folder you already
  // have; a `Segmented`, as every one-of choice (design language §2). The FolderField says what is there; the one
  // filled button is the next thing to do: Choose… while an existing folder isn't picked yet, else Use this folder.
  // Once bound, the folder with a ✓ and where to change it; Continue (the foot) is the filled one then.
  import { untrack } from 'svelte';
  import type { FolderCheck, SetupStatus } from '$lib/bridge/types';
  import { Button, FolderField, Hint, Segmented, StatusMark, Surface } from '$lib/components';
  import { newFolderPath, parentOf } from '$lib/musicFolder';
  import { checkFolder, chooseFolder, useFolder } from '$lib/musicFolderFlow';
  import { writeBlockedReason } from '$lib/stores/hub';
  import { stepRow } from './setupModel';

  let { status }: { status: SetupStatus } = $props();

  type Mode = 'new' | 'existing';
  let mode = $state<Mode>('new');
  let parent = $state<string | null>(null);   // new: the folder Discjockey goes into (null: the suggested one)
  let picked = $state<string | null>(null);   // existing: the folder chosen
  let check = $state<FolderCheck | null>(null);
  /** how the engine says the folder on screen until its check answers: the suggested one at first, then a dialog's pick
   *  (existing folder) or the last check's own text (a new folder's parent changes the folder, so the text of the
   *  last answer stays until the next one arrives) */
  let pathText = $state<string | null>(untrack(() => status.music.suggested_text));
  /** the folder's check could not be asked: its message is shown and Choose is the filled button (nothing to use) */
  let checkFailed = $state(false);
  let error = $state<string | null>(null);
  let choosing = $state(false);
  let setting = $state(false);

  const bound = $derived(status.music.ready);
  const path = $derived(mode === 'new' ? (parent ? newFolderPath(parent) : status.music.suggested) : picked);
  const blocked = $derived($writeBlockedReason);
  const pickFirst = $derived(mode === 'existing' && !picked);
  const card = $derived(stepRow(status, 'music'));

  // what is in the folder on screen; only the newest answer counts
  let turn = 0;
  $effect(() => {
    const p = path;
    untrack(() => {
      const t = ++turn;
      check = null;
      error = null;
      checkFailed = false;
      if (!p || bound) return;
      void checkFolder(p).then((r) => {
        if (t !== turn) return;
        if (!r.ok) { error = r.message; checkFailed = true; return; }
        const { ok: _ok, ...answer } = r;
        pathText = answer.path_text;
        check = answer;
      });
    });
  });

  function setMode(m: Mode) {
    mode = m;
    error = null;
    if (m === 'new' && !parent) pathText = status.music.suggested_text;
  }
  async function choose() {
    error = null;
    choosing = true;
    const start = mode === 'new' ? (parent ?? parentOf(status.music.suggested)) : picked;
    const r = await chooseFolder(start);
    choosing = false;
    if (!r.ok) { error = r.message; return; }
    if (r.path === null) return;
    if (mode === 'new') parent = r.path;
    else { picked = r.path; pathText = r.path_text; }
  }
  async function use() {
    if (!path) return;
    error = null;
    setting = true;
    const r = await useFolder(path);
    setting = false;
    if (!r.ok) error = r.message;
    // 'bound': the hub reads everything again and the page shows this step done
  }
</script>

<Surface kind="card" label="Music folder" summary="Your music, its playlist folders and the sync reports live here."
  tone={card?.card_tone} data-test="music-card">
  {#if bound}
    <div class="col" data-test="music-done">
      <FolderField path={status.music.path} pathText={status.music.path_text} test="music-folder" />
      <div class="line"><StatusMark tone="good" /><Hint text="Change it later in Settings → Music folder." wrap /></div>
    </div>
  {:else}
    <div class="col" data-test="music-choose" data-mode={mode}>
      <Segmented label="Music folder" value={mode} onchange={setMode} test="music-mode"
        options={[{ key: 'new', label: 'A new folder' }, { key: 'existing', label: 'A folder I already have' }]} />
      <FolderField {path} {pathText} {check} onchoose={choose} busy={choosing} disabled={!!blocked && !setting}
        label={mode === 'new' ? 'Choose where…' : 'Choose…'} filled={pickFirst || checkFailed} test="music-folder" />
      {#if error}<Hint tone="problem" text={error} wrap data-test="music-error" />{/if}
      <div class="actions">
        {#if check?.usable}
          <Button variant="filled" busy={setting} disabled={!!blocked || choosing} title={blocked ?? undefined} onclick={use}
            data-test="music-use">Use this folder</Button>
        {:else}
          <Button variant="secondary" disabled data-test="music-use">Use this folder</Button>
        {/if}
      </div>
    </div>
  {/if}
</Surface>

<style>
  .col { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; }
  .line { display: flex; align-items: flex-start; gap: var(--s-2); min-width: 0; }
  .actions { display: flex; align-items: center; gap: var(--s-3); min-width: 0; }
</style>
