import { api } from './bridge/client';

export async function save(): Promise<void> {
  await api.save();
  setTimeout(() => void api.start(), 10);
}
