// Download limits page: what the window itself keeps, tested in limitsModel.test.ts. The zones, tones, verdicts,
// comparisons, today and backlog lines, warning rows and the suggestion all come from the engine (`Limits`,
// `ServiceUsage`, `WhatIf`); the window keeps the draft (the limit and the extra being tried) and its words.
import { SERVICES, type Fail, type Service } from '$lib/bridge/types';

export type Draft = { limit: number; extra: number };

/** The risk scale's track ends here; the number field takes values up to `setting.max`. */
export const SLIDER_MAX = 150;
export const WHAT_IF_THROTTLE_MS = 150;

/** Back / Save are always in the foot, off until the draft differs from the saved setting. */
export function isChanged(d: Draft, saved: { limit: number; extra_today: number }): boolean {
  return d.limit !== saved.limit || d.extra !== saved.extra_today;
}

/** A typed limit, held to the sent bounds before it becomes the draft. */
export function clampLimit(v: number, max: number): number {
  return Math.min(max, Math.max(1, Math.round(v)));
}

export type SaveProblem = { title: string | null; message: string };
/** The foot's note of a save that failed. A refusal's message says it all, and so does a headline with nothing under
 *  it; else the headline stands over its detail. */
export function saveProblem({ kind, message, said }: Pick<Fail, 'kind' | 'message' | 'said'>): SaveProblem {
  if (kind === 'refused') return { title: null, message };
  return said.detail_text ? { title: said.title_text, message: said.detail_text } : { title: null, message: said.title_text };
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
