import { api } from './bridge/client';

export async function once(): Promise<void> {
  do {
    await api.save();
  } while (false);
}
