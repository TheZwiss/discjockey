// stand-in for the real format helpers: two functions and constants
export const OFFLINE_WORDS = 'Offline: connect the drive';
export const TIMES = { zero: `no time` };
export function plural(n: number, one: string, many = `${one}s`): string {
  return n === 1 ? one : many;
}
export const artistTitle = (artist: string | null, title: string | null): string => `${artist} - ${title}`;
