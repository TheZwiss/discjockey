// `logic.mjs --dump`: what the walker sees, in text and as JSON. Pure over a loaded Logic (program.mjs), so the tests
// run it on a fixture root. No rule runs here; this is the input rules classify, printed.
//
// Text, per file with reads or view roots (a named file always gets its block):
//   <path> (<kind>, in scope|out of scope)
//     view <line>:<col> <name> <reason|->
//     read <line>:<col> <at> <where> <chain>
// and one totals line at the end. `view` lines come first; `read` lines are by line, then column.

const CHAIN_MAX = 80;

/** A chain on one line, cut at CHAIN_MAX characters with an ellipsis. */
function shortChain(text) {
  const one = text.replace(/\s+/g, ' ').trim();
  return one.length > CHAIN_MAX ? `${one.slice(0, CHAIN_MAX)}…` : one;
}

/**
 * @param {ReturnType<import('./program.mjs').loadProgram>} logic
 * @param {string[]} paths root-relative paths of the files to dump; none: every in-scope file
 * @param {{ ms: number }} options how long loading took; the walk's own time is added to it for the totals
 * @returns {{ text: string, json: object }}
 */
export function dumpFiles(logic, paths, { ms }) {
  const t0 = performance.now();
  const named = paths.length > 0;
  const files = named
    ? paths.map((p) => logic.file(p) ?? (() => { throw new Error(`dumpFiles: ${p} is not in the program`); })())
    : logic.files.filter((f) => f.inScope);

  const totals = { files: files.length, reads: 0, scriptReads: 0, markupReads: 0, templateExpressions: 0, viewRoots: 0, ms: 0 };
  const blocks = [];
  const lines = [];
  for (const file of files) {
    const views = [...logic.viewRoots(file)].sort((a, b) => a.line - b.line || a.col - b.col)
      .map((v) => ({ line: v.line, col: v.col, name: v.name, reason: v.reason }));
    const reads = logic.reads(file).map((r) => ({ line: r.line, col: r.col, at: r.at, where: r.where, chain: shortChain(r.chain) }));
    totals.reads += reads.length;
    totals.scriptReads += reads.filter((r) => r.where === 'script').length;
    totals.markupReads += reads.filter((r) => r.where !== 'script').length;
    totals.templateExpressions += logic.templateExpressions(file).length;
    totals.viewRoots += views.length;
    if (!named && reads.length === 0 && views.length === 0) continue;
    blocks.push({ path: file.path, kind: file.kind, inScope: file.inScope, views, reads });
    lines.push(`${file.path} (${file.kind}, ${file.inScope ? 'in scope' : 'out of scope'})`);
    for (const v of views) lines.push(`  view ${v.line}:${v.col} ${v.name} ${v.reason ?? '-'}`);
    for (const r of reads) lines.push(`  read ${r.line}:${r.col} ${r.at} ${r.where} ${r.chain}`);
  }
  totals.ms = Math.round(ms + performance.now() - t0);
  lines.push(`dump: ${totals.files} files · ${totals.reads} payload reads (${totals.scriptReads} in scripts, ${totals.markupReads} in markup)`
    + ` · ${totals.templateExpressions} template expressions · ${totals.viewRoots} view roots · ${totals.ms} ms`);
  return { text: `${lines.join('\n')}\n`, json: { files: blocks, totals } };
}
