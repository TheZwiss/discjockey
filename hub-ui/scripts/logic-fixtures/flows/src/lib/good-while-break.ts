import { api } from './bridge/client';

export async function once(): Promise<void> {
  while (true) {
    await api.save();
    break;
  }
}
