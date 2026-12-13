import { api } from './bridge/client';

// not in any function: no action runs it, so it is no finding (the run lists it as `outside`)
export const boot = api.save();
