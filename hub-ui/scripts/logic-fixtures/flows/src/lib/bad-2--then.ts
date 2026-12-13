import { api } from './bridge/client';

export function chain(): Promise<unknown> {
  return api.save().then(() => api.start());
}
