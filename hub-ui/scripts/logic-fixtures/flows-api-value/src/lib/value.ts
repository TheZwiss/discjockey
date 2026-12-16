import { api } from './bridge/client';

const b = api;
export const peeked = () => b.peek();
