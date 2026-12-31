// PLAYWRIGHT_MODULE=/path/to/playwright CHROMIUM_PATH=/path/to/chromium node tests/frontend/upgrade_test.cjs
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox']});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const root = path.resolve(__dirname, '../..');
    await page.route('http://alarm.test/**', async route => {
      if (new URL(route.request().url()).pathname === '/') return route.fulfill({body: '<!doctype html><body></body>', contentType: 'text/html'});
      const file = path.resolve(root, '.' + new URL(route.request().url()).pathname);
      assert(file.startsWith(root + path.sep));
      await route.fulfill({body: await fs.readFile(file), contentType: 'text/javascript'});
    });
    await page.goto('http://alarm.test/');
    await page.evaluate(() => {
      window.calls = {panel: 0, alarm: 0};
      for (const kind of ['panel', 'alarm']) {
        const el = document.createElement('alarm-assistant-' + kind);
        document.body.append(el);
        el.panel = {config: {}}; el.narrow = true; el.route = {path: '/test'};
        el.hass = {language: 'de', connected: true, states: {}, callWS: async () => {
          window.calls[kind]++;
          if (kind === 'panel') throw new Error('test configuration');
          return {language: 'de', entities: {}, cameras: [], police_numbers: []};
        }};
      }
    });
    await page.evaluate(async () => {
      await import('/custom_components/alarm_assistant/frontend/panel.js');
      await import('/custom_components/alarm_assistant/frontend/alarm.js');
    });
    await page.locator('alarm-assistant-panel').getByText('test configuration').waitFor();
    await page.locator('alarm-assistant-alarm').getByText('Kein Alarm', {exact: false}).waitFor();
    assert.deepEqual(await page.evaluate(() => window.calls), {panel: 1, alarm: 1});
    for (const kind of ['panel', 'alarm']) {
      const result = await page.evaluate(kind => {
        const el = document.querySelector('alarm-assistant-' + kind);
        const route = el.route.path;
        el.hass = {...el.hass, connected: false, language: 'en'};
        return {route, hassOwn: Object.hasOwn(el, 'hass')};
      }, kind);
      assert.deepEqual(result, {route: '/test', hassOwn: false});
    }
    await page.locator('alarm-assistant-alarm').getByText('Verbindung verloren').waitFor();
    assert.equal(await page.locator('alarm-assistant-panel').evaluate(el => el.hass.language), 'en');
    assert.deepEqual(errors, []);
    console.log('Upgrade browser checks passed');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
