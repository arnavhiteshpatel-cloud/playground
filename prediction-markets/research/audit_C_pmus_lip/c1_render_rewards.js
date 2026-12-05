// Render polymarket.us/rewards (JS app) and dump visible text + any JSON XHR responses. Usage: node c1_render_rewards.js OUTDIR [url]
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const out = process.argv[2]; const url = process.argv[3] || 'https://polymarket.us/rewards';
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ ignoreHTTPSErrors: false });
  const page = await ctx.newPage();
  const xhrs = [];
  page.on('response', async r => {
    const ct = r.headers()['content-type'] || '';
    if (ct.includes('json')) { try { const t = await r.text(); xhrs.push({ url: r.url(), len: t.length, body: t.slice(0, 200000) }); } catch (e) {} }
  });
  await page.goto(url, { waitUntil: 'networkidle', timeout: 90000 }).catch(e => console.error('goto', e.message));
  await page.waitForTimeout(8000);
  const text = await page.evaluate(() => document.body.innerText);
  fs.writeFileSync(out + '/rewards_page.txt', text);
  fs.writeFileSync(out + '/rewards_xhr.json', JSON.stringify(xhrs, null, 1));
  console.log('text chars', text.length, 'xhr', xhrs.length); xhrs.forEach(x => console.log(x.url, x.len));
  await browser.close();
})();
