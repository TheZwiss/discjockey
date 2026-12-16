import type { Page, Res, Row } from './bridge/types';
import { view } from '$lib/view';

export class Flow {
  sel = $state(view<Row | null>(null, 'selection'));
  data = $state.raw<Page | null>(null);

  constructor(first: Row | null) {
    this.sel = first;
  }

  #keepOne(r: Row): string {
    return r.name;
  }

  names(): string[] {
    return this.data ? this.data.rows.map((r) => this.#keepOne(r)) : [];
  }

  get title(): string {
    return this.data?.title ?? '';
  }

  firstName(res: Res<Page>): string {
    if (res.ok) return res.rows[0].name;
    return '';
  }

  misplaced = $derived(view(this.sel, 'hover'));
}
