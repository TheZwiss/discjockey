import { view as mark } from '$lib/view';
import type { Row } from './bridge/types';

// `view` imported under another name still makes view state; the selection compare is allowed
export class Picker {
  sel = $state(mark<string | null>(null, 'selection'));
  pick(r: Row) {
    this.sel = r.id;
  }
  picked(r: Row) {
    return this.sel === r.id;
  }
}
