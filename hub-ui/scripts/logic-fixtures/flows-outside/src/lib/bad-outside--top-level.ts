import { api } from './bridge/client';

// not in any function: no action runs it and there is no count to allow, so the run fails it (a handler or an effect holds it)
export const boot = api.save();
