// Tests only: every case of tests/fixtures/parity/*.json (see parity.ts), the one loader of both runners.
export type ParityCase = { id: string; fn: string; args: unknown[]; expect: unknown };

const files = import.meta.glob('../../../../../tests/fixtures/parity/*.json', { eager: true, import: 'default' }) as
  Record<string, { cases: ParityCase[] }>;
export const CASES: ParityCase[] = Object.values(files).flatMap((f) => f.cases);
