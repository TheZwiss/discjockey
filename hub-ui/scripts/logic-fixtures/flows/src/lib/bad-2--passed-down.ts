import { api } from './bridge/client';

async function run(start: () => Promise<unknown>): Promise<void> {
  await start();
}

export async function caller(): Promise<void> {
  await run(() => api.save());
  await api.start();
}
