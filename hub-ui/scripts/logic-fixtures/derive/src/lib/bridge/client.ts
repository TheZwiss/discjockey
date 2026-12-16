// The bridge client stand-in: `api` is the one object whose methods are the engine's calls.
export const api = {
  async save(id: string, x?: unknown): Promise<void> {
    void id;
    void x;
  },
};
