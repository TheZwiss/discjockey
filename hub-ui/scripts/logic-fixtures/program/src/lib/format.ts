import type { Row } from './bridge/types';

export const shout = (r: Row): string => r.name.toUpperCase();
