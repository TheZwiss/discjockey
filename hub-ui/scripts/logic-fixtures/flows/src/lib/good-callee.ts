import { saveOnce } from './part-helpers';

export async function once(): Promise<void> {
  await saveOnce();
}
