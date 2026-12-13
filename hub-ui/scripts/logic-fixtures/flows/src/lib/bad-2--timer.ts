import { api } from './bridge/client';

export function later(): void {
  setTimeout(async () => {
    await api.save();
    await api.start();
  }, 10);
}
