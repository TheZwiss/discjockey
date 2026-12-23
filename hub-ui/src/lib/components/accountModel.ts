// The account panel's model (spec settings-setup §5, §7.1, §10, §13): where the sign-in stands (its phase), the one
// main action of a phase, the Qobuz password steps. Every fact and sentence of an account comes from the engine
// (`DownloadsAccount`, `FindLogins`, `AccountCheck`); this file only decides which of the panel's phases is showing.
// Credentials never pass through here except in `takeSecret`, which empties the element it reads.
import type {
  AccountCheck, AccountSaved, DownloadsAccount, DownloadsView, FindLogins, JobSnap, LoginChoice, LoginOffer,
  Service,
} from '../bridge/types';
import { WRITE_BLOCKED } from '../copy';

export type AccountService = Exclude<Service, 'qobuz'>;

/** The risk notes behind the ⓘ beside the name (spec §5 item 5). */
export const RISK_NOTE: Record<Service, string> = {
  qobuz: "Downloading with streamrip is against Qobuz's terms. Discjockey keeps the risk low (pauses, daily limit, "
    + "automatic stop), but can't remove it.",
  youtube: "Downloading breaks YouTube's terms. YouTube is known to block accounts with unusual traffic, and for most "
    + "people that is their Google account, with Gmail. The daily limit and the pauses lower the risk but don't "
    + 'remove it.',
  soundcloud: "Downloading breaks SoundCloud's terms. The daily limit and the pauses lower the risk but don't remove "
    + 'it. Discjockey never works around copy protection: Go+ tracks that are protected are skipped.',
};

/** Reads a secret out of its input element and empties the element at once. */
export function takeSecret(el: { value: string } | null | undefined): string {
  if (!el) return '';
  const v = el.value;
  el.value = '';
  return v;
}

// ---- the panel's phase ----

/** A browser profile the panel offers: found with a login, none found (Sign in), or one macOS doesn't let us read.
 *  The engine's offer, with its words; `picked`: chosen in "Use another browser" (Cancel goes back to the account's
 *  state). */
export type Offer = LoginOffer & { picked?: boolean };

/** The part of find_logins' answer the panel reads: the first offer and the "Use another browser" menu. */
export type LoginsAnswer = Pick<FindLogins, 'offer' | 'menu'>;

/** Where the panel stands. `opening`: Sign in was clicked and the engine's first SignInPhase event (its words) has not
 *  come yet. */
export type PanelPhase =
  | { kind: 'looking' }
  | { kind: 'error'; message: string }
  | Offer
  | { kind: 'opening' }
  | { kind: 'waiting'; text: string; hint_text: string | null }
  | { kind: 'checking' }
  | { kind: 'result'; message: string; tone: AccountCheck['tone']; retry: Offer | { kind: 'form' } | null }
  | { kind: 'working' }
  | { kind: 'no_premium' }
  | { kind: 'form'; editing?: boolean };

/** An account's phase: a running or just-ended flow (`active`) wins; else the saved account's state (works, free
 *  login, a login macOS keeps shut); else what find_logins offered (looking while it hasn't answered, error when it
 *  failed). */
export function accountPhase(a: DownloadsAccount | null, logins: LoginsAnswer | null, loadError: string | null,
  active: PanelPhase | null): PanelPhase {
  if (active) return active;
  if (a?.works) return { kind: 'working' };
  if (a?.state === 'no_premium') return { kind: 'no_premium' };
  if (a?.unreadable) return { ...a.unreadable };
  if (loadError) return { kind: 'error', message: loadError };
  if (!a || !logins) return { kind: 'looking' };
  return { ...logins.offer };
}

/** Qobuz's phase: the flow wins; signed in → working; else the email and password form. */
export function qobuzPhase(q: DownloadsView['qobuz'] | null, active: PanelPhase | null): PanelPhase {
  if (active) return active;
  if (!q) return { kind: 'looking' };
  return q.works ? { kind: 'working' } : { kind: 'form' };
}

export type MainAction = { kind: 'use' | 'sign-in' | 'privacy' | 'qobuz-sign-in' | 'look-again'; label: string };
/** The phase's one main action (the Panel foot's filled button; Setup's card button): nothing while it works or
 *  waits. A login macOS keeps shut until the person gives Full Disk Access (`needs_full_disk_access`, the engine's
 *  rule: Safari) → Open System Settings; another unreadable browser is checked again; a failed look for logins is
 *  tried again. */
export function mainAction(phase: PanelPhase): MainAction | null {
  switch (phase.kind) {
    case 'found': return { kind: 'use', label: 'Use this login' };
    case 'none': return phase.browser ? { kind: 'sign-in', label: 'Sign in' } : { kind: 'look-again', label: 'Look again' };
    case 'unreadable': return phase.needs_full_disk_access ? { kind: 'privacy', label: 'Open System Settings' }
      : { kind: 'use', label: 'Use this login' };
    case 'result': {
      // a login that answered but without Premium/Go+ (warn) is the right login: using it again is checking again
      const again = phase.retry ? mainAction(phase.retry) : null;
      return again?.kind === 'use' && phase.tone === 'warn' ? { ...again, label: 'Check again' } : again;
    }
    case 'form': return { kind: 'qobuz-sign-in', label: 'Sign in' };
    case 'error': return { kind: 'look-again', label: 'Try again' };
    default: return null;
  }
}

/** A result that offers nothing to do again (a failed sign-out, System Settings that didn't open): the panel gives
 *  it an OK that goes back to the account's own state, so no result is a dead end. */
export function dismissable(phase: PanelPhase): boolean {
  return phase.kind === 'result' && !mainAction(phase) && phase.retry?.kind !== 'form';
}

/** A finished check (setup_account / account_sign_in) as the next phase: null when it works (the state line says
 *  so), the engine's `unreadable` offer when macOS refused the cookies, else the check's words with the offer to try
 *  again (`retry`; null where the flow has none: the result then gets an OK). */
export function checkPhase(saved: Pick<AccountSaved, 'check' | 'unreadable'>, retry: Offer | null): PanelPhase | null {
  const { check, unreadable } = saved;
  if (check.ok) return null;
  if (unreadable) return { ...unreadable, picked: retry?.picked };
  return { kind: 'result', message: check.message, tone: check.tone, retry };
}

/** A "Use another browser" pick as the offer the panel shows (its main action then does it). */
export function pickedPhase(c: LoginChoice): Offer {
  return { ...c.offer, picked: true };
}

// ---- disabled ----

/** Why the panel's write buttons are off: a terminal run, the hub's sync, another change, another sign-in (the hub
 *  store keeps a waiting sign-in in its own `sign_in` slot, never in `job`). */
export function accountBlocked(s: { job: JobSnap | null; console_running: boolean; sign_in?: JobSnap | null }): string | null {
  if (s.console_running) return WRITE_BLOCKED.console;
  if (s.job?.running) return s.job.kind === 'sync' ? 'Wait until the sync has finished.' : WRITE_BLOCKED.busy;
  if (s.sign_in?.running) return 'Another sign-in is waiting for the browser.';
  return null;
}

// ---- Qobuz with a Google, Apple or Facebook account: give it a password once (spec settings-setup §13) ----

export const QOBUZ_PASSWORD_URL = 'https://www.qobuz.com/signin/forget-password';
export function qobuzPasswordSteps(): string[] {
  return ["Open Qobuz's page and enter your account's e-mail.", 'Open the e-mail from Qobuz and choose a password.',
    'Sign in here with that e-mail and password.'];
}
