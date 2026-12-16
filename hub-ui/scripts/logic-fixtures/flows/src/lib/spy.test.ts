// A test spies on the bridge: out of scope, and exempt from the check that `api` is only called.
import { api } from './bridge/client';

export const spied = api;
