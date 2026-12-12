import { view } from '$lib/view';
import { PAGE } from './part-data';

export class Panel {
  open = $state(view(PAGE.rows[0].state === 'a', 'open_panel'));
}
