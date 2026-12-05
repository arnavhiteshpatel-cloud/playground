// Open every FAQ item + tooltip on polymarket.us/rewards and save the text. Usage: node c4_rewards_faq.js OUTDIR
const { chromium } = require('playwright'); const fs = require('fs');
(async () => {
  const out = process.argv[2];
  const browser = await chromium.launch({ args: ['--no-sandbox'] }); const page = await browser.newPage();
  await page.goto('https://polymarket.us/rewards', { waitUntil: 'networkidle', timeout: 90000 }).catch(e => console.error(e.message));
  await page.waitForTimeout(4000);
  const qs = ['Are only resting limit orders eligible?','Can size compensate for the discount factor?','Can the parameters change?','How are snapshots weighted?','How does scoring work?','How does target size work?','Is there a cap on how much one person can earn?','Is there a minimum payout?','What about canceled or postponed games?','What do the time periods mean?','When are rewards paid out?'];
  for (const q of qs) { try { await page.getByText(q).first().click({ timeout: 5000 }); await page.waitForTimeout(500); } catch (e) { console.error('fail', q); } }
  let tips = [];
  for (const lab of ['Daily (per event)', 'Live', 'Day-of', 'Early', 'Daily']) {
    try { await page.getByText(lab, { exact: true }).first().hover({ timeout: 5000 }); await page.waitForTimeout(800);
      tips.push(lab + ' => ' + await page.evaluate(() => Array.from(document.querySelectorAll('[role=tooltip],[data-base-ui-tooltip-popup],[data-side]')).map(e => e.innerText).join(' | '))); } catch (e) { tips.push(lab + ' => fail'); }
  }
  const text = await page.evaluate(() => document.body.innerText);
  const i = text.indexOf('Are only resting');
  fs.writeFileSync(out + '/rewards_faq.txt', text.slice(Math.max(0, i - 200)) + '\n\nTOOLTIPS\n' + tips.join('\n'));
  console.log(text.slice(Math.max(0, i - 200)).slice(0, 9000)); console.log(tips.join('\n'));
  await browser.close();
})();
