<script lang="ts">
  // The upgrade decision (mockup todo-decisions, spec §6.6), the same in To-do's and the Library's details: two cards. "Upgrade ready" holds the comparison: the
  // spectra with what each version is under them (Now and New both as a quality, "MP3 · 320 kbps" / "FLAC ·
  // lossless"), the compare player, and the "Edit" row (a fact about the audio, not a promise about rekordbox).
  // "In rekordbox" is the only place where the two ways differ, so it is the only choice: with an AIFF file and the
  // same edit, Same track (recommended, = Swap) or New track (= Add as new file), the picked row listing what happens;
  // otherwise no choice, it says what will happen and why Same track isn't possible (or, with no rekordbox on this
  // Mac, that the new AIFF is a new track). Its last section says where the old file goes and, where a rekordbox
  // write follows and no outcome says it, to quit rekordbox first (plan stage B §6.3). When the sync's Auto-upgrade
  // refused it (`auto_refused`), a warn NoteCard with the refusal's words opens the cards, above the comparison and the
  // actions (stage C plan §6.3: it is this panel's news, and at the end of a long body it sat under the foot's fade;
  // the waiting sentence is UpgradeFoot's Hint). The action itself ("Replace with lossless") is the
  // panel foot's filled button (UpgradeFoot, reading the same UpgradeFlow).
  import type { TrackDetail, Upgrade } from '$lib/bridge/types';
  import { ChoiceGroup, ComparePlayer, Hint, KeyValue, NoteCard, OutcomeList, Spectrum, Surface, tip } from '$lib/components';
  import type { ChoiceOption } from '$lib/components';
  import { foundText, upgradeLabel } from '$lib/format';
  import type { Picture } from './picturesFlow.svelte';
  import { KEPT_FILE, autoNotes, editLine, nowLabel, nowTip, upgradeWays, waysTitle, type Way } from './decisionModel';

  let { track, current, upgrade, swap, way, onway, busy = false }: {
    track: Pick<TrackDetail, 'audio_url' | 'duration_s' | 'source_format_line' | 'quality_label' | 'file_state_text'>
      & { upgrade: Upgrade | null };
    /** the two versions' pictures, each with what its box waits for (PicturesFlow) */
    current: Picture; upgrade: Picture;
    /** both ways are possible (canSwap) */
    swap: boolean;
    /** the picked way, and where a new pick goes */
    way: Way; onway: (w: Way) => void;
    /** an upgrade job is running: the choice waits */
    busy?: boolean;
  } = $props();

  const up = $derived(track.upgrade!);
  const ways = $derived(upgradeWays(up, swap));
  const edit = $derived(editLine(up.alignment));
  const options = $derived(ways.options.map((o): ChoiceOption<Way> => ({ key: o.key, name: o.name, summary: o.summary,
    outcomes: o.outcomes, recommended: o.key === 'swap', test: `way-${o.key}` })));
  const now = $derived(nowLabel(track));
  // what the sync's last phase left on it: a refusal says why it was not upgraded (waiting shows under the actions)
  const refused = $derived(autoNotes(up).refused);
</script>

{#if refused}
  <NoteCard tone="warn" data-test="auto-refused" data-reason={refused.reason}>{refused.message}</NoteCard>
{/if}

<Surface kind="card" tone="good" label={upgradeLabel(up.what)} summary={foundText(up.found) || undefined}>
  <div class="up" data-test="upgrade-box" data-swap={swap}>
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
      <span class="edit" data-test="upgrade-edit" data-tone={edit.tone}><span class="dot {edit.tone}" aria-hidden="true"></span>{edit.text}</span>
    </KeyValue>
  </div>
</Surface>

{#snippet after()}
  <OutcomeList items={[KEPT_FILE]} />
  {#if ways.tip}<Hint text={ways.tip} data-test="upgrade-tip" />{/if}
{/snippet}

{#if ways.choice}
  <ChoiceGroup label="In rekordbox" {options} value={way} onchange={onway} foot={after} disabled={busy}
    test="upgrade-ways" />
{:else}
  <Surface kind="card" label={waysTitle(ways)} summary="a new track" data-test="upgrade-ways" data-choice="false">
    <div class="fixed">
      <OutcomeList items={[...ways.fixed, KEPT_FILE]} />
      {#if ways.reason}<Hint text={ways.reason} wrap class="reason" data-test="upgrade-why" />{/if}
      {#if ways.tip}<Hint text={ways.tip} data-test="upgrade-tip" />{/if}
    </div>
  </Surface>
{/if}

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
  .dot.lossless { background: var(--q-lossless); }
  .dot.good_lossy { background: var(--q-good); }
  .dot.other { background: var(--q-other); }
  .fixed { display: flex; flex-direction: column; gap: var(--s-2); }
  /* why Same track can't run, and what to do: read as a sentence, not as the faintest line of the card */
  .fixed :global(.reason) { color: var(--text); }
</style>
