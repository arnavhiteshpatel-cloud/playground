// Quality-team render driver for validation/harness/web/render.html (read-only use of the harness).
// Usage: NODE_PATH=/opt/node-tools/node_modules node harness_render.cjs <views.json> <outdir> <port>
// Requires an HTTP server serving validation/ (harness at /harness/web/render.html) at http://127.0.0.1:<port>/ (started by the Python wrapper).
(async () => {
  const { chromium } = require('playwright');
  const fs = require('fs');
  const views = JSON.parse(fs.readFileSync(process.argv[2]));
  const outdir = process.argv[3];
  const port = process.argv[4] || '8791';
  const browser = await chromium.launch({args: ['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist']});
  const page = await browser.newPage();
  page.on('pageerror', e => console.log('pageerror:', e.message));
  await page.goto(`http://127.0.0.1:${port}/harness/web/render.html`);
  await page.evaluate(() => window.ready);
  for (const v of views) {
    const r = await page.evaluate(p => window.renderView(p), v);
    const url = (typeof r === 'string') ? r : r.png;   // newer harness returns {png, meta}
    fs.writeFileSync(`${outdir}/${v.name}.png`, Buffer.from(url.split(',')[1], 'base64'));
    if (r && r.meta) fs.writeFileSync(`${outdir}/${v.name}.json`, JSON.stringify(r.meta));
  }
  await browser.close();
  console.log('rendered', views.length);
})();
