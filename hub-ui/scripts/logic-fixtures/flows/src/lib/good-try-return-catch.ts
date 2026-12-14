import { api } from './bridge/client';

export async function saveOrNull(): Promise<unknown> {
  try {
    return await api.save();
  } catch {
    return null;
  }
}
