import { api } from './bridge/client';

export class Flow {
  async start(): Promise<void> {
    const call = () => api.save();
    await this.#run(call);
    await api.start();
  }
  async #run(call: () => Promise<unknown>): Promise<void> {
    await call();
  }
}
