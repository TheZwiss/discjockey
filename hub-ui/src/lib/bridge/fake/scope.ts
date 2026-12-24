// The Sync scope in the fake (issue 39 V2.5b): settings.json's `sync_scope`, as the engine words it (`HubApi.sync_scope`),
// and the switches of the browser column that change it (`views.collection_switch`, V6.7).
import type { CollectionSwitch, FolderRef, SyncScope } from '../types';
import { playlistRef, type FakeState } from './data';

export const SCOPE_KIND_LABELS = { retry: 'Not found last time', weekly: 'Weekly checks' } as const;
export const SCOPE_KIND_ITEMS = ['kind:retry', 'kind:weekly'];
/** `playlist:<ref>` or `folder:<path>`, with something after the colon (what the engine's `is_scope_target` accepts). */
export const isScopeTarget = (i: string): boolean => /^(playlist|folder):./.test(i);

/** A target by its name: a playlist by its line's folder, a folder by the last part of its path; one nothing has any
 *  more by the target itself (a folder on a drive that is away comes back). */
function nameOf(s: FakeState, target: string): string {
  if (target.startsWith('playlist:')) {
    return s.playlists.find((p) => `playlist:${playlistRef(p.link)}` === target)?.folder ?? target;
  }
  return target.slice('folder:'.length).replace(/\/+$/, '').split('/').pop() || target;
}

const SWITCH_TIPS = {
  off_on_playlists: (name: string) => `${name} · switched off on the Playlists page`,
  follows: (name: string, by: string) => `${name} · hidden, so it goes with ${by}`,
  under: (name: string, by: string) => `${name} · left out with ${by} · switch ${by} on first`,
  off: (name: string) => `${name} · left out of the sync`,
  on: (name: string) => `${name} · in the sync`,
  empty: (name: string) => `${name} · nothing to sync`,
  locked_on: (name: string) => `${name} · in this sync · switch it once the sync ends`,
  locked_off: (name: string) => `${name} · left out of this sync · switch it once the sync ends`,
} as const;
/** `words.switch_tip` */
export const switchTip = (name: string, state: keyof typeof SWITCH_TIPS, by = ''): string => SWITCH_TIPS[state](name, by);
/** `words.switch_count_tip` */
export const switchCountTip = (name: string, tracks: number): string =>
  `${name} · ${tracks === 1 ? '1 track' : `${tracks.toLocaleString('en-US')} tracks`} to sync`;

/** `views.collection_switch`: the Sync switch of one playlist or folder. */
export function collectionSwitch(target: string, name: string, around: readonly FolderRef[], hidden: boolean,
  enabled: boolean, off: readonly string[], read = false): CollectionSwitch {
  const say = (on: boolean, can: boolean, state: keyof typeof SWITCH_TIPS, by = '', held = true,
    dim = false): CollectionSwitch => ({
    on, can, dim, dim_text: dim ? 'switched off' : null, tip_text: switchTip(name, state, by),
    empty_tip_text: held && on ? switchTip(name, 'empty') : null,
    locked_tip_text: held ? switchTip(name, on ? 'locked_on' : 'locked_off') : null,
  });
  if (!(enabled || read)) return say(false, false, 'off_on_playlists', '', false, true);
  const offAround = around.find((f) => off.includes(f.target));
  if (hidden) return say(!offAround, false, 'follows', around[around.length - 1].name, false);
  if (offAround) return say(false, false, 'under', offAround.name);
  const on = !off.includes(target);
  return say(on, true, on ? 'on' : 'off');
}

export function scopeOf(s: FakeState): SyncScope {
  return {
    off: s.scope.off.map((target) => ({ target, name: nameOf(s, target) })),
    weekly_off: s.scope.weekly_off.map((kind) => ({ kind, label: SCOPE_KIND_LABELS[kind] })),
  };
}
