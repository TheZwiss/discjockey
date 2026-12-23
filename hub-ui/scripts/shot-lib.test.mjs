// The shot clock is in effect: a context from newShotContext shows FIXED_NOW in SHOT_TIME_ZONE, with timers running.
// Pinned here so an upgrade of Playwright or WebKit that stops honouring the clock or the zone fails loudly.
import { tmpdir } from 'node:os';
import { webkit } from 'playwright';
import { describe, expect, it } from 'vitest';
import { FIXED_NOW, collectText, newShotContext, recordedCalls, renderSize, resetShotClock, afterScrollEvents, runSteps, settle, trackScrolls, viteCacheDir, waitForFrozen } from './shot-lib.mjs';

describe('renderSize', () => {
  it('a shot with a width is taken at its own size, one with only a height at 1280 wide, the others at 1280 x 800', () => {
    expect(renderSize({ width: 900, height: 600 })).toEqual({ w: 900, h: 600 });
    expect(renderSize({ width: 900 })).toEqual({ w: 900, h: 800 });
    expect(renderSize({ height: 1500 })).toEqual({ w: 1280, h: 1500 });
    expect(renderSize({})).toEqual({ w: 1280, h: 800 });
  });
});

describe('viteCacheDir', () => {
  it('is one folder per checkout in the temp folder: stable for a checkout, different between two', () => {
    const a = viteCacheDir('/work/one/hub-ui');
    expect(viteCacheDir('/work/one/hub-ui')).toBe(a);
    expect(viteCacheDir('/work/two/hub-ui')).not.toBe(a);
    expect(a).toMatch(/discjockey-vite-[0-9a-f]{12}$/);
    expect(a.startsWith(tmpdir())).toBe(true);
  });
});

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

