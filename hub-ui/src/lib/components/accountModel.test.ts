import { describe, expect, it } from 'vitest';
import { withOffers, withWords, type DownloadsFacts } from '../bridge/fake/accountWords';
import type { DownloadsAccount, DownloadsView, FindLogins, JobSnap, LoginBrowser, LoginOffer } from '../bridge/types';
import { WRITE_BLOCKED } from '../copy';
import {
  accountBlocked, accountPhase, checkPhase, dismissable, mainAction, pickedPhase, qobuzPasswordSteps, qobuzPhase,
  takeSecret, QOBUZ_PASSWORD_URL, RISK_NOTE, type Offer,
} from './accountModel';

const OFF: DownloadsFacts['youtube'] = { state: 'off', browser: null, browser_name: null, profile: null, profile_name: null,
  last_check: null, tracks: 0 };
const view = (over: Partial<DownloadsFacts> = {}): DownloadsView => withWords({
  qobuz: { state: 'on', last_check: { ok: true, problem: null, kbps: null, at: '2026-10-22T09:15:00' }, tracks: 412 },
  youtube: OFF, soundcloud: OFF, library: { lossless: 412, account: 0, free: 31 }, ...over }, '2026-10-22');
const acc = (over: Partial<DownloadsFacts['youtube']> = {}): DownloadsAccount => view({ youtube: { ...OFF, ...over } }).youtube;
const chrome = (profiles: LoginBrowser['profiles'], def = true): LoginBrowser => ({ id: 'chrome', name: 'Chrome',
  default: def, readable: true, problem: null, profiles });
const safari = (def = false): LoginBrowser => ({ id: 'safari', name: 'Safari', default: def, readable: false,
  problem: 'no_access', profiles: [{ id: null, name: 'Safari', signed_in: false }] });
const firefox = (signed = false): LoginBrowser => ({ id: 'firefox', name: 'Firefox', default: false, readable: true,
  problem: null, profiles: [{ id: 'abc.default', name: 'default', signed_in: signed }] });
const fl = (...browsers: LoginBrowser[]): FindLogins => withOffers('youtube', browsers);
const snap = (kind: string, running = true): JobSnap => ({ id: 'job:00000001', kind, track_id: null, started: '', running,
  stopping: false, last: {}, results: [], finished: null, actions: [] });
/** An offer the way the engine sends it, from the first offer of a Mac with these browsers. */
const offerOf = (kind: 'found' | 'none' | 'unreadable'): Offer => {
  const f = { found: fl(chrome([{ id: 'Default', name: 'Person 1', signed_in: true }])),
    none: fl(chrome([{ id: 'Default', name: 'Person 1', signed_in: false }])), unreadable: fl(safari(true)) }[kind];
  return f.offer;
};

describe('the panel phase', () => {
  const logins = fl(chrome([{ id: 'Default', name: 'Person 1', signed_in: true }]));
  it('a running flow wins over everything', () => {
    expect(accountPhase(acc({ state: 'on' }), logins, null, { kind: 'checking' })).toEqual({ kind: 'checking' });
  });
  it('a saved account shows its state: it works, a free login, or a login macOS keeps shut (the engine sends that offer)', () => {
    expect(accountPhase(acc({ state: 'on' }), null, null, null)).toEqual({ kind: 'working' });
    expect(accountPhase(acc({ state: 'paused' }), null, null, null)).toEqual({ kind: 'working' });
    expect(accountPhase(acc({ state: 'used_up' }), null, null, null)).toEqual({ kind: 'working' });
    expect(accountPhase(acc({ state: 'no_premium' }), null, null, null)).toEqual({ kind: 'no_premium' });
    const shut = acc({ state: 'unreadable', browser: 'safari', browser_name: 'Safari' });
    expect(shut.unreadable).not.toBeNull();
    expect(accountPhase(shut, null, null, null)).toEqual(shut.unreadable);
  });
  it('looking until both answers are there, then the engine\'s first offer; a failed look is an error', () => {
    expect(accountPhase(null, logins, null, null)).toEqual({ kind: 'looking' });
    expect(accountPhase(acc(), null, null, null)).toEqual({ kind: 'looking' });
    expect(accountPhase(acc(), null, 'The engine is not answering.', null)).toEqual(
      { kind: 'error', message: 'The engine is not answering.' });
    expect(accountPhase(acc(), logins, null, null)).toEqual(logins.offer);
    // a lost login (saved browser, state off) is offered a sign-in again
    expect(accountPhase(acc({ browser: 'chrome', browser_name: 'Chrome' }), logins, null, null).kind).toBe('found');
  });
  it('Qobuz: a working source shows working, everything else is the form', () => {
    expect(qobuzPhase(null, null)).toEqual({ kind: 'looking' });
    expect(qobuzPhase(view().qobuz, null)).toEqual({ kind: 'working' });
    expect(qobuzPhase(view({ qobuz: { state: 'paused', last_check: null, tracks: 0 } }).qobuz, null)).toEqual({ kind: 'working' });
    expect(qobuzPhase(view({ qobuz: { state: 'skipped', last_check: null, tracks: 0 } }).qobuz, null)).toEqual({ kind: 'form' });
    expect(qobuzPhase(view().qobuz, { kind: 'form', editing: true })).toEqual({ kind: 'form', editing: true });
  });
});

