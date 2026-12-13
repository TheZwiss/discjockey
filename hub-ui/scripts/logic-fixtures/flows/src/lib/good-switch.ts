import { api } from './bridge/client';

export async function pick(x: number): Promise<void> {
  switch (x) {
    case 1:
      await api.save();
      break;
    case 2:
      await api.start();
      break;
    default:
      await api.stop();
  }
}
