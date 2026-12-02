// Copy of validation/harness/web/render_driver.cjs (Team 3 use) — serves harness root so ../assets resolves.
// usage: NODE_PATH=/opt/node-tools/node_modules node render_driver_anatomy.cjs views.json outdir [port]
(async () => {
const { chromium } = require('playwright');
const fs = require('fs');
const views = JSON.parse(fs.readFileSync(process.argv[2]));
const outdir = process.argv[3];
const port = process.argv[4] || '8765';
const browser = await chromium.launch({args:['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist']});
const page = await browser.newPage();
page.on('pageerror', e => console.log('pageerror:', e.message));
await page.goto(`http://127.0.0.1:${port}/web/render.html`);
await page.evaluate(() => window.ready);
for (const v of views) {
  const url = await page.evaluate(p => window.renderView(p), v);
  fs.writeFileSync(`${outdir}/${v.name}.png`, Buffer.from(url.split(',')[1], 'base64'));
  console.log('rendered', v.name);
}
await browser.close();
})();
