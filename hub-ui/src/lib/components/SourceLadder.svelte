<script lang="ts">
  // Where the music comes from, best first (spec settings-setup §4): four rungs on a vertical chain, each lit in its
  // quality colour when the download uses it, greyed with an outlined node when it doesn't; the chain passes an
  // unlit rung dashed (the download skips it). Rungs: Qobuz · the artist's own file · Premium streams (one chip per
  // account, either lights it) · free streams. Under the chain one Hint says what the setup means (the engine's
  // `ladder_text`). Settings shows it full width; Setup `compact` in its 372 px column, with the short sub-lines.
  // The line may take two lines where the column is narrow (the four sentences don't fit one at 372 px).
  // `downloads={null}` is loading: every rung greyed, the unknown lines and the summary as Skeletons, nothing
  // clickable. `onpick(row)`: Qobuz's name and each account chip select that row (Settings) or scroll to its card
  // (Setup); without it the names and chips are plain text. A chip that is paused or used up for today goes to
  // Download limits instead (the chip's `href_kind`, on every page: that is where the pause is explained and lifted,
  // plan R26). Every state is in words: the sub-lines, and each chip's "YouTube Premium: signed in" (read out, and
  // its tooltip). State changes fade (`--t-state`, colours only, so reduced motion keeps them); sizes are fixed,
  // more width only gives the sub-lines room.
  import { RUNG_IDS, type DownloadsView, type LadderRung, type RungId, type StateTone } from '../bridge/types';
  import Badge from './Badge.svelte';
  import Hint from './Hint.svelte';
  import Skeleton from './Skeleton.svelte';
  import StatusMark from './StatusMark.svelte';
  import Surface from './Surface.svelte';
  import { limitsRoute, link } from '../router';

  type Row = 'qobuz' | 'youtube' | 'soundcloud';
  let { downloads, onpick, compact = false, test }: {
    downloads: DownloadsView | null; onpick?: (row: Row) => void; compact?: boolean; test?: string;
  } = $props();

  type Tone = 'lossless' | 'good_lossy' | 'weak';
  /** What stays the window's per rung: its name, quality badge and colour (the engine sends `lit`, the lines and the
   *  chips). The badge numbers are `words.GAIN_KBPS` (the engine's gain figures, also in `ladder_text`): change both. */
  const RUNG_LOOK: Record<RungId, { name: string; badge: string; tone: Tone }> = {
    qobuz: { name: 'Qobuz', badge: 'LOSSLESS', tone: 'lossless' },
    own: { name: "The artist's own file", badge: 'OFTEN LOSSLESS', tone: 'lossless' },
    premium: { name: 'Premium streams', badge: '~256 KBPS', tone: 'good_lossy' },
    free: { name: 'Free streams', badge: '~130 KBPS', tone: 'weak' },
  };
  const COLOUR: Record<Tone, string> = { lossless: '--q-lossless', good_lossy: '--q-good', weak: '--q-weak' };
  /** The chips' names, also while the ladder is loading (the engine's `label_text` says each one's state). */
  const CHIPS: { service: 'youtube' | 'soundcloud'; name: string }[] = [{ service: 'youtube', name: 'YouTube' }, { service: 'soundcloud', name: 'SoundCloud' }];

  /** The four rungs best first: each one's look beside what the engine sent (null while loading). */
  const rungs = $derived(RUNG_IDS.map((id) => {
    const sent: LadderRung | null = downloads?.ladder.find((r) => r.rung === id) ?? null;
    return { id, look: RUNG_LOOK[id], sent };
  }));
  const pickable = $derived(!!onpick && !!downloads);
  const loading = $derived(!downloads);
</script>

