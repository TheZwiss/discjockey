import type { Row } from './bridge/types';
import { part } from './part-store';

export class Holder {
  data: Row | null = null;
  name = '';
  take(r: Row) {
    this.data = r;
    part.set(r.name);
    this.name = r.name;
    let x = '';
    x = r.name;
    return x;
  }
}
