import { view } from '$lib/view';
export class Selection {
  open = $state(view(false, 'open_panel'));
  sel = $state.raw(view<{ name: string } | null>(null, 'selection'));
  count = $state(0);
}
