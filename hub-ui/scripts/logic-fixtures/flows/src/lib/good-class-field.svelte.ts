import { api } from './bridge/client';

export class Flow {
  add = async (): Promise<void> => {
    await api.peek();
    await api.save();
  };
}
export const flow = new Flow();
