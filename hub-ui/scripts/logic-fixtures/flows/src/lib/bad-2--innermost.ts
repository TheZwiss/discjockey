import { api } from './bridge/client';

async function inner(): Promise<void> {
  await api.save();
  await api.start();
}

export async function outer(): Promise<void> {
  await inner();
  await api.peek();
}
