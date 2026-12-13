import { api } from './bridge/client';

export async function both(): Promise<boolean> {
  return (await api.save()).ok && (await api.start()).ok;
}
