<script lang="ts">
  // Head of a track's details panel (To-do, Library; design system §7): a 64 px cover with the lines next to it: the
  // title, "Artist · 3:12 · place", the state line (`badge` and its `word`), then `children`. `action` sits at the
  // title's right end, on its first line (To-do's Hide), beside the title only: the lines under it keep the full width.
  // What gives way in a narrow panel (320 px, sources round I4, notes problem 5):
  // - the title never: it wraps whole (the title is what the user came to read);
  // - the meta line stays on one line and ends in "…"; the whole line is then its Tip;
  // - the badge's word shows whole or not at all: it wraps onto a second line the head hides, and the badge's Tip
  //   says it then (a cut word read as a different word: "lossy, aud…"). VoiceOver still reads the hidden word.
  // `link` (the song's page on its service, `track_link`) adds a row at the foot of the card: the service's logo and
  // "Open in {Service} ↗". It belongs to the song, file or no file, so a waiting song (`empty`) shows it too. The row
  // reaches the card's edges, so TrackHead is the one content of a padded `Surface kind="card"` (as every page has it).
  import type { Snippet } from 'svelte';
  import type { TrackDetail, TrackLink, WaitMark } from '../bridge/types';
  import { headLine } from '../format';
  import Badge from './Badge.svelte';
  import Cover from './Cover.svelte';
  import ExternalLink from './ExternalLink.svelte';
  import ServiceMark from './ServiceMark.svelte';
  import { logoOf } from './serviceLogos';
  import { tip } from './tip';
  import { wordHidden } from './trackHeadModel';

  let { track, place, empty = false, link = null, wait = null, badge, word, action, children }: {
    track: Pick<TrackDetail, 'cover_url' | 'track_id' | 'title' | 'artist' | 'duration_s'>; place: string;
    /** no file yet: the cover's place is an empty dashed outline (Cover `empty`), as in the table's row */
    empty?: boolean;
    /** the song's page on its service: the "Open in {Service} ↗" row at the card's foot */
    link?: TrackLink | null;
    /** what a song without a file waits for (the engine's `wait_mark`, as in the table's Quality column): when set it
     *  is the state line's badge, in place of `badge` */
    wait?: WaitMark | null;
    /** the state line's badge (QualityBadge, Badge). Its argument says whether the line's Tip (the hidden word) covers
     *  it, so the badge drops its own hover words there (one hover, one tooltip) and keeps them while the word shows
     *  (the ↑ badge's "Upgrade ready") */
    badge?: Snippet<[boolean]>;
    /** the badge in words, beside it, whole or not at all */
    word?: string;
    /** at the title's right end, e.g. Hide */
    action?: Snippet;
    /** under the lines, e.g. a duplicate's reason */
    children?: Snippet;
  } = $props();
  const line = $derived(headLine(track.artist, track.duration_s, place));

  let badgeEl: HTMLElement | undefined = $state();
  let wordEl: HTMLElement | undefined = $state();
  let hidden = $state(false);
  // the word's place is known only once laid out: measure on every size change of the line (the panel's width)
  $effect(() => {
    const b = badgeEl, w = wordEl;
    void word;   // a new word measures again
    if (!b || !w) { hidden = false; return; }
    const measure = () => { hidden = wordHidden(b.offsetTop, w.offsetTop); };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(b.parentElement ?? b);
    return () => ro.disconnect();
  });
</script>

<div class="th">
  <div class="head">
    <Cover url={track.cover_url} seed={track.track_id} size={64} {empty} />
    <div class="lines">
      <div class="top">
        <h2 class="title">{track.title}</h2>
        {#if action}<span class="action">{@render action()}</span>{/if}
      </div>
      {#if line}<div class="sub" use:tip={{ text: line, cut: true }} data-test="head-line">{line}</div>{/if}
      {#if wait || badge}
        <div class="state" data-test="head-state">
          <span class="badge" bind:this={badgeEl} use:tip={hidden && word ? word : null}>
            {#if wait}<Badge tone={wait.tone} text={wait.text} tip={hidden && word ? null : wait.tip_text} />
            {:else}{@render badge?.(hidden && !!word)}{/if}
          </span>
          {#if word}<span class="word" bind:this={wordEl}
            data-hidden={hidden || undefined}>{word}</span>{/if}
        </div>
      {/if}
      {#if children}<div class="extra">{@render children()}</div>{/if}
    </div>
  </div>
  {#if link}
    <div class="open" data-test="head-link">
      <!-- the link beside the logo names the service -->
      <span class="svc" aria-hidden="true"><ServiceMark service={logoOf(link.service)} /></span>
      <ExternalLink href={link.url} label={link.label} />
    </div>
  {/if}
</div>

<style>
  .th { display: flex; flex-direction: column; min-width: 0; }
  .head { display: flex; gap: var(--s-3); align-items: center; min-width: 0; }
  .lines { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .top { display: flex; align-items: baseline; gap: var(--s-2); min-width: 0; }
  .title { flex: 1; min-width: 0; margin: 0; font-size: var(--fs-title); font-weight: var(--fw-semi);
    color: var(--text-strong); overflow-wrap: anywhere; }
  .action { flex: none; }
  /* an action slot with no element in it takes no room beside the title */
  .action:not(:has(*)) { display: none; }
  .sub { font-size: var(--fs-small); color: var(--text-muted); min-width: 0; white-space: nowrap; overflow: hidden;
    text-overflow: ellipsis; }
  /* one line, the badge's height: a word that doesn't fit beside the badge wraps onto the second line, which the
     clip hides (row-gap pushes it fully out of the box) */
  .state { position: relative; display: flex; flex-wrap: wrap; align-items: center; column-gap: var(--s-2);
    row-gap: var(--s-4); height: var(--h-badge-line); overflow: hidden; margin-top: var(--s-1); min-width: 0;
    --h-badge-line: 20px; }
  /* the badge sits in a line of the word's own font, so its text shares the word's baseline whatever it is handed: a
     badge, one in a wrapper, or two side by side (a box that only centres it puts a bare badge a device pixel high) */
  .badge { flex: none; height: var(--h-badge-line); font-size: var(--fs-small); line-height: var(--h-badge-line); }
  .word { flex: none; white-space: nowrap; font-size: var(--fs-small); color: var(--text-muted);
    line-height: var(--h-badge-line); }
  .extra { margin-top: var(--s-1); min-width: 0; }
  /* the song's page, at the card's foot: ruled like a list row, edge to edge inside the card's padding */
  .open { display: flex; align-items: center; gap: var(--s-2); min-height: var(--h-list-row);
    margin: var(--s-3) calc(-1 * var(--s-4)) calc(-1 * var(--s-4)); padding: 0 var(--s-4);
    border-top: var(--bw) solid var(--line-soft); font-size: var(--fs-small); min-width: 0; }
  .svc { display: inline-flex; flex: none; }
  .open :global(.ext) { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
