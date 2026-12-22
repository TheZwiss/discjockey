import { describe, expect, it } from 'vitest';
import { createFakeBridge } from '$lib/bridge/fake/bridge';

describe('scenario tools-check-fails', () => {
  // the engine cannot fail the programs check (its row and the check are the same scan): only the bridge can, so the
  // panel shows the failure while the Programs row, from the setup status, says what that read found
  it('fails the programs check while the Programs row still says all there', async () => {
    const f = createFakeBridge('settings:tools-check-fails');
    expect(await f.setup_check_tools()).toMatchObject({ ok: false, kind: 'failed' });
    const status = await f.setup_status();
    expect(status.ok && status.rows.find((r) => r.id === 'programs')).toMatchObject({ tone: 'good', line_text: 'all there' });
  });
});
