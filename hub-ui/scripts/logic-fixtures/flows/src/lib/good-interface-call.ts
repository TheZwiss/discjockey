import { api } from './bridge/client';

export interface Source {
  stop(): Promise<void>;
}
export async function finish(source: Source): Promise<void> {
  await source.stop();
  await api.save();
}
