// Run with an existing Playwright installation; no project dependency is needed:
// PLAYWRIGHT_MODULE=/path/to/playwright node tests/frontend/alarm_test.cjs
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || '/usr/bin/chromium',headless:true,args:['--no-sandbox']});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    const root = path.resolve(__dirname,'../..');
    await page.route('http://alarm.test/**',async route => {
      const file = path.resolve(root, '.' + new URL(route.request().url()).pathname);
      assert(file.startsWith(root + path.sep));
      await route.fulfill({body:await fs.readFile(file),contentType:file.endsWith('.html')?'text/html':'text/javascript'});
    });
    await page.goto('http://alarm.test/tests/frontend/alarm_preview.html');
    const app = page.locator('alarm-assistant-alarm');
    await app.locator('preview-camera').waitFor();
    assert.match(await app.locator('h1').innerText(),/Alarm seit/);
    await page.locator('nav').evaluate(e => e.style.display = 'none');
    const preset = app.locator('.presets button').first();
    await preset.evaluate(e => window.savedPreset = e);
    await page.evaluate(() => window.preview.update());
    assert.equal(await preset.evaluate(e => e === window.savedPreset), true);
    for (const selector of ['#status', '.image', '.presets', '.call', '[data-action=police_announce]', '[data-action=confirm]']) {
      const box = await app.locator(selector).boundingBox();
      assert(box && box.y >= 0 && box.y + box.height <= 844, selector);
    }
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight), true);
    assert.equal(await app.locator('a.call').getAttribute('href'),'tel:110');
    await page.evaluate(()=>{for(let i=0;i<5;i++)window.preview.update();});
    assert.equal((await page.evaluate(()=>window.preview.counts())).created,1);
    await page.locator('nav').evaluate(e => e.style.display = '');
    for (const scenario of ['alarm','expired','question','none','missing','privacy','restoring','offline']) {
      await page.selectOption('#scenario',scenario);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true,scenario);
    }
    await page.selectOption('#scenario','missing');
    await app.getByText('Kamera nicht verfügbar',{exact:true}).waitFor();
    await page.selectOption('#scenario','alarm');
    await app.locator('preview-camera').waitFor();
    await app.locator('button[data-action="confirm"]').click();
    await app.getByText('Alarm beenden und Lichter, Rollos und Lautstärke zurücksetzen?').waitFor();
    assert.equal(await page.evaluate(()=>window.serviceCalls.length),0);
    await app.locator('button[data-action="false_alarm"]').dblclick();
    await app.locator('input#code').waitFor();
    assert.equal(await page.evaluate(()=>window.serviceCalls.filter(c=>c.data.entity_id==='button.example_false').length),1);
    await app.locator('input#code').fill('1234');
    await page.waitForTimeout(650);
    await page.click('#fail');
    await app.locator('button[data-action="arm"]').click();
    await app.getByText('Fehler: Example: window open',{exact:true}).waitFor();
    assert.equal(await app.locator('input#code').count(),1);
    await page.waitForTimeout(650);
    await app.locator('button[data-action="arm"]').click();
    await app.getByText('Ausgangsverzögerung läuft',{exact:true}).waitFor();
    // A camera that never reports its preset must stay controllable.
    await page.selectOption('#scenario','alarm');
    await page.evaluate(()=>{const h=window.preview.hass;h.states['select.example']={state:'unknown',attributes:h.states['select.example'].attributes};
      const call=h.callService;h.callService=async(d,s,data)=>{if(s!=='select_option')return call(d,s,data);window.serviceCalls.push({domain:d,service:s,data});};window.preview.update();});
    await page.waitForTimeout(650);
    await app.locator('button[data-option="Entrance"]').click();
    await app.locator('button[data-option="Entrance"][aria-pressed="true"]').waitFor();
    assert.equal(await page.evaluate(()=>window.serviceCalls.at(-1).data.option),'Entrance');
    await page.evaluate(()=>{window.preview.hass.states['select.example'].state='unavailable';window.preview.update();});
    assert.equal(await app.locator('button[data-option="Entrance"]').isDisabled(),true);
    await page.setViewportSize({width:1000,height:800});
    await page.selectOption('#scenario','alarm');
    assert.equal(await app.locator('.grid').evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(' ').length),2);
    await page.evaluate(()=>window.preview.page.remove());
    const counts = await page.evaluate(()=>window.preview.counts());
    assert.equal(counts.disconnected,counts.created);
    assert.deepEqual(errors,[]);
    console.log('Alarm page browser checks passed');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
