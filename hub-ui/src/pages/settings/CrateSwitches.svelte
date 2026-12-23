<script lang="ts">
  // The picked import folder's crates as switches (plan library stage 5, B7; mockup library-browser `#settings`,
  // `#settings-many`): on = a row in the sidebar's Folders. A folder with more crates than the sidebar holds (D8: more
  // than 25, all hidden until switched on) says so in Hints under the group (the mockup's note card above it pushed the
  // group below its minimum at 1100 × 700, and the panel scrolled around a list that scrolls itself); its group
  // searches by name and by the folders a crate sits in, and All waits for a search that narrows it (312 at once would
  // bring the flood back), None stays.
  // A switch saves at once (a brief save, D15, also while a sync runs): the rows show the new state straight away, and
  // a refused save puts them back with a toast that says why. The saves go one after the other, and a refused one is
  // put back, by `crateSaves` (cratesModel). `reload` reads the folders again after a stored save, so the rows then
  // show what is stored.
  import type { WatchedFolderRow } from '$lib/bridge/types';
  import { Hint, ToggleGroup } from '$lib/components';
  import { COULDNT_SAVE } from '$lib/copy';
  import { saveCratesShown } from '$lib/stores/hub';
  import { toasts } from '$lib/stores/toasts';
  import { ALL_MAX, crateItems, crateSaves } from './cratesModel';

  let { folder, reload, test = 'folders-crates' }:
    { folder: WatchedFolderRow; reload: () => Promise<void>; test?: string } = $props();

  let pending = $state<Record<string, boolean>>({});
  const items = $derived(crateItems(folder, pending));
  const save = crateSaves({
    folder: () => folder, send: saveCratesShown, reload: () => reload(), pending: (p) => { pending = p; },
    failed: (r) => toasts.show({ tone: 'problem', title: COULDNT_SAVE, body: r.message }),
  });
</script>

<ToggleGroup label="In the sidebar" {items} grow placeholder="Search folders in {folder.name}…"
  allMax={folder.too_many ? ALL_MAX : undefined} onchange={(key, on) => void save([key], on)}
  onall={(on, keys) => void save(keys, on)} {test} rowTest="{test}-row" />
{#if folder.too_many_text}
  <!-- two lines, each one thing: the engine's why and what to do, then this page's word about its own All -->
  <div class="many">
    <Hint text={folder.too_many_text} wrap data-test="{test}-too-many" />
    <Hint text="All works after a search." wrap />
  </div>
{/if}

<style>
  /* the panel body's flex item: keeps its lines (the group above gives way, never the words) */
  .many { flex: none; min-width: 0; }
</style>
