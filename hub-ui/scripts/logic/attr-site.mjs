// A tone, badge or dim judged at the site that wrote it (issue 39 phase 5, group G; the attribute half of rule
// `rendered`, run per shot before `trace`). `trace` can only ask whether a shown `data-tone="warn"` is a scalar of the
// payload; but the 12 tones are all written as literals somewhere, so "the word exists in the source" would accept a
// tone the window CHOSE (`ok ? 'good' : 'problem'`). What tells a fixed tone from a chosen one is the SITE that
// decided it, and Svelte's dev build names that site for every element: `el.__svelte_meta` (see `collectInPage`'s
// `sites`). `fixedText().attrSites.meaning` says what each site writes (static, through, expr).
//
//     resolveAttrs(attrs, meaning, root) → { problems, rest, unknown, bySite }
//       attrs    { name: 'tone' | 'badge' | 'dim', value, item, where, sites: string[] }[]   collectInPage's attrs;
//                sites = [ownKey, ...componentEntries], ownKey `<file>:<line>:<col>` (the element), each entry
//                `<Tag>@<file>:<line>:<col>` (a component tag of the render stack, nearest first); [] without meta
//       root     the checkout's hub-ui folder (absolute, no trailing slash) or none: Svelte names a file relative to the
//                dev server's folder, or absolute when that is another one; every site under `root` is read as the
//                `hub-ui/`-relative path fixedText keys by (a site outside it stays as given and finds no record)
//       meaning  fixedText's attrSites.meaning: key → attribute name as written → { kind: 'static', value } |
//                { kind: 'through' } | { kind: 'expr' }
//       problems { kind: 'attr', where, name, value, detail, site: true }[]   static sites that say another value
//       rest     the attrs this pass leaves to `trace`'s payload check (expr sites, no site, no record, no tag found)
//       unknown  keys (unique) where a record was expected and none exists: for the caller's checker-miss test
//       bySite   how many attrs were judged by a static site (equal or not)
//
// The rule: a value is decided by the nearest site, going up from the element, that does not merely pass it on.
//   - the own element's record `meaning[ownKey]['data-<name>']`: `static` → equal passes, different is a problem;
//     `expr` → rest; `through` → the file's own value came from the tag that instantiated the file: the next component
//     entry (searching on from the last one used) whose tag is the file's name (`Badge` for `Badge.svelte`) and
//     whose own record, `data-<name>` first (a caller's own `data-tone` wins, as in Surface) then `<name>`
//     (`off` for a dim: ListRow's name for it), is judged the same way; its file is then the current file.
//   - no record at a key (the element or a tag writes none of the names) → rest, and the key goes to `unknown`.
// The search goes by tag name, not by position: the stack is the render stack, not the lexical one, so a snippet
// rendered inside a frame puts tags of other files between a tag and the tag that instantiated its file.
//
// Known limits: a tag compiled without its stack entry (CSS custom props, `<X --w="1px">`) or a component imported
// under another name than its file is not found by name. The value then goes to the payload check, or the search
// ends at an outer tag of the same name (a false pass needs that outer tag's static value to equal the shown one;
// no such tag exists in the tree today).
//
// `resolveAttrs` is injected into the page alone (`page.evaluate`, `rebuild(f)` in the test): one self-contained
// function, every helper inside its body, no import and no module-level name.

export function resolveAttrs(attrs, meaning, root) {
  const problems = [];
  const rest = [];
  const unknown = [];
  let bySite = 0;
  const fileOf = (key) => key.replace(/:\d+:\d+$/, '');
  const base = (file) => file.slice(file.lastIndexOf('/') + 1).replace(/\.svelte$/, '');
  // `<file>:<line>:<col>` or `<Tag>@<file>:<line>:<col>` (a tag has no '/'): the file made `root`-relative
  const relative = (site) => {
    if (!root) return site;
    const [, tag = '', key] = /^([^/@]+@)?(.*)$/s.exec(site);
    return key.startsWith(`${root}/`) ? tag + key.slice(root.length + 1) : site;
  };

  for (const attr of attrs) {
    const { name } = attr;
    const sites = (attr.sites ?? []).map(relative);
    if (!sites.length) { rest.push(attr); continue; }
    const entries = sites.slice(1).map((s) => {
      const at = s.indexOf('@');
      return { tag: s.slice(0, at), key: s.slice(at + 1) };
    });
    let key = sites[0];
    let cursor = 0;
    let own = true;
    for (;;) {
      // a tag's own prop is `<name>`; ListRow calls its dim `off`
      const rec = meaning[key]?.[`data-${name}`] ?? (own ? undefined : meaning[key]?.[name] ?? (name === 'dim' ? meaning[key]?.off : undefined));
      if (!rec) { rest.push(attr); if (!unknown.includes(key)) unknown.push(key); break; }
      if (rec.kind === 'static') {
        bySite++;
        if (rec.value !== String(attr.value)) {
          const at = key.match(/^(.*):(\d+):\d+$/);
          problems.push({
            kind: 'attr', where: attr.where, name, value: attr.value, site: true,
            detail: `data-${name}="${attr.value}", but its site ${at[1]}:${at[2]} writes "${rec.value}"`,
          });
        }
        break;
      }
      if (rec.kind === 'expr') { rest.push(attr); break; }
      // through: the tag that instantiated this file
      const wanted = base(fileOf(key));
      let next = -1;
      for (let i = cursor; i < entries.length; i++) if (entries[i].tag === wanted) { next = i; break; }
      if (next < 0) { rest.push(attr); break; }
      key = entries[next].key;
      cursor = next + 1;
      own = false;
    }
  }
  return { problems, rest, unknown, bySite };
}
