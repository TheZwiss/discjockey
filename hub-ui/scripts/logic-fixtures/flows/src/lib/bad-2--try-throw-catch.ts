import { api } from './bridge/client';

// the try block throws after its write, and the catch writes again: two writes on that path
export async function saveThenCatch(): Promise<void> {
  try {
    await api.save();
    throw new Error('x');
  } catch {
    await api.start();
  }
}
