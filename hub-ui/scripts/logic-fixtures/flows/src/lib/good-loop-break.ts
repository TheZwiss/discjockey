import { api } from './bridge/client';

// the path that writes ends the loop: one write
export async function firstThenStop(xs: number[]): Promise<void> {
  for (const x of xs) {
    if (x > 0) {
      await api.save();
      break;
    }
  }
}
