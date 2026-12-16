import { api } from './bridge/client';

export async function checkAgain(x: boolean): Promise<void> {
  if (x) {
    await api.save();
    return;
  }
  await api.start();
}
