import { api } from './bridge/client';

export function mount(): void {
  $effect(() => {
    void api.save();
    void api.start();
  });
}
