import { api } from './bridge/client';

export const pick = (x: boolean) => (x ? api.save() : api.start());
