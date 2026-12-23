// "Read playlists" pressed by the person (the header slot): never silent. A read that was refused, or that failed
// without storing its problem, leaves nothing on screen to say so, so its words go into a toast. A stored problem is
// shown where the read status is, and a stopped read says "Stopped reading." there.
import { get } from 'svelte/store';
import { api, runJob } from './bridge/client';
import { hub, refreshHub } from './stores/hub';
import { toasts } from './stores/toasts';

export async function readPlaylists(): Promise<void> {
  const read = await runJob(api.refresh(), { success: false, quiet: true });
  if (read.ok || read.kind === 'stopped') return;
  await refreshHub();   // the read status as it is after this read
  if (get(hub).read_status?.problem !== read.kind) toasts.problem(read);
}
