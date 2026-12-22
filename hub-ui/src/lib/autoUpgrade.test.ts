import { describe, expect, it } from 'vitest';
import { AUTO_UPGRADE_LABEL, AUTO_UPGRADE_SETUP_SUB, AUTO_UPGRADE_SUB, AUTO_UPGRADE_TIP,
  shownAutoUpgrade } from './autoUpgrade';

describe('the Auto-upgrade switch', () => {
  it('shows the value being saved until the job ends', () => {
    expect(shownAutoUpgrade(true, null)).toBe(true);
    expect(shownAutoUpgrade(true, false)).toBe(false);
    expect(shownAutoUpgrade(false, true)).toBe(true);
  });
  it('keeps the words of plan §3 and design §8, rekordbox lowercase', () => {
    expect(AUTO_UPGRADE_LABEL).toBe('Upgrade automatically when I sync');
    for (const w of [AUTO_UPGRADE_SUB, AUTO_UPGRADE_SETUP_SUB, AUTO_UPGRADE_TIP]) expect(w).not.toMatch(/Rekordbox/);
    expect(AUTO_UPGRADE_SETUP_SUB).toContain('Superseded/');
  });
});
