import { api } from './bridge/client';

export function mount(): void {
  document.addEventListener('keydown', () => void api.save());
}
