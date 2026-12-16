// Written only by the fake-mode mount plugin (scripts/logic/mount-plugin.mjs): every screen component calls this when
// it mounts. Read by scripts/rules.mjs after each shot (the `mounted` rule). Lives in lib/dev, so it records nothing
// of its own.
declare global {
  interface Window { __mounted?: Set<string> }
}

export function __mounted(path: string): void {
  (window.__mounted ??= new Set()).add(path);
}
