import { api } from './bridge/client';

export const store: { save(): Promise<unknown> } = {
  save: () => api.save(),
};
