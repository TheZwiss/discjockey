import { api } from './bridge/client';
import { onEvent } from './bridge/events';

export const off = onEvent(async () => {
  await api.save();
  await api.start();
});
