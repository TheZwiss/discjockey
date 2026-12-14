#!/usr/bin/env node
// The logic checker (issue 39 phase 5): rules over one TypeScript program of hub-ui/src (scripts/logic/program.mjs),
// `.svelte` files read as svelte2tsx's TSX, positions mapped back to the .svelte source. Rules are registered in RULES
// below (`derive`, `flows`); a run lists what fails, and `--dump` prints what the walker sees without judging it.
//
//   node scripts/logic.mjs                       every rule, every in-scope file
//   node scripts/logic.mjs --only derive         one rule
//   node scripts/logic.mjs --file src/pages/limits/Page.svelte   one file (a path relative to the cwd, or absolute)
//   node scripts/logic.mjs --json                the result as JSON
//   node scripts/logic.mjs --dump [<path>…]      the payload reads and view roots of the named files (default: every
//                                                in-scope file); add --json for the same as JSON; runs no rule
//   node scripts/logic.mjs --help
//
// Exit codes: 0 nothing failing; 1 a rule failed; 2 a usage error or a LogicError of the program (never a stack
// trace for those two), or a bug in the checker itself (`logic: internal error` and its stack).
import { relative, resolve, sep } from 'node:path';
import { pathToFileURL } from 'node:url';
import { HUB_UI, LogicError, loadProgram } from './logic/program.mjs';
import { dumpFiles } from './logic/dump.mjs';
import { deriveRule } from './logic/derive.mjs';
import { flowsRule } from './logic/flows.mjs';

/** name → `(logic, { file, json }) → { failing: number, lines: string[], json: object }`. */
export const RULES = new Map([['derive', deriveRule], ['flows', flowsRule]]);

const USAGE = `usage: node scripts/logic.mjs [--only <rule>] [--file <path>] [--json]
       node scripts/logic.mjs --dump [<path>…] [--json]
       node scripts/logic.mjs --help`;

class UsageError extends Error {}

/** @param {string[]} argv */
export function parseArgs(argv) {
  const a = { only: null, file: null, json: false, dump: null, help: false };
  const paths = [];
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--only') a.only = argv[++i] ?? usage('--only needs a rule name');
    else if (k === '--file') a.file = argv[++i] ?? usage('--file needs a path');
    else if (k === '--json') a.json = true;
    else if (k === '--help' || k === '-h') a.help = true;
    else if (k === '--dump') a.dump = paths;
    else if (k.startsWith('-')) usage(`unknown argument ${k}`);
    else paths.push(k);
  }
  if (paths.length && !a.dump) usage(`unexpected argument ${paths[0]} (paths belong to --dump; a rule run takes --file)`);
  if (a.dump && (a.only || a.file)) usage('--dump runs no rule: it takes paths, not --only or --file');
  return a;
}

function usage(message) {
  throw new UsageError(message);
}

/** A path argument (relative to the cwd, or absolute) as the program's root-relative `/` path; it must be in the program. */
function programPath(logic, arg) {
  const rel = relative(logic.root, resolve(process.cwd(), arg)).split(sep).join('/');
  if (!logic.file(rel)) usage(`${arg} is not a file of the program (the .ts and .svelte files under hub-ui/src)`);
  return rel;
}

/**
 * @param {string[]} argv
 * @param {(s: string) => void} [out] where the text goes
 * @param {{ root?: string }} [options] the app to check (the tests use a fixture app); the allow file is the root's
 * @returns {Promise<number>} the exit code
 */
export async function run(argv, out = (s) => process.stdout.write(s), { root = HUB_UI } = {}) {
  const args = parseArgs(argv);
  if (args.help) {
    out(`${USAGE}\n`);
    return 0;
  }
  if (args.only && !RULES.has(args.only)) usage(`unknown rule ${args.only} (rules: ${[...RULES.keys()].join(', ')})`);

  const t0 = performance.now();
  const logic = loadProgram({ root });
  const ms = performance.now() - t0;

  if (args.dump) {
    const { text, json } = dumpFiles(logic, args.dump.map((p) => programPath(logic, p)), { ms });
    out(args.json ? `${JSON.stringify(json, null, 2)}\n` : text);
    return 0;
  }

  const file = args.file ? programPath(logic, args.file) : null;
  const names = args.only ? [args.only] : [...RULES.keys()];
  let failing = 0;
  const json = {};
  const printed = new Set();   // an allow problem of the whole file is every rule's: print it once (each rule still counts it)
  for (const name of names) {
    const r = RULES.get(name)(logic, { file, json: args.json });
    failing += r.failing;
    json[name] = r.json;
    if (!args.json) for (const line of r.lines) if (!printed.has(line)) { printed.add(line); out(`${line}\n`); }
  }
  if (args.json) out(`${JSON.stringify(json, null, 2)}\n`);
  return failing > 0 ? 1 : 0;
}

/** The CLI: errors become exit codes and one line, never a stack trace for a usage error or a LogicError. */
export async function main(argv) {
  try {
    return await run(argv);
  } catch (err) {
    if (err instanceof UsageError) {
      process.stderr.write(`logic: ${err.message}\n${USAGE}\n`);
    } else if (err instanceof LogicError) {
      process.stderr.write(`logic: ${err.message}\n`);
    } else {
      process.stderr.write(`logic: internal error\n${err instanceof Error ? err.stack : err}\n`);
    }
    return 2;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2));
}
