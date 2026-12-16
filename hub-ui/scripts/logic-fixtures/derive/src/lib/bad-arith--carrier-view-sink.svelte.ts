import { view } from '$lib/view';
import type { Row } from './bridge/types';

// a payload copy put into view state is still payload where it is read (view.ts's header)
export class Width {
  w = $state(view(0, 'width'));
  put(r: Row) {
    this.w = r.n;
    return this.w * 2;
  }
}
