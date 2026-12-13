import { api } from './bridge/client';

export async function until(queue: number[]): Promise<void> {
  while (queue.length) {
    queue.pop();
    await api.save();
  }
}