describe('main action', () => {
  const found = offerOf('found');
  const none = offerOf('none');
  it('one per phase that needs the user', () => {
    expect(mainAction(found)).toEqual({ kind: 'use', label: 'Use this login' });
    expect(mainAction(none)).toEqual({ kind: 'sign-in', label: 'Sign in' });
    expect(mainAction({ ...none, browser: null, browser_name: null })).toEqual({ kind: 'look-again', label: 'Look again' });
    expect(mainAction(offerOf('unreadable'))).toEqual({ kind: 'privacy', label: 'Open System Settings' });
    // the engine says which unreadable login needs Full Disk Access (Safari's); another one is used again
    expect(offerOf('unreadable').needs_full_disk_access).toBe(true);
    const shutChrome = fl({ ...chrome([{ id: 'Default', name: 'Person 1', signed_in: false }]), readable: false, problem: 'no_access' }).offer;
    expect(shutChrome).toMatchObject({ kind: 'unreadable', browser: 'chrome', needs_full_disk_access: false });
    expect(mainAction(shutChrome)).toEqual({ kind: 'use', label: 'Use this login' });
    expect(mainAction({ ...shutChrome, needs_full_disk_access: true })?.kind).toBe('privacy');
    expect(mainAction({ kind: 'result', message: 'x', tone: 'problem', retry: none })?.kind).toBe('sign-in');
    // the login answered without Premium/Go+: the same login is checked again, a failed one is used again
    expect(mainAction({ kind: 'result', message: 'x', tone: 'warn', retry: found }))
      .toEqual({ kind: 'use', label: 'Check again' });
    expect(mainAction({ kind: 'result', message: 'x', tone: 'problem', retry: found }))
      .toEqual({ kind: 'use', label: 'Use this login' });
    expect(mainAction({ kind: 'result', message: 'x', tone: 'warn', retry: none })?.label).toBe('Sign in');
    expect(mainAction({ kind: 'form' })).toEqual({ kind: 'qobuz-sign-in', label: 'Sign in' });
    expect(mainAction({ kind: 'error', message: 'x' })).toEqual({ kind: 'look-again', label: 'Try again' });
  });
  it('nothing while it works, waits or checks', () => {
    for (const k of ['working', 'no_premium', 'looking'] as const) expect(mainAction({ kind: k })).toBeNull();
    expect(mainAction({ kind: 'opening' })).toBeNull();
    expect(mainAction({ kind: 'waiting', text: 'Waiting for your sign-in in Chrome…', hint_text: null })).toBeNull();
    expect(mainAction({ kind: 'checking' })).toBeNull();
  });
  it('a finished check: works → the state says it; else the engine\'s words and tone with the offer again; Safari refused → the engine\'s unreadable offer', () => {
    const ok = { ok: true, problem: null, kbps: 256, message: 'ok', tone: 'good' as const };
    expect(checkPhase({ check: ok, unreadable: null }, found)).toBeNull();
    expect(checkPhase({ check: { ok: false, problem: 'no_premium', kbps: 160, message: 'No Premium.', tone: 'warn' }, unreadable: null }, found))
      .toEqual({ kind: 'result', message: 'No Premium.', tone: 'warn', retry: found });
    expect(checkPhase({ check: { ok: false, problem: 'not_logged_in', kbps: null, message: 'Not signed in.', tone: 'problem' },
      unreadable: null }, found)).toMatchObject({ tone: 'problem' });
    // no offer to try again (the saved login's browser is not in the menu): the engine's words, an OK to leave
    expect(checkPhase({ check: { ok: false, problem: 'not_logged_in', kbps: null, message: 'Not signed in.', tone: 'problem' },
      unreadable: null }, null)).toEqual({ kind: 'result', message: 'Not signed in.', tone: 'problem', retry: null });
    const shut: LoginOffer = offerOf('unreadable');
    expect(checkPhase({ check: { ok: false, problem: 'cookies_unreadable', kbps: null, message: 'FDA', tone: 'problem' },
      unreadable: shut }, { ...found, picked: true })).toEqual({ ...shut, picked: true });
  });
});

