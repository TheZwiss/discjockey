import { api } from './bridge/client';

const show = (): void => {};

export async function guardedShow(): Promise<void> {
  try {
    await api.save();
  } catch {
    show();
  }
}
