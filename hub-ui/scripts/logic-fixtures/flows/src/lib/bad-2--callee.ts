import { saveOnce, startOnce } from './part-helpers';

export async function twice(): Promise<void> {
  await saveOnce();
  await startOnce();
}