<!-- a chip's content: its mark, its name (the label says the state, read out) -->
{#snippet mark(name: string, state: StateTone, label: string)}
  <StatusMark tone={state} /><span aria-hidden="true">{name}</span><span class="sr-only">{label}</span>
{/snippet}

<Surface kind="card" label="Where your music comes from" data-test={test}>
  {#snippet header()}<Hint text="best first" />{/snippet}
  <ol class="lad" class:compact aria-busy={loading}>
    {#each rungs as r, i (r.id)}
      {@const lit = r.sent?.lit ?? false}
      {@const words = r.sent ? (compact ? r.sent.compact_text : r.sent.text) : null}
      <li class="rung" class:lit class:before-off={lit && !rungs[i + 1]?.sent?.lit}
        style="--c: var({COLOUR[r.look.tone]}); --c-line: var({COLOUR[r.look.tone]}-line)" data-rung={r.id} data-lit={lit}>
        <span class="node" aria-hidden="true"></span>
        {#if r.id === 'qobuz' && pickable}
          <button type="button" class="name pick" onclick={() => onpick?.('qobuz')} data-test={test && `${test}-qobuz`}>{r.look.name}</button>
        {:else}<span class="name">{r.look.name}</span>{/if}
        <span class="q"><Badge tone={lit ? r.look.tone : 'muted'} text={r.look.badge} /></span>
        {#if words !== null}<span class="words" title={words}>{words}</span>
        {:else}<span class="words wait"><Skeleton height={12} width="120px" /></span>{/if}
        {#if r.id === 'premium'}
          <span class="chips">
            {#each CHIPS as c (c.service)}
              {@const chip = r.sent?.chips.find((x) => x.service === c.service) ?? null}
              {#if !chip}
                <span class="chip tone-none" title="{c.name}: checking">{@render mark(c.name, 'none', `${c.name}: checking`)}</span>
              {:else if chip.href_kind}
                <a class="chip tone-{chip.tone}" href={limitsRoute(c.service)} use:link title={chip.label_text}
                  data-test={test && `${test}-${c.service}`}>{@render mark(c.name, chip.tone, chip.label_text)}</a>
              {:else if pickable}
                <button type="button" class="chip tone-{chip.tone}" title={chip.label_text} onclick={() => onpick?.(c.service)}
                  data-test={test && `${test}-${c.service}`}>{@render mark(c.name, chip.tone, chip.label_text)}</button>
              {:else}
                <span class="chip tone-{chip.tone}" title={chip.label_text}>{@render mark(c.name, chip.tone, chip.label_text)}</span>
              {/if}
            {/each}
          </span>
        {/if}
      </li>
    {/each}
  </ol>
  <div class="line">
    {#if downloads}<Hint text={downloads.ladder_text} data-test={test && `${test}-line`} />
    {:else}<span class="wait-line"><Skeleton height={12} width="60%" /></span>{/if}
  </div>
</Surface>

<style>
  .lad { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
  /* fixed rung height (the Premium rung grows by its chips' row only); node · words · quality badge */
  .rung { position: relative; display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; column-gap: var(--s-3);
    align-items: start; min-height: 44px; padding: var(--s-1) 0; }
  .lad.compact .rung { min-height: var(--h-list-row); }
  /* the node sits on the name's first line (centre 12 px from the rung's top): lit = filled in the rung's colour
     with a faint halo, off = an outlined hole */
  .node { position: relative; justify-self: center; margin-top: 2px; width: 12px; height: 12px; border-radius: 50%;
    background: var(--c); border: var(--bw-accent) solid var(--c); z-index: 1;
    transition: background-color var(--t-state) var(--ease), border-color var(--t-state) var(--ease); }
  .node::before { content: ''; position: absolute; inset: -3px; border-radius: 50%; background: var(--c); opacity: .18;
    transition: opacity var(--t-state) var(--ease); }
  .rung:not(.lit) .node { background: var(--bg); border-color: var(--line-control-hover); }
  .rung:not(.lit) .node::before { opacity: 0; }
  /* the chain to the next rung, from under this node to just above the next: solid in the rung's colour, dashed
     grey into and out of an unlit rung */
  .rung:not(:last-child)::after { content: ''; position: absolute; left: 9px; top: 23px; bottom: -1px;
    border-left: 2px solid var(--c-line); transition: border-color var(--t-state) var(--ease); }
  .rung:not(.lit)::after, .rung.before-off::after { border-left-style: dashed; border-left-color: var(--line-control-hover); }

  /* the badge sits beside the name only, so the sub-line and the chips take the rung's full width under both */
  .node { grid-area: 1 / 1 / span 3; }
  .name { grid-area: 1 / 2; justify-self: start; }
  .q { grid-area: 1 / 3; }
  .words { grid-area: 2 / 2 / auto / span 2; justify-self: start; margin-top: 1px; }
  .chips { grid-area: 3 / 2 / auto / span 2; }
  .name, .words { max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    transition: color var(--t-state) var(--ease); }
  .name { font-size: var(--fs-body); line-height: 16px; font-weight: var(--fw-semi); color: var(--text-strong); }
  .words { font-size: var(--fs-small); line-height: 16px; color: var(--text-muted); }
  /* off: greyed but readable (4.5:1, design language §3), the words still say why */
  .rung:not(.lit) .name { color: var(--text-muted); font-weight: var(--fw-medium); }
  .rung:not(.lit) .words { color: var(--text-label); }
  .words.wait { display: flex; align-items: center; height: 16px; width: 120px; }
  /* Qobuz's name picks its row: a text link (it dims when held, never shrinks) */
  .pick { padding: 0; text-align: left; cursor: pointer; }
  .pick:hover { color: var(--accent-text); }
  .pick:active { transform: none; opacity: var(--link-press); }
  .q { display: flex; height: 16px; align-items: center; }
  .q :global(.badge) { transition: color var(--t-state) var(--ease), border-color var(--t-state) var(--ease); }

  .chips { display: flex; gap: var(--s-2); margin: var(--s-1) 0 var(--s-1); max-width: 100%; }
  .chip { display: inline-flex; align-items: center; gap: 6px; height: var(--h-ctl-sm); padding: 0 var(--s-2) 0 5px;
    border-radius: var(--r-ctl); border: var(--bw) solid var(--ctl-line); background: var(--ctl-bg); color: var(--text);
    font-size: var(--fs-small); font-weight: var(--fw-medium); white-space: nowrap; flex: none;
    transition: color var(--t-state) var(--ease), border-color var(--t-state) var(--ease), background-color var(--t-hover) var(--ease),
      transform var(--t-press) ease-out; }
  .chip.tone-none { color: var(--text-label); border-style: dashed; background: none; }
  button.chip, a.chip { cursor: pointer; text-decoration: none; }
  /* the link chip presses like the button chips (base.css scales buttons only) */
  a.chip:active { transform: scale(.97); }
  button.chip:hover, a.chip:hover { background: var(--ctl-hover); border-color: var(--line-control-hover); }

  .line { border-top: var(--bw) solid var(--line-soft); padding-top: var(--s-3); min-width: 0; }
  /* the sentence is the ladder's conclusion, so it is never cut short: at Setup's 372 px (and a narrow Settings
     column) it takes a second line, never a third */
  .line :global([data-hint]) { white-space: normal; display: -webkit-box; -webkit-box-orient: vertical;
    -webkit-line-clamp: 2; line-clamp: 2; }
  .wait-line { display: flex; align-items: center; height: calc(var(--fs-small) * 1.4); }
</style>
