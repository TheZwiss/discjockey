// Download limits page: what the window itself keeps, tested in limitsModel.test.ts. The zones, tones, verdicts,
// comparisons, today and backlog lines, warning rows and the suggestion all come from the engine (`Limits`,
// `ServiceUsage`, `WhatIf`); the window keeps the draft (the limit and the extra being tried) and its words.
import { SERVICES, type Service } from '$lib/bridge/types';

export type Draft = { limit: number; extra: number };

/** The risk scale's track ends here; the number field takes values up to `setting.max`. */
export const SLIDER_MAX = 150;
export const WHAT_IF_THROTTLE_MS = 150;

/** Back / Save are always in the foot, off until the draft differs from the saved setting. */
export function isChanged(d: Draft, saved: { limit: number; extra_today: number }): boolean {
  return d.limit !== saved.limit || d.extra !== saved.extra_today;
}
export function footerLabels(d: Draft, saved: { limit: number; extra_today: number }): { back: string; save: string } {
  if (d.limit !== saved.limit) return { back: `Back to ${saved.limit}`, save: `Save ${d.limit} a day` };
  if (d.extra !== saved.extra_today) return { back: 'Undo', save: d.extra ? `Save +${d.extra} for today` : 'Save' };
  return { back: 'Undo', save: 'Save' };
}

/** A typed limit, held to the sent bounds before it becomes the draft. */
export function clampLimit(v: number, max: number): number {
  return Math.min(max, Math.max(1, Math.round(v)));
}

export const pageTitle = 'Download limits';
/** Whether a route's `service` names one of the contract's services. */
export const isService = (v: string | undefined): v is Service => !!v && (SERVICES as readonly string[]).includes(v);

export const HONEST_NOTE: Record<Service, string> = {
  qobuz: "Qobuz doesn't publish limits, so these levels are cautious estimates, not knowledge. Many downloads on one "
    + 'day after a long break look worse than a steady daily amount, so only part of an unused day carries over.',
  youtube: 'YouTube publishes no limits and is known to block accounts with unusual traffic. For most people this is '
    + "their Google account, with Gmail. Downloading breaks YouTube's terms. Keep the limit low; the pauses and the "
    + "automatic stop lower the risk but don't remove it.",
  soundcloud: "SoundCloud doesn't publish limits either, so these levels are cautious estimates. Downloading breaks "
    + "SoundCloud's terms; the pauses and the automatic stop lower the risk but don't remove it.",
};

export const SUGGESTION_WHY = 'A slower pace makes that less likely.';