describe('afterScrollEvents', () => {
  const tall = '<!doctype html><body style="margin:0"><div style="height:5000px"></div><div id="box" style="position:fixed;top:0;width:100px;height:100px;overflow:auto"><div style="height:900px"></div></div>'
    + '<script>window.seen = []; addEventListener("scroll", (e) => seen.push(e.target === document ? "document" : e.target.id), true)</script>';
  async function open(browser) {
    const ctx = await newShotContext(browser);
    const page = await ctx.newPage();
    await page.addInitScript(trackScrolls);
    await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: tall }));
    await page.goto('http://shot.test/');
    return page;
  }

  it('returns only after the scroll event of every scroller the step moved has been delivered', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser);
      await afterScrollEvents(page, () => page.evaluate(() => { window.scrollTo(0, 1000); document.getElementById('box').scrollTop = 300; }));
      const seen = await page.evaluate(() => window.seen);
      expect(seen).toContain('document');
      expect(seen).toContain('box');
    } finally {
      await browser.close();
    }
  }, 60_000);

  it('does not wait for a scroller the step left where it was', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser);
      const t0 = Date.now();
      await afterScrollEvents(page, () => page.evaluate(() => 1));
      expect(Date.now() - t0).toBeLessThan(1500);
    } finally {
      await browser.close();
    }
  }, 60_000);

  it('runSteps puts the scroll event of an eval step before the next step', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser);
      await runSteps(page, [{ eval: 'window.scrollTo(0, 1000)' }]);
      expect(await page.evaluate(() => window.seen)).toContain('document');
    } finally {
      await browser.close();
    }
  }, 60_000);

  it('waits for a scroll the page set on its own', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser);
      // set from the page's own code: noted as expected at once (the event can't have come yet), gone once heard
      expect(await page.evaluate(() => { document.getElementById('box').scrollTop = 200; return window.__scrolls.pending.size; })).toBe(1);
      await page.evaluate(() => window.__scrolls.idle());
      expect(await page.evaluate(() => ({ pending: window.__scrolls.pending.size, heard: window.seen.includes('box') }))).toEqual({ pending: 0, heard: true });
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('the reveal step', () => {
  // a scroller whose height shrinks from 300 to 100 px over 600 ms (the foot growing under a page) with its last row
  // scrolled into view at the start, while it is still tall: the row ends up below the scroller's final bottom edge
  const html = '<!doctype html><body style="margin:0"><div id="box" style="height:300px;overflow:auto"><div style="height:700px"></div>'
    + '<div id="row" style="height:40px">row</div></div><script>'
    + 'const box = document.getElementById("box"); box.animate([{ height: "300px" }, { height: "100px" }], { duration: 600, fill: "forwards" });'
    + 'document.getElementById("row").scrollIntoView({ block: "nearest" })</script>';

  it('scrolls the element into view once the running animations have finished', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const page = await ctx.newPage();
      await page.addInitScript(trackScrolls);
      await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: html }));
      await page.goto('http://shot.test/');
      const seen = () => page.evaluate(() => {
        const box = document.getElementById('box').getBoundingClientRect();
        const row = document.getElementById('row').getBoundingClientRect();
        return { boxH: box.height, hidden: row.bottom - box.bottom };
      });
      // the reveal is a step that has to wait: started at once, it finds the animation running
      const step = runSteps(page, [{ reveal: '#row' }]);
      await page.waitForFunction(() => document.getElementById('box').getBoundingClientRect().height === 100);
      await step;
      expect(await seen()).toEqual({ boxH: 100, hidden: 0 });
      // without the step the page's own, early reveal leaves the row under the new bottom edge
      const early = await ctx.newPage();
      await early.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: html }));
      await early.goto('http://shot.test/');
      await early.waitForFunction(() => document.getElementById('box').getBoundingClientRect().height === 100);
      expect((await early.evaluate(() => document.getElementById('row').getBoundingClientRect().bottom - 100))).toBeGreaterThan(0);
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('freezePlaybackPosition', () => {
  // two seconds of silence as a WAV (8 kHz, 8 bit, mono)
  const wav = (() => {
    const n = 16000, b = Buffer.alloc(44 + n, 128);
    b.write('RIFF', 0); b.writeUInt32LE(36 + n, 4); b.write('WAVEfmt ', 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20);
    b.writeUInt16LE(1, 22); b.writeUInt32LE(8000, 24); b.writeUInt32LE(8000, 28); b.writeUInt16LE(1, 32); b.writeUInt16LE(8, 34);
    b.write('data', 36); b.writeUInt32LE(n, 40);
    return `data:audio/wav;base64,${b.toString('base64')}`;
  })();

  it('keeps a playing element at the position it started at while the real audio runs', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const page = await ctx.newPage();
      await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: '<!doctype html><audio id="a"></audio>' }));
      await page.goto('http://shot.test/');
      const r = await page.evaluate(async (src) => {
        const a = document.getElementById('a');
        a.src = src;
        await new Promise((res) => a.addEventListener('canplay', res, { once: true }));
        a.currentTime = 0.5;
        await a.play();
        await new Promise((res) => setTimeout(res, 600));
        return { reported: a.currentTime, playing: !a.paused };
      }, wav);
      expect(r.playing).toBe(true);
      expect(r.reported).toBe(0.5);
      // the player's order: pause, a new src, play; the src's `emptied` comes after the play() call
      const second = await page.evaluate(async (src) => {
        const a = document.getElementById('a');
        a.pause();
        a.src = src + '#again';
        a.play();
        await new Promise((res) => setTimeout(res, 600));
        return { reported: a.currentTime, playing: !a.paused };
      }, wav);
      expect(second.playing).toBe(true);
      expect(second.reported).toBe(0);
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('freezeAudioClock', () => {
  it('reads 0 on a context while the page clock stands still, and counts with the page clock', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const page = await ctx.newPage();
      await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: '<!doctype html><p>x</p>' }));
      await page.goto('http://shot.test/');
      const first = await page.evaluate(async () => {
        const c = new AudioContext();
        const at = c.currentTime;
        await c.resume().catch(() => undefined);
        await new Promise((res) => setTimeout(res, 500));
        return { at, later: c.currentTime };
      });
      expect(first).toEqual({ at: 0, later: 0 });
      await page.evaluate(() => { window.c2 = new AudioContext(); return window.c2.currentTime; });
      await runSteps(page, [{ advance: 1500 }]);
      expect(await page.evaluate(() => window.c2.currentTime)).toBe(1.5);
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('the advance step', () => {
  it('moves the fixed page time forward by exactly that much, and the next shot starts at FIXED_NOW again', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const page = await ctx.newPage();
      await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: '<!doctype html><p>x</p>' }));
      await page.goto('http://shot.test/');
      await runSteps(page, [{ advance: 1200 }, { advance: 300 }]);
      expect(await page.evaluate(() => Date.now())).toBe(new Date(FIXED_NOW).getTime() + 1500);
      await resetShotClock(ctx);   // what openShot does first
      const fresh = await ctx.newPage();
      await fresh.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: '<!doctype html><p>x</p>' }));
      await fresh.goto('http://shot.test/');
      expect(await fresh.evaluate(() => Date.now())).toBe(new Date(FIXED_NOW).getTime());
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('seedRandom', () => {
  it('gives every page of a shot context the same Math.random sequence, within [0, 1)', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const seq = [];
      for (let i = 0; i < 2; i++) {
        const page = await ctx.newPage();
        await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: '<!doctype html><p>x</p>' }));
        await page.goto('http://shot.test/');
        seq.push(await page.evaluate(() => Array.from({ length: 5 }, () => Math.random())));
        await page.close();
      }
      expect(seq[0]).toEqual(seq[1]);
      expect(new Set(seq[0]).size).toBe(5);
      expect(seq[0].every((x) => x >= 0 && x < 1)).toBe(true);
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('collectText', () => {
  const ROW_A_SITES = ['src/lib/components/Row.svelte:7:4', 'Row@src/lib/components/List.svelte:12:6', 'List@src/pages/p/Page.svelte:30:0'];
  const body = `<!doctype html><style>.hide { display: none } .ghost { visibility: hidden } #pseudo::before { content: "\\2192  go" } #quote::after { content: "say \\"hi\\"" } #plain::before { content: counter(x) }</style>
<aside data-test="rail">Menu <span title="Rail tip">r</span></aside>
<main data-test="page">
  <h1>Title   here</h1>
  <ul data-list data-test="rows">
    <li data-item="a" data-test="row-a" data-tone="warn" data-dim="true">Alpha <img alt="Cover a" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">
      <ul data-list data-test="inner"><li data-item="a1">One</li><li data-item="a2">Two</li></ul></li>
    <li data-item="b" data-badge="new">Beta <button aria-label="Play b" class="x">▶</button></li>
    <li class="hide" data-item="h">Hidden row <i title="Hidden tip">h</i></li>
  </ul>
  <ul data-list data-sort-view="name" data-test="sorted"><li data-item="s1">S1</li><li data-item="s2">S2</li></ul>
  <input placeholder="Search songs">
  <p class="ghost">Ghost text</p>
  <p data-test="path"><span data-whole><span>&rarr; Drive &rsaquo; </span><wbr><span>Name</span></span></p>
  <p id="pseudo">pseudo</p><p id="quote">quote</p><p id="plain">plain</p>
  <script>window.x = "script text"</script>
</main>
<div data-test="fake-toolbar" data-item="t" data-tone="bad">Toolbar words <span title="Toolbar tip">t</span></div>
<script>   // what Svelte's dev build sets on an element: the site of its tag and the render stack above it
  document.querySelector('[data-test=row-a]').__svelte_meta = { loc: { file: 'src/lib/components/Row.svelte', line: 7, column: 4 },
    parent: { type: 'if', file: 'src/lib/components/Row.svelte', line: 5, column: 2,
      parent: { type: 'component', componentTag: 'Row', file: 'src/lib/components/List.svelte', line: 12, column: 6,
        parent: { type: 'component', componentTag: 'List', file: 'src/pages/p/Page.svelte', line: 30, column: 0, parent: null } } } };
</script>`;

  it('collects texts, attributes, pseudo content and lists, leaving out what is hidden or the toolbar', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const page = await ctx.newPage();
      await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body }));
      await page.goto('http://shot.test/');
      const r = await collectText(page);
      const find = (text, from = 'text') => r.texts.find((t) => t.text === text && t.from === from);

      expect(find('Title here')).toEqual({ text: 'Title here', from: 'text', item: null, where: 'page', main: true });
      // a piece of a string cut into elements also carries the string
      expect(find('Name')).toMatchObject({ where: 'path', whole: '→ Drive › Name' });
      expect(find('Alpha')).toMatchObject({ item: 'a', where: 'row-a', main: true });
      expect(find('Menu')).toMatchObject({ item: null, where: 'rail', main: false });
      expect(find('Rail tip', 'title')).toMatchObject({ where: 'rail', main: false });
      expect(find('Play b', 'aria-label')).toMatchObject({ item: 'b', main: true });
      expect(find('Search songs', 'placeholder')).toMatchObject({ where: 'page', item: null });
      expect(find('Cover a', 'alt')).toMatchObject({ item: 'a' });
      expect(find('→ go', '::before')).toMatchObject({ where: 'page', item: null });
      expect(find('say "hi"', '::after')).toMatchObject({ where: 'page' });
      expect(r.texts.filter((t) => t.text.includes('counter'))).toEqual([]);   // an unquoted `content` is no string

      const shown = r.texts.map((t) => t.text).join('|');
      for (const gone of ['Hidden row', 'Hidden tip', 'Ghost text', 'script text', 'Toolbar words', 'Toolbar tip']) expect(shown).not.toContain(gone);

      expect(r.attrs).toEqual([
        { name: 'tone', value: 'warn', item: 'a', where: 'row-a', sites: ROW_A_SITES },
        { name: 'dim', value: 'true', item: 'a', where: 'row-a', sites: ROW_A_SITES },
        { name: 'badge', value: 'new', item: 'b', where: 'rows', sites: [] },
      ]);

      expect(r.lists).toEqual([
        { where: 'rows', items: ['a', 'b'], sortView: null },
        { where: 'inner', items: ['a1', 'a2'], sortView: null },
        { where: 'sorted', items: ['s1', 's2'], sortView: 'name' },
      ]);
    } finally {
      await browser.close();
    }
  }, 60_000);
});

