import { api } from './bridge/client';

export class Flow {
  async go(): Promise<void> {
    await this.#a();
    await this.#b();
  }
  async #a(): Promise<void> { await api.save(); }
  async #b(): Promise<void> { await api.start(); }
}
