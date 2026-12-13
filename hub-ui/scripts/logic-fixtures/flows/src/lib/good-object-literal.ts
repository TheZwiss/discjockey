import { api } from './bridge/client';

export const actions = {
  a: () => api.save(),
  b: () => api.start(),
};
