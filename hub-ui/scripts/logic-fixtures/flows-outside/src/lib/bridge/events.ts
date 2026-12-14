export function onEvent(fn: (e: { type: string }) => void): () => void {
  return () => fn({ type: 'x' });
}
