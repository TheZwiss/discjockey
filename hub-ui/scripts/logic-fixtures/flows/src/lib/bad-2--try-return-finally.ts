import { api } from './bridge/client';

// the try block returns, and the finally still runs after it: two writes on that path
export async function saveThenStart(): Promise<unknown> {
  try {
    return await api.save();
  } finally {
    await api.start();
  }
}
