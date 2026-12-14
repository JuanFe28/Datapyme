const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const base = 'http://127.0.0.1:' + Number(process.argv[2]);

async function run() {
  const browser = await chromium.launch({executablePath: process.env.PILOT_CHROMIUM || undefined});
  try {
    for (const width of [1280, 360, 320]) {
      const page = await browser.newPage({viewport: {width, height: width === 360 ? 640 : 800}});
      page.setDefaultTimeout(6500);
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      const credentials = {email: 'simulado'+width+'@example.test', password:'Temporal123!Ejemplo'};
      async function session(register) {
        const res = await page.request.post(base + '/api/auth/' + (register ? 'register' : 'login'), {
          data: register ? {...credentials, legal_name:'Almacén de prueba '+width, subsector:'Comercio',
            full_name:'Caso simulado', accept_data_policy:true, accept_terms_mvp:true,
            diagnosis:{M10:[], M12:[], M17:'Ventas'}} : credentials});
        assert.ok(res.ok(), 'No se creó la sesión de prueba: '+res.status());
        await page.context().addCookies([{name:'dp_session',value:(await res.json()).access_token,url:base}]);
        await page.goto(base + '/dashboard');
      }
      const shot = async suffix => {
        if(process.env.PILOT_SHOTS) await page.screenshot({path:path.join(process.env.PILOT_SHOTS, suffix+width+'.png')});
      };
      await session(true);
      const dialog = page.locator('#pilot-dialog');
      await dialog.waitFor();
      await page.keyboard.press('Escape');
      await page.mouse.click(1,1);
      assert.equal(await dialog.isVisible(),true);
      assert.equal(await page.locator('.dp-spotlight-layer').count(),0);
      assert.equal(await dialog.getByRole('button').count(),1);
      await shot('inicio');
      await page.click('#pilot-start');
      await shot('calificar');
      assert.equal(await dialog.evaluate(d=>d.scrollWidth <= d.clientWidth+1),true);
      assert.equal(await dialog.getByRole('button').count(),1);
      await page.click('#pilot-form [type="submit"]');
      assert.equal(await dialog.isVisible(),true);
      if(width === 320) {
        await page.selectOption('#pilot-decision','decline');
        await page.click('#pilot-form [type="submit"]');
      } else {
        await page.selectOption('#pilot-decision','unused');
        await page.click('#pilot-form [type="submit"]');
        await page.locator('.dp-spotlight-layer').waitFor();
        await page.reload();
        await page.locator('#pilot-return').waitFor();
        assert.equal(await dialog.isVisible(),false);
        await session(false);
        await page.click('#pilot-start');
        await page.selectOption('#pilot-decision','submit');
        await page.click('#pilot-form [type="submit"]');
        assert.equal(await dialog.isVisible(),true);
        for(const field of await dialog.locator('fieldset select').all()) await field.selectOption({index:1});
        if (width === 360) await dialog.locator('input[name="price"]').fill('45.000');
        await dialog.locator('input[name="consent"]').check();
        await page.click('#pilot-form [type="submit"]');
        await page.locator('#pilot-error').waitFor();
        await dialog.locator('textarea[name="reason"]').fill('Prueba sin datos personales');
        await shot('envio');
        await page.route('**/api/pilot/feedback', route=>route.fulfill({status:503,json:{detail:'Reintenta'}}), {times:1});
        await page.click('#pilot-form [type="submit"]');
        await page.locator('#pilot-error').waitFor();
        assert.equal(await dialog.locator('textarea[name="reason"]').inputValue(),'Prueba sin datos personales');
        await page.click('#pilot-form [type="submit"]');
      }
      await dialog.waitFor({state:'hidden'});
      await page.locator('.dp-spotlight-layer').waitFor();
      await session(false);
      assert.equal(await dialog.count(),0);
      assert.deepEqual(errors,[]);
      console.log(width, 'OK');
      await page.close();
    }
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e); process.exitCode=1;});
