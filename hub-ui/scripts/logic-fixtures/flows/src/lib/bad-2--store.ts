import { writable } from 'svelte/store';
import { api } from './bridge/client';

export const state = writable(0, () => {
  void api.save();
  void api.start();
});
