<script lang="ts">
  // Why a track's file isn't there to play, said in a list row (Library's table, library stage 4 fix K): the warn mark
  // (the `!` a watched folder's row shows for the same state) and the engine's short words, "Offline", "Folder not
  // found" or "Missing"; the panel's whole line is the tooltip ("Offline: connect the drive"). Both are drawn as sent
  // (`AwayMark`). Whole, never cut: the row's title gives way first. A dim alone already means something else (a
  // downloaded song that left every playlist), so an away row always carries this tag.
  import type { AwayMark } from '../bridge/types';
  import StatusMark from './StatusMark.svelte';

  let { away, test }: { away: AwayMark; test?: string } = $props();
</script>

<span class="away" title={away.tip_text} data-test={test}>
  <StatusMark tone="warn" /><span class="word">{away.text}</span>
</span>

<style>
  .away { display: inline-flex; flex: none; align-items: center; gap: var(--s-1); color: var(--text-muted);
    font-size: var(--fs-small); white-space: nowrap; }
</style>
