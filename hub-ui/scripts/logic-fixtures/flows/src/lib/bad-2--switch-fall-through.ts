import { api } from './bridge/client';

export async function pick(x: number): Promise<void> {
  switch (x) {
    case 1:
      await api.save();
    case 2:
      await api.start();
      break;
  }
}
