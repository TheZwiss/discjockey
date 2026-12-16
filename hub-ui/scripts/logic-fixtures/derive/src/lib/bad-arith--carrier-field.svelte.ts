import type { Row } from './bridge/types';

export class Usage {
  left = 0;
  take(r: Row) {
    this.left = r.limit;
  }
  get double() {
    return this.left * 2;
  }
}
