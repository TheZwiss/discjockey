// Every state of the header's read status, rendered on the server (no DOM needed).
import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import ReadStatus from './ReadStatus.svelte';
import { dispatch } from '../bridge/events';
import { readWords } from '../bridge/fake/problemWords';
import type { ReadStatus as Status } from '../bridge/types';

/** A read status as the engine sends it: the words derived from the state given. */
function status(over: Partial<Status> = {}): Status {
  const s = { read_at: new Date(Date.now() - 120_000).toISOString(), minutes_ago: 2, problem: null, message: '',
    lines_changed: false, reading: false, offline: false, auto_read: true, problem_service: null,
    services: [{ service: 'spotify' as const, name: 'Spotify', connected: true }], ...over };
  return { ...s, ...readWords(s.problem, s.problem_service, s.message, s.services, false) };
}
const draw = (props: { status: Status | null; inBody?: boolean }) => render(ReadStatus, { props }).body;
const button = (body: string) => body.match(/<button\b[^>]*data-test="read-read"[^>]*>/)?.[0] ?? null;

describe('ReadStatus', () => {
  it('says when the playlists were read, with Read playlists on', () => {
    const body = draw({ status: status() });
    expect(body).toContain('Playlists read 2 min ago');
    expect(button(body)).not.toBeNull();
    expect(button(body)).not.toContain('aria-disabled');
    expect(draw({ status: status({ read_at: null, minutes_ago: null }) })).toContain("haven't been read yet");
    expect(draw({ status: status({ lines_changed: true }) })).toContain('Your playlists changed since.');
  });

  it('keeps Read playlists beside a stored problem it says itself', () => {
    const body = draw({ status: status({ problem: 'config_invalid', message: 'settings.json: not a number.' }) });
    expect(body).toContain('data-kind="config_invalid"');
    expect(button(body)).not.toContain('aria-disabled');
  });

  it('leaves the problem to the body of a page that shows it there', () => {
    const body = draw({ status: status({ problem: 'config_invalid' }), inBody: true });
    expect(body).not.toContain('data-kind');
    expect(button(body)).not.toBeNull();
  });

  it('says offline as a badge, with the last read', () => {
    const body = draw({ status: status({ problem: 'offline', offline: true }) });
    expect(body).toContain('OFFLINE');
    expect(body).not.toContain('data-kind');
  });

  it("turns Read playlists off with the engine's reason while a read can't run", () => {
    const body = draw({ status: status({ problem: 'login_expired', problem_service: 'spotify' }) });
    expect(body).not.toContain('data-kind');
    expect(button(body)).toContain('aria-disabled="true"');
    expect(button(body)).toContain('title="Connect Spotify first."');
  });

  it('shows the read in progress, in the slot or only its Stop', () => {
    const slot = draw({ status: status({ reading: true }) });
    expect(slot).toContain('Reading playlists…');
    expect(slot).toContain('data-test="read-stop"');
    const inBody = draw({ status: status({ reading: true }), inBody: true });
    expect(inBody).not.toContain('Reading playlists…');
    expect(inBody).toContain('data-test="read-stop"');
  });

  it('draws a placeholder until the status is known', () => {
    expect(button(draw({ status: null }))).toBeNull();
  });

  it('turns Read playlists off while a sync of this window runs, beside a problem too', () => {
    dispatch({ type: 'JobStarted', job_id: 'job:00000001', kind: 'sync', track_id: null, batch_kind: null } as never);
    for (const s of [status(), status({ problem: 'config_invalid' })]) {
      expect(button(draw({ status: s }))).toContain('title="Not while a sync runs."');
    }
  });
});
