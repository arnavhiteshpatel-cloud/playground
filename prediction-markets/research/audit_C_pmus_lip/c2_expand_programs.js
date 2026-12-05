// Expand selected programs on polymarket.us/rewards and dump their market lists. Usage: node c2_expand_programs.js OUTDIR "Program Name" ...
const { chromium } = require('playwright'); const fs = require('fs');
(async () => {
  const out = process.argv[2]; const names = process.argv.slice(3);
  const browser = await chromium.launch({ args: ['--no-sandbox'] }); const page = await browser.newPage();
  const xhrs = [];
  page.on('response', async r => { const u = r.url(); if (/incentive|reward|program/i.test(u)) { try { xhrs.push({ url: u, body: (await r.text()).slice(0, 300000) }); } catch (e) {} } });
  await page.goto('https://polymarket.us/rewards', { waitUntil: 'networkidle', timeout: 90000 }).catch(e => console.error(e.message));
  await page.waitForTimeout(5000);
  const res = {};
  for (const n of names) {
    const el = page.getByText(n).first();
    try { await el.click({ timeout: 10000 }); await page.waitForTimeout(4000); } catch (e) { console.error('click fail', n, e.message); }
  }
  const text = await page.evaluate(() => document.body.innerText);
  fs.writeFileSync(out + '/rewards_expanded.txt', text);
  fs.writeFileSync(out + '/rewards_expanded_xhr.json', JSON.stringify(xhrs, null, 1));
  console.log('chars', text.length, 'xhr', xhrs.map(x => x.url + ' ' + x.body.length).join('\n'));
  await browser.close();
})();
