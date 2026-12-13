import { api } from './bridge/client';

export function chain(): Promise<unknown> {
  return api.peek().then(() => api.save(), () => api.start());
}
