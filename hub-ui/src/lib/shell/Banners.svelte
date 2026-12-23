<script lang="ts">
  // Banners push the page down; they never cover it. A view whose body says the same state where it bites takes the
  // banner over through `bannersSaidInBody` (lib/stores/shell.ts), the one way a page does it: Sync's before-start
  // view says the console only while it shows Start with its Hint (the engine's words for the holder), and the
  // playlists read state with its card above the plan (spec §11, Task 10A). Every other view, Sync's up-to-date and empty
  // ones too, keeps the banner, so a view never loses the warning (final review I1).
  import { hub } from '../stores/hub';
  import { bannersSaidInBody } from '../stores/shell';
  import { BANNER } from '../copy';
  import Banner from '../components/Banner.svelte';
  import { gotoLink } from '../components/problemGoto';
  // one wording and one link per state on every page: the engine's words for the login a read needs first
  const block = $derived($hub.read_status?.login_block ?? null);
</script>

{#if $hub.console && !$bannersSaidInBody.console}
  <div data-test="banner-console"><Banner tone="warn" text="{$hub.console.sentence_text} {BANNER.console_tail}" /></div>
{/if}
{#if block && !$bannersSaidInBody.readStatus}
  <div data-test="banner-read-status"><Banner tone="info" text={block.title_text}
    action={gotoLink(block.action)} /></div>
{/if}
