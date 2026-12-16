import { api } from './bridge/client';

const table = { a: () => api.save(), b: () => api.start() };

// a dispatch table cannot be followed: the call counts 0 and is listed as unresolved
export async function dispatch(k: 'a' | 'b'): Promise<void> {
  table[k]();
  await api.stop();
}
