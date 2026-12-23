<script lang="ts">
  // The "Source" fact of a song's file, one in the Library's details and To-do's: where the file was made from (its page
  // when that isn't the song's own, the head's Open in), its format, and how it was found under it (sources round
  // problems 4, 6). Every word is the engine's.
  import type { TrackDetail } from '$lib/bridge/types';
  import { ExternalLink, KeyValue } from '$lib/components';

  let { track }: { track: Pick<TrackDetail, 'source_full' | 'source_name' | 'source_url' | 'source_url_text'
    | 'source_format_line' | 'source_how_text'> } = $props();
</script>

<KeyValue keyWidth={76} k="Source" sub={track.source_how_text}>
  {#if track.source_url}<ExternalLink href={track.source_url} label={track.source_full ?? track.source_url_text ?? undefined} />
  {:else}{track.source_full ?? track.source_name ?? '–'}{/if}{#if track.source_format_line}{' · '}<span class="fmt">{track.source_format_line}</span>{/if}
</KeyValue>

<style>
  /* the format reads as one piece ("Opus · 135 kbps"): a narrow panel wraps before it, never inside it */
  .fmt { white-space: nowrap; }
</style>
