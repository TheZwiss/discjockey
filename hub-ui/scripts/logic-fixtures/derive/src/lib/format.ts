// The formatting helpers stand-in: what a payload value may pass through on its way to the screen is text.
export function duration(n: number | null): string {
  return n === null ? '' : `${n} s`;
}
export function plural(n: number, one: string): string {
  return n === 1 ? one : `${one}s`;
}
export function parts(n: number): { value: string; unit: string } {
  return { value: String(n), unit: 's' };
}
/** Decides rather than formats: a number. */
export function hashOf(s: string): number {
  return s.length;
}
/** Decides rather than formats: a tone. */
export function toneOf(s: string): 'good' | 'bad' {
  return s ? 'good' : 'bad';
}