describe('recordedCalls', () => {
  it('gives the fake\'s logged method names in call order, null for a page with no log or a closed page', async () => {
    const browser = await webkit.launch();
    try {
      const ctx = await newShotContext(browser);
      const open = async (body) => {
        const page = await ctx.newPage();
        await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body }));
        await page.goto('http://shot.test/');
        return page;
      };
      const logged = await open('<!doctype html><script>window.__fakeCalls = [{ method: "a" }, { method: "b" }, { method: "a" }]</script>');
      expect(await recordedCalls(logged)).toEqual(['a', 'b', 'a']);
      const none = await open('<!doctype html><p>no log</p>');
      expect(await recordedCalls(none)).toBeNull();
      await logged.close();
      expect(await recordedCalls(logged)).toBeNull();
    } finally {
      await browser.close();
    }
  });
});

describe('waitForFrozen (the settle of a shot with a frozen fake replay)', () => {
  const open = async (browser, html) => {
    const page = await (await newShotContext(browser)).newPage();
    await page.route('http://shot.test/', (route) => route.fulfill({ contentType: 'text/html', body: html }));
    await page.goto('http://shot.test/');
    return page;
  };

  it('waits while <html data-fake-replay> says "heading", and goes on at "frozen" and at no marker at all', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser, '<!doctype html><html data-fake-replay="heading"><body><p>x</p></body></html>');
      await page.evaluate(() => setTimeout(() => { document.documentElement.dataset.fakeReplay = 'frozen'; }, 600));
      const t0 = Date.now();
      await settle(page, 10);
      expect(Date.now() - t0).toBeGreaterThanOrEqual(500);                      // it waited for the marker
      expect(await page.evaluate(() => document.documentElement.dataset.fakeReplay)).toBe('frozen');
      await page.evaluate(() => { delete document.documentElement.dataset.fakeReplay; });
      await waitForFrozen(page, 200);                                           // no marker: nothing to wait for
    } finally {
      await browser.close();
    }
  }, 60_000);

  it('refuses a replay that still runs on its own clock after it settled, and takes one that ended meanwhile', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser, '<!doctype html><html data-fake-replay="live"><body><p>x</p></body></html>');
      await expect(settle(page, 10)).rejects.toThrow(/give the shot a freeze line/);
      await page.evaluate(() => setTimeout(() => { delete document.documentElement.dataset.fakeReplay; }, 100));
      await settle(page, 600);                                                  // over by the time the shot is taken
    } finally {
      await browser.close();
    }
  }, 60_000);

  it('fails with a message of its own when the replay never gets to its freeze line', async () => {
    const browser = await webkit.launch();
    try {
      const page = await open(browser, '<!doctype html><html data-fake-replay="heading"><body><p>x</p></body></html>');
      await expect(waitForFrozen(page, 300)).rejects.toThrow(/did not reach its freeze line/);
    } finally {
      await browser.close();
    }
  }, 60_000);
});
