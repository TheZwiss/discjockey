import { api } from './bridge/client';

// a labelled `break` is not followed: the write counts as going round again
export async function search(xs: number[][]): Promise<void> {
  outer: for (const row of xs) {
    for (const x of row) {
      if (x > 0) {
        await api.save();
        break outer;
      }
    }
  }
}
