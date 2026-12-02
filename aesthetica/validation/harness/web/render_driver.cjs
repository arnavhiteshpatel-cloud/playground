// Long-lived Playwright driver for render.html (Team 16 validation harness).
// Protocol: newline-delimited JSON on stdin; one JSON line per request on stdout (prefixed "@@").
//   {"id":..,"cmd":"render","view":{...},"out":"/abs/path.png"}   -> {"id":..,"ok":true,"meta":{...}}
//   {"id":..,"cmd":"position","view":{...},"pixels":[[c,r],...]}  -> {"id":..,"ok":true,"values":[[x,y,z,a],...],"meta":{...}}
//   {"id":..,"cmd":"eval","expr":"window.rawBox"}                 -> {"id":..,"ok":true,"value":...}
//   {"id":..,"cmd":"quit"}
// Usage: NODE_PATH=/opt/node-tools/node_modules node render_driver.cjs <url-of-render.html>
const { chromium } = require('playwright');
const fs = require('fs');
const readline = require('readline');

function send(o) { process.stdout.write('@@' + JSON.stringify(o) + '\n'); }

(async () => {
  const url = process.argv[2] || 'http://127.0.0.1:8765/harness/web/render.html';
  const browser = await chromium.launch({args: ['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist']});
  const page = await browser.newPage();
  page.on('console', m => process.stderr.write('console: ' + m.text() + '\n'));
  page.on('pageerror', e => process.stderr.write('pageerror: ' + e.message + '\n'));
  await page.goto(url);
  await page.evaluate(() => window.ready);
  send({id: 'ready', ok: true, value: await page.evaluate(() => window.rawBox)});
  const rl = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
  for await (const line of rl) {
    if (!line.trim()) continue;
    let req;
    try { req = JSON.parse(line); } catch (e) { send({id: null, ok: false, error: 'bad json'}); continue; }
    try {
      if (req.cmd === 'quit') { send({id: req.id, ok: true}); break; }
      if (req.cmd === 'render') {
        const r = await page.evaluate(p => window.renderView(p), req.view);
        fs.writeFileSync(req.out, Buffer.from(r.png.split(',')[1], 'base64'));
        send({id: req.id, ok: true, meta: r.meta});
      } else if (req.cmd === 'position') {
        const r = await page.evaluate(([p, px]) => window.positionPass(p, px), [req.view, req.pixels]);
        send({id: req.id, ok: true, values: r.values, meta: r.meta});
      } else if (req.cmd === 'eval') {
        const v = await page.evaluate(e => eval(e), req.expr);
        send({id: req.id, ok: true, value: v});
      } else {
        send({id: req.id, ok: false, error: 'unknown cmd ' + req.cmd});
      }
    } catch (e) {
      send({id: req.id, ok: false, error: String(e && e.message || e)});
    }
  }
  await browser.close();
  process.exit(0);
})().catch(e => { send({id: 'fatal', ok: false, error: String(e)}); process.exit(1); });
