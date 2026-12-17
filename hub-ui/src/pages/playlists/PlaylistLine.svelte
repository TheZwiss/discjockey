<script lang="ts">
  // The line under a playlist's folder name (sources round problem 7), on Playlists' rows and Setup's: the service's
  // own logo, its Tip the service's name (the name in words left the line: at 1100 it cut the owner, and the logo is
  // quicker to read, as in the Library sidebar), then the line's words (the engine's `info_text` / `setup_text`, with its
  // `service_name` and tone). A problem keeps its logo and its red words. `before`: words that lead the line after the logo (the unsaved change's
  // "gets 27 more ·").
  import type { Snippet } from 'svelte';
  import { ServiceMark, logoOf, tip } from '$lib/components';
  import type { PlaylistService, Tone } from '$lib/bridge/types';

  let { service, service_name, text, tone = 'muted', before, test }: {
    service: PlaylistService; service_name: string; text: string; tone?: Tone; before?: Snippet; test?: string;
  } = $props();
</script>

<span class="mark" use:tip={service_name} data-test={test}><ServiceMark service={logoOf(service)}
  label={service_name} /></span>{@render before?.()}<span class={tone === 'problem' ? 'bad' : ''}>{text}</span>

<style>
  /* in the row's one cut line: the 14 px logo sits on the text's middle, 6 px before the words (AddRow's found line) */
  .mark { display: inline-flex; vertical-align: -2px; margin-right: 6px; }
  .bad { color: var(--q-weak); }
</style>
