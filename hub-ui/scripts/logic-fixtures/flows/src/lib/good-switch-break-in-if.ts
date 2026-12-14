import { api } from './bridge/client';

// a `break` that is not the clause's last statement still ends the clause
export async function pick(x: number, y: boolean): Promise<void> {
  switch (x) {
    case 1:
      if (y) {
        await api.save();
        break;
      }
      break;
    case 2:
      await api.start();
      break;
  }
}
