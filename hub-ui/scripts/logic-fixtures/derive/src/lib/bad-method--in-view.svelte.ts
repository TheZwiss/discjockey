import { view } from '$lib/view';
import { PAGE } from './part-data';

export class Pick {
  rows = $state(view(PAGE.rows.filter((x) => x.off), 'selection'));
}