describe('a result with nothing to try again', () => {
  it('gets an OK (a failed sign-out); a result with a retry or the Qobuz form does not', () => {
    expect(dismissable({ kind: 'result', message: 'x', tone: 'problem', retry: null })).toBe(true);
    expect(dismissable({ kind: 'result', message: 'x', tone: 'problem', retry: offerOf('found') })).toBe(false);
    expect(dismissable({ kind: 'result', message: 'x', tone: 'problem', retry: { kind: 'form' } })).toBe(false);
    expect(dismissable({ kind: 'working' })).toBe(false);
  });
});

describe('Use another browser', () => {
  const f = fl(firefox(true), safari(), chrome([{ id: 'Default', name: 'Person 1', signed_in: false },
    { id: 'Profile 2', name: 'Work', signed_in: true }]));
  it('a pick becomes the engine\'s offer for that row, marked picked: the main action then carries it out', () => {
    const [p1, work, , saf] = f.menu;
    expect(pickedPhase(work)).toEqual({ ...work.offer, picked: true });
    expect(mainAction(pickedPhase(work))?.kind).toBe('use');
    expect(mainAction(pickedPhase(p1))?.kind).toBe('sign-in');
    expect(mainAction(pickedPhase(saf))?.kind).toBe('privacy');
  });
});

describe('why the buttons are off', () => {
  it('terminal run, hub sync, another change, another sign-in', () => {
    expect(accountBlocked({ job: null, console_running: true })).toBe(WRITE_BLOCKED.console);
    expect(accountBlocked({ job: snap('sync'), console_running: false })).toBe('Wait until the sync has finished.');
    expect(accountBlocked({ job: snap('save_playlists'), console_running: false })).toBe(WRITE_BLOCKED.busy);
    expect(accountBlocked({ job: null, console_running: false, sign_in: snap('account_sign_in') }))
      .toBe('Another sign-in is waiting for the browser.');
    expect(accountBlocked({ job: snap('sync', false), console_running: false })).toBeNull();
  });
});

describe('Qobuz and secrets', () => {
  it('three password steps, Qobuz\'s page, the risk notes', () => {
    expect(qobuzPasswordSteps()).toHaveLength(3);
    expect(qobuzPasswordSteps()[2]).toContain('e-mail and password');
    expect(QOBUZ_PASSWORD_URL).toBe('https://www.qobuz.com/signin/forget-password');
    expect(RISK_NOTE.qobuz).toMatch(/Qobuz's terms/);
    expect(RISK_NOTE.youtube).toMatch(/Google account/);
  });
  it('takeSecret empties the element', () => {
    const el = { value: 'hunter2' };
    expect(takeSecret(el)).toBe('hunter2');
    expect(el.value).toBe('');
    expect(takeSecret(null)).toBe('');
  });
});
