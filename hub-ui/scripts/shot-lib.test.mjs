// The shot clock is in effect: a context from newShotContext shows FIXED_NOW in SHOT_TIME_ZONE, with timers running.
// Pinned here so an upgrade of Playwright or WebKit that stops honouring the clock or the zone fails loudly.
import { webkit } from 'playwright';
import { describe, expect, it } from 'vitest';
import { FIXED_NOW, newShotContext } from './shot-lib.mjs';

describe('newShotContext', () => {
  it('fixes the wall time and the zone while timers keep running', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const page = await ctx.newPage();
      await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: '<!doctype html><p>x</p>' }));
      await page.goto('http://shot.test/');
      const seen = await page.evaluate(async () => {
        const before = Date.now();
        await new Promise((resolve) => setTimeout(resolve, 100));
        const d = new Date();
        return {
          iso: d.toISOString(), offset: d.getTimezoneOffset(), hours: d.getHours(), before, after: Date.now(),
          zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        };
      });
      console.log(`shot zone: ${seen.zone}`);
      expect(seen.iso).toBe(new Date(FIXED_NOW).toISOString());
      expect(seen.offset).toBe(0);
      expect(seen.hours).toBe(10);
      expect(seen.after).toBe(seen.before);
    } finally {
      await browser.close();
    }
  }, 60_000);
});
