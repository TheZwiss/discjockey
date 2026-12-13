import { api } from './bridge/client';

export function boot(): void {
  void (async () => {
    await api.save();
    await api.start();
  })();
}
