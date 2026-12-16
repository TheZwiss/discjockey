import { api } from './bridge/client';
import { onEvent } from './bridge/events';

export const off = onEvent(() => void api.save());
