// The bridge client stand-in: `api` is the one object whose methods are the engine's calls. `peek` reads; `save`,
// `start` and `stop` write (contract.ts). They answer `{ ok }` so `(await api.save()).ok && …` type-checks.
import type { Done } from './types';

export const api = {
  async peek(): Promise<Done> { return { ok: true }; },
  async save(): Promise<Done> { return { ok: true }; },
  async start(): Promise<Done> { return { ok: true }; },
  async stop(): Promise<Done> { return { ok: true }; },
};
