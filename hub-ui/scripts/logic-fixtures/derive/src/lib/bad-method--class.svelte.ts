import type { Page } from './bridge/types';

export class Flow {
  pick(p: Page) {
    return p.rows.find((x) => x.off);
  }
}
