<script lang="ts">
  // The upgrade decision (mockup todo-decisions, spec §6.6), the same in To-do's and the Library's details: two cards. "Upgrade ready" holds the comparison: the
  // spectra with what each version is under them (Now and New both as a quality, "MP3 · 320 kbps" / "FLAC ·
  // lossless"), the compare player, and the "Edit" row (a fact about the audio, not a promise about rekordbox).
  // "In rekordbox" (`upgrade.ways`) is UpgradeWaysCard's. When the sync's Auto-upgrade refused it (`auto_refused`), a
  // warn NoteCard with the refusal's words opens the cards, above the comparison and the actions (stage C plan §6.3: it
  // is this panel's news, and at the end of a long body it sat under the foot's fade; the waiting sentence is
  // UpgradeFoot's Hint). The action itself ("Replace with lossless") is the panel foot's filled button (UpgradeFoot, reading the
  // same UpgradeFlow, which holds the pick).
  import type { TrackDetail, Upgrade } from '$lib/bridge/types';
  import { ComparePlayer, KeyValue, NoteCard, Spectrum, Surface, tip } from '$lib/components';
  import { foundText, upgradeLabel } from '$lib/format';
  import type { Picture } from './picturesFlow.svelte';
  import { KEPT_FILE, nowLabel, nowTip } from './decisionModel';
  import type { UpgradeFlow } from './flows.svelte';
  import UpgradeWaysCard from './UpgradeWaysCard.svelte';

  let { track, current, upgrade, flow }: {
    track: Pick<TrackDetail, 'audio_url' | 'duration_s' | 'source_format_line' | 'quality_label' | 'file_state_text'>
      & { upgrade: Upgrade | null };
    /** the two versions' pictures, each with what its box waits for (PicturesFlow) */
    current: Picture; upgrade: Picture;
    /** holds the pick; while a job runs the choice waits */
    flow: UpgradeFlow;
  } = $props();

  const up = $derived(track.upgrade!);
  const ways = $derived(up.ways);
  const way = $derived(flow.way(ways));
  const now = $derived(nowLabel(track));
</script>

{#if up.auto_refused}
  <NoteCard tone="warn" data-test="auto-refused" data-reason={up.auto_refused.reason}>{up.auto_refused.message}</NoteCard>
{/if}

<Surface kind="card" tone="good" label={upgradeLabel(up.what)} summary={foundText(up.found) || undefined}>
  <div class="up" data-test="upgrade-box" data-swap={ways.choice}>
    <div class="specs">
      <div>
        <Spectrum spectrum={current.spectrum} height={28} loading={current.loading} error={current.error}
          away={track.file_state_text} cutoffLabel={false} />
        <span class="fmt"><span class="caps">Now</span><span class="q" use:tip={nowTip(track) ?? { text: now, cut: true }}
          data-test="upgrade-now">{now}</span></span>
      </div>
      <div>
        <Spectrum spectrum={upgrade.spectrum} height={28} loading={upgrade.loading} error={upgrade.error}
          cutoffLabel={false} />
        <span class="fmt"><span class="caps">New</span><span class="q" title={up.format_line}>{up.format_line}</span></span>
      </div>
    </div>
    {#if track.audio_url && up.audio_url}
      <ComparePlayer total={track.duration_s} a={{ url: track.audio_url, label: 'Now' }}
        b={{ url: up.audio_url, label: 'New' }} />
    {/if}
    <KeyValue k="Edit" keyWidth={44}>
      <span class="edit" data-test="upgrade-edit" data-tone={up.edit_tone}><span class="dot {up.edit_tone}" aria-hidden="true"></span>{up.edit_text}</span>
    </KeyValue>
  </div>
</Surface>

<UpgradeWaysCard {ways} {way} onpick={(w) => (flow.picked = w)} kept={KEPT_FILE} summary="a new track" test="upgrade"
  disabled={flow.busy !== null} />

<style>
  .up { display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; }
  .specs { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-2); }
  .specs > div { display: flex; flex-direction: column; gap: var(--s-1); min-width: 0; }
  /* NOW over "MP3 · 320 kbps": the version's name in caps, its quality whole on the line under it (side by side they
     didn't fit a column at 1100: "Opus · 135 k…"); cut with … only in a very narrow column */
  .fmt { display: flex; flex-direction: column; gap: 1px; min-width: 0; font-size: var(--fs-small); color: var(--text-muted); }
  .q { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .caps { font-size: var(--fs-label); text-transform: uppercase; letter-spacing: 0.7px; color: var(--text-label); }
  .edit { display: inline-flex; align-items: baseline; gap: 6px; min-width: 0; }
  .dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; align-self: flex-start; margin-top: 0.45em; }
  .dot.good { background: var(--q-lossless); }
  .dot.warn { background: var(--q-good); }
  .dot.muted { background: var(--q-other); }
</style>
