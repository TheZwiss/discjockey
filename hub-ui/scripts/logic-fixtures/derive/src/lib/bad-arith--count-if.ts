import type { Row } from './bridge/types';

export class Tally {
  n = 0;
  note(r: Row) {
    if (r.on) this.n += 5;
  }
}
