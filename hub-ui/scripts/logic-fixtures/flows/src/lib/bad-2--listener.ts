import { api } from './bridge/client';

export function mount(): void {
  document.addEventListener('keydown', async () => {
    await api.save();
    await api.start();
  });
}
