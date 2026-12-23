// One shard of the schema sweep (schemaSweep.ts): vitest runs the shards side by side.
import { sweepShard } from './schemaSweep';

sweepShard(4);
