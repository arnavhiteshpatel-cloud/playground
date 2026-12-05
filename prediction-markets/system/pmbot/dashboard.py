"""Local dashboard: python -m pmbot dashboard --config config/paper.toml  -> http://127.0.0.1:8765
Stdlib only (http.server). Binds to localhost; read-only except the KILL button."""
from __future__ import annotations
import json, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .ledger import Ledger


def state(cfg) -> dict:
    lg = Ledger(cfg.db_path)
    out = {"now": time.time(), "kill": cfg.kill_switch_file.exists(), "modes": {}}
    for mode in ("paper", "live"):
        eq = lg.q("SELECT ts, cash, exposure, mtm_value, realized_pnl, fees FROM equity WHERE mode=? ORDER BY ts", (mode,))
        if not eq and not lg.q("SELECT 1 FROM orders WHERE mode=? LIMIT 1", (mode,)):
            continue
        start = lg.kv_get(f"start_balance:{mode}", 0.0)
        # thin the equity curve to <= 400 points
        step = max(1, len(eq) // 400)
        daily = lg.q("""SELECT date(ts,'unixepoch','localtime') d, SUM(payout) p FROM settlements WHERE mode=? GROUP BY d""", (mode,))
        cost = {r["d"]: r["c"] for r in lg.q("""SELECT date(s.ts,'unixepoch','localtime') d,
                 SUM(CASE WHEN f.side='bid' THEN f.price*f.count ELSE (1-f.price)*f.count END + f.fee) c
                 FROM settlements s JOIN fills f ON f.ticker=s.ticker AND f.mode=s.mode WHERE s.mode=? GROUP BY d""", (mode,))}
        pos = lg.positions(mode)
        out["modes"][mode] = {
            "start_balance": start,
            "equity": [eq[i] for i in range(0, len(eq), step)] + ([eq[-1]] if eq and (len(eq) - 1) % step else []),
            "last": eq[-1] if eq else None,
            "daily_pnl": [{"d": r["d"], "pnl": round((r["p"] or 0) - cost.get(r["d"], 0), 2)} for r in daily][-60:],
            "positions": [{"ticker": k, **v} for k, v in pos.items()],
            "orders": lg.q("""SELECT ts, ticker, side, price, count, filled, status, tif, edge, reason FROM orders
                              WHERE mode=? ORDER BY ts DESC LIMIT 50""", (mode,)),
            "fills_today": lg.q("SELECT COUNT(*) n FROM fills WHERE mode=? AND ts>=?", (mode, time.time() - 86400))[0]["n"],
            "settled": lg.q("SELECT COUNT(*) n, SUM(CASE WHEN payout>0 THEN 1 ELSE 0 END) w FROM settlements WHERE mode=?", (mode,))[0],
            "heartbeat": lg.kv_get(f"heartbeat:{mode}"),
            "halted": lg.kv_get(f"halted:{mode}"),
        }
    out["events"] = lg.q("SELECT ts, level, kind, msg FROM events ORDER BY ts DESC LIMIT 40")
    out["rejects"] = lg.q("""SELECT msg, COUNT(*) n FROM events WHERE kind='reject' AND ts>=? GROUP BY msg ORDER BY n DESC LIMIT 10""",
                          (time.time() - 86400,))
    return out


def serve(cfg, port: int = 8765):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype):
            self.send_response(code); self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)

        def do_GET(self):
            if self.path.startswith("/api/state"):
                self._send(200, json.dumps(state(cfg), default=str).encode(), "application/json")
            else:
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")

        def do_POST(self):
            if self.path == "/api/kill":
                cfg.kill_switch_file.write_text(time.ctime())
                self._send(200, b'{"ok":true}', "application/json")
            else:
                self._send(404, b"{}", "application/json")

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"dashboard on http://127.0.0.1:{port}")
    srv.serve_forever()


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>pmbot</title>
<style>
.viz-root{color-scheme:light;--bg:#f6f6f4;--surface-1:#fff;--border:#e4e4e0;--grid:#ececea;--text-primary:#191919;--text-secondary:#666;
 --series-1:#257de0;--pos:#257de0;--neg:#ec4647;--good:#0aac23;--warning:#fbb315;--critical:#dc3c3d;--muted:#efefef}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--bg:#111;--surface-1:#191919;--border:#2c2c2c;--grid:#262626;
 --text-primary:#efefef;--text-secondary:#9c9c9c;--series-1:#338ced;--pos:#338ced;--neg:#eb6263;--muted:#383838}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--bg:#111;--surface-1:#191919;--border:#2c2c2c;--grid:#262626;
 --text-primary:#efefef;--text-secondary:#9c9c9c;--series-1:#338ced;--pos:#338ced;--neg:#eb6263;--muted:#383838}
*{box-sizing:border-box}body{margin:0}
.viz-root{font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;background:var(--bg);color:var(--text-primary);min-height:100vh;padding:20px 24px}
header{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:16px}
h1{font-size:18px;font-weight:600;margin:0 12px 0 0}h2{font-size:14px;font-weight:600;margin:0 0 10px}
.seg button,.btn{font:inherit;border:1px solid var(--border);background:var(--surface-1);color:var(--text-primary);padding:5px 12px;border-radius:8px;cursor:pointer}
.seg button[aria-pressed="true"]{border-color:var(--series-1);box-shadow:inset 0 0 0 1px var(--series-1)}
.btn.kill{border-color:var(--critical);color:var(--critical);margin-left:auto}
.grid{display:grid;grid-template-columns:repeat(12,1fr);gap:14px}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:16px;min-width:0}
.hero .label,.tile .label{color:var(--text-secondary);font-size:13px}
.hero .value{font-size:52px;font-weight:600;line-height:1.1;margin:4px 0}
.hero .sub{color:var(--text-secondary)}
.tile .value{font-size:24px;font-weight:600;margin-top:4px}
.status{display:inline-flex;align-items:center;gap:6px;font-weight:600}
.dot{width:10px;height:10px;border-radius:50%}
table{width:100%;border-collapse:collapse;font-size:13px}th{text-align:left;color:var(--text-secondary);font-weight:500;border-bottom:1px solid var(--border);padding:6px 8px}
td{padding:6px 8px;border-bottom:1px solid var(--grid);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:280px}
.scroll{max-height:320px;overflow:auto}
svg text{fill:var(--text-secondary);font-size:11px;font-variant-numeric:tabular-nums}
.tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:8px;padding:6px 10px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);display:none;z-index:9}
.empty{color:var(--text-secondary);padding:24px 0;text-align:center}
.lvl-ERROR,.lvl-CRITICAL{color:var(--critical);font-weight:600}
@media (max-width:900px){.grid>*{grid-column:1/-1!important}}
</style></head><body><div class="viz-root">
<header><h1>Prediction-market bot</h1>
<div class="seg" role="group" aria-label="Account mode"><button data-mode="paper" aria-pressed="true">Paper</button><button data-mode="live" aria-pressed="false">Live</button></div>
<span id="updated" style="color:var(--text-secondary)"></span>
<button class="btn" id="theme" title="Toggle light/dark">◐ Theme</button>
<button class="btn kill" id="kill">■ Kill switch</button></header>
<div class="grid">
 <div class="card hero" style="grid-column:span 4"><div class="label">Net P&amp;L since start</div><div class="value" id="hero">–</div><div class="sub" id="herosub"></div></div>
 <div class="card" style="grid-column:span 8;display:grid;grid-template-columns:repeat(4,1fr);gap:12px" id="tiles"></div>
 <div class="card" style="grid-column:span 7"><h2>Account value</h2><div id="eqchart"></div></div>
 <div class="card" style="grid-column:span 5"><h2>Daily realized P&amp;L</h2><div id="pnlchart"></div></div>
 <div class="card" style="grid-column:span 6"><h2>Open positions</h2><div class="scroll" id="positions"></div></div>
 <div class="card" style="grid-column:span 6"><h2>Recent orders &amp; opportunities taken</h2><div class="scroll" id="orders"></div></div>
 <div class="card" style="grid-column:span 6"><h2>Risk rejections (24h)</h2><div class="scroll" id="rejects"></div></div>
 <div class="card" style="grid-column:span 6"><h2>Event log</h2><div class="scroll" id="events"></div></div>
</div><div class="tip" id="tip"></div></div>
<script>
let MODE='paper', S=null;
const $=id=>document.getElementById(id), tip=$('tip');
const usd=v=>v==null||isNaN(v)?'–':(v<0?'−$':'$')+Math.abs(v).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
const ago=t=>{if(!t)return 'never';const s=Date.now()/1000-t;return s<90?Math.round(s)+'s ago':s<5400?Math.round(s/60)+'m ago':Math.round(s/3600)+'h ago'};
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function showTip(e,html){tip.innerHTML=html;tip.style.display='block';tip.style.left=Math.min(e.clientX+14,innerWidth-220)+'px';tip.style.top=(e.clientY+14)+'px'}
function hideTip(){tip.style.display='none'}
function table(rows,cols){if(!rows||!rows.length)return '<div class="empty">Nothing yet</div>';
 return '<table><thead><tr>'+cols.map(c=>`<th>${c[0]}</th>`).join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+cols.map(c=>`<td>${c[1](r)}</td>`).join('')+'</tr>').join('')+'</tbody></table>'}
function niceTicks(lo,hi,n=4){if(lo===hi){lo-=1;hi+=1}const r=(hi-lo)/n,p=Math.pow(10,Math.floor(Math.log10(r))),st=[1,2,2.5,5,10].map(x=>x*p).find(x=>x>=r);const a=Math.floor(lo/st)*st,t=[];for(let v=a;v<=hi+st*1e-9;v+=st)t.push(+v.toFixed(10));if(t[t.length-1]<hi)t.push(t[t.length-1]+st);return t}
function lineChart(el,pts){ // pts [{t,v}]
 const W=el.clientWidth||600,H=220,m={l:56,r:12,t:10,b:26};
 if(pts.length<2){el.innerHTML='<div class="empty">Equity snapshots appear after the first minute of running</div>';return}
 const xs=pts.map(p=>p.t),ys=pts.map(p=>p.v),x0=Math.min(...xs),x1=Math.max(...xs),tk=niceTicks(Math.min(...ys),Math.max(...ys));
 const y0=tk[0],y1=tk[tk.length-1],X=t=>m.l+(t-x0)/(x1-x0||1)*(W-m.l-m.r),Y=v=>H-m.b-(v-y0)/(y1-y0||1)*(H-m.t-m.b);
 let s=`<svg width="${W}" height="${H}" role="img" aria-label="Account value over time">`;
 tk.forEach(v=>s+=`<line x1="${m.l}" x2="${W-m.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--grid)"/><text x="${m.l-8}" y="${Y(v)+4}" text-anchor="end">${usd(v)}</text>`);
 [x0,(x0+x1)/2,x1].forEach((t,i)=>s+=`<text x="${X(t)}" y="${H-6}" text-anchor="${['start','middle','end'][i]}">${new Date(t*1000).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})}</text>`);
 s+=`<path d="${pts.map((p,i)=>(i?'L':'M')+X(p.t).toFixed(1)+','+Y(p.v).toFixed(1)).join('')}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linejoin="round"/>`;
 s+=`<line id="xh" y1="${m.t}" y2="${H-m.b}" stroke="var(--text-secondary)" stroke-dasharray="3 3" visibility="hidden"/><circle id="xd" r="4" fill="var(--series-1)" stroke="var(--surface-1)" stroke-width="2" visibility="hidden"/>`;
 s+=`<rect x="${m.l}" y="0" width="${W-m.l-m.r}" height="${H}" fill="transparent" id="hit"/></svg>`;el.innerHTML=s;
 const hit=el.querySelector('#hit'),xh=el.querySelector('#xh'),xd=el.querySelector('#xd');
 hit.onmousemove=e=>{const r=hit.getBoundingClientRect(),t=x0+(e.clientX-r.left)/r.width*(x1-x0);let b=pts[0];for(const p of pts)if(Math.abs(p.t-t)<Math.abs(b.t-t))b=p;
  xh.setAttribute('x1',X(b.t));xh.setAttribute('x2',X(b.t));xh.setAttribute('visibility','visible');xd.setAttribute('cx',X(b.t));xd.setAttribute('cy',Y(b.v));xd.setAttribute('visibility','visible');
  showTip(e,`<b>${usd(b.v)}</b><br>${new Date(b.t*1000).toLocaleString()}<br>cash ${usd(b.cash)} · exposure ${usd(b.exp)}`)};
 hit.onmouseleave=()=>{xh.setAttribute('visibility','hidden');xd.setAttribute('visibility','hidden');hideTip()};
}
function barChart(el,rows){
 const W=el.clientWidth||400,H=220,m={l:52,r:8,t:10,b:26};
 if(!rows.length){el.innerHTML='<div class="empty">No settled positions yet</div>';return}
 const vs=rows.map(r=>r.pnl),tk=niceTicks(Math.min(0,...vs),Math.max(0,...vs)),y0=tk[0],y1=tk[tk.length-1];
 const Y=v=>H-m.b-(v-y0)/(y1-y0||1)*(H-m.t-m.b),bw=Math.min(24,(W-m.l-m.r)/rows.length-2);
 let s=`<svg width="${W}" height="${H}" role="img" aria-label="Daily realized profit and loss">`;
 tk.forEach(v=>s+=`<line x1="${m.l}" x2="${W-m.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--grid)"/><text x="${m.l-8}" y="${Y(v)+4}" text-anchor="end">${usd(v)}</text>`);
 rows.forEach((r,i)=>{const cx=m.l+(i+.5)*(W-m.l-m.r)/rows.length,y=Y(Math.max(0,r.pnl)),h=Math.max(1,Math.abs(Y(r.pnl)-Y(0)));
  const rad=Math.min(4,h/2,bw/2),pos=r.pnl>=0,x=cx-bw/2;
  const d=pos?`M${x},${y+h}V${y+rad}Q${x},${y} ${x+rad},${y}H${x+bw-rad}Q${x+bw},${y} ${x+bw},${y+rad}V${y+h}Z`:`M${x},${y}V${y+h-rad}Q${x},${y+h} ${x+rad},${y+h}H${x+bw-rad}Q${x+bw},${y+h} ${x+bw},${y+h-rad}V${y}Z`;
  s+=`<path d="${d}" fill="var(${pos?'--pos':'--neg'})"/><rect class="bh" data-i="${i}" x="${cx-(W-m.l-m.r)/rows.length/2}" y="${m.t}" width="${(W-m.l-m.r)/rows.length}" height="${H-m.t-m.b}" fill="transparent"/>`});
 s+=`<line x1="${m.l}" x2="${W-m.r}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--text-secondary)"/>`;
 [0,rows.length-1].forEach((i,k)=>s+=`<text x="${m.l+(i+.5)*(W-m.l-m.r)/rows.length}" y="${H-6}" text-anchor="${k?'end':'start'}">${rows[i].d.slice(5)}</text>`);
 el.innerHTML=s+'</svg>';
 el.querySelectorAll('.bh').forEach(b=>{b.onmousemove=e=>{const r=rows[+b.dataset.i];showTip(e,`<b>${r.d}</b><br>${r.pnl>=0?'▲ gain':'▼ loss'} ${usd(r.pnl)}`)};b.onmouseleave=hideTip});
}
function render(){
 if(!S)return;const M=S.modes[MODE];$('updated').textContent='updated '+new Date().toLocaleTimeString();
 if(!M){['hero','herosub'].forEach(i=>$(i).textContent='');$('hero').textContent='–';$('tiles').innerHTML=`<div class="empty" style="grid-column:1/-1">No ${MODE} activity recorded. ${MODE==='live'?'Live trading is disabled by default.':''}</div>`;
  ['eqchart','pnlchart','positions','orders'].forEach(i=>$(i).innerHTML='<div class="empty">Nothing yet</div>');}
 else{const L=M.last||{},net=(L.mtm_value??M.start_balance)-M.start_balance;
  $('hero').textContent=usd(net);$('hero').style.color='var(--text-primary)';
  $('herosub').textContent=`${net>=0?'▲':'▼'} ${(100*net/(M.start_balance||1)).toFixed(1)}% on ${usd(M.start_balance)} starting balance · realized ${usd(L.realized_pnl)}`;
  const hb=M.heartbeat,stale=!hb||Date.now()/1000-hb>120,halted=!!M.halted||S.kill;
  const st=halted?['var(--critical)','■ Halted']:stale?['var(--warning)','▲ Not running']:['var(--good)','● Running'];
  const tiles=[['Cash',usd(L.cash)],['Exposure (cost basis)',usd(L.exposure)],['Fees paid',usd(L.fees)],['Fills (24h)',M.fills_today],
   ['Settled markets',`${M.settled.n||0}`],['Win rate (settled)',M.settled.n?Math.round(100*M.settled.w/M.settled.n)+'%':'–'],['Heartbeat',ago(hb)],
   ['Status',`<span class="status"><span style="color:${st[0]}">${st[1][0]}</span>${st[1].slice(2)}</span>`]];
  $('tiles').innerHTML=tiles.map(t=>`<div class="tile"><div class="label">${t[0]}</div><div class="value">${t[1]}</div></div>`).join('');
  lineChart($('eqchart'),M.equity.map(r=>({t:r.ts,v:r.mtm_value,cash:r.cash,exp:r.exposure})));barChart($('pnlchart'),M.daily_pnl);
  $('positions').innerHTML=table(M.positions,[['Market',r=>esc(r.ticker)],['YES',r=>r.yes.toFixed(2)],['NO',r=>r.no.toFixed(2)],['Cost',r=>usd(r.cost)],['Fees',r=>usd(r.fees)]]);
  $('orders').innerHTML=table(M.orders,[['Time',r=>new Date(r.ts*1000).toLocaleTimeString()],['Market',r=>esc(r.ticker)],['Side',r=>r.side==='bid'?'YES':'NO'],['Price',r=>(+r.price).toFixed(3)],['Qty',r=>(+r.count).toFixed(1)],['Filled',r=>(+r.filled||0).toFixed(1)],['Status',r=>esc(r.status)],['Edge/ct',r=>r.edge==null?'–':(+r.edge).toFixed(3)]]);}
 $('rejects').innerHTML=table(S.rejects,[['Reason',r=>esc(r.msg)],['Count',r=>r.n]]);
 $('events').innerHTML=table(S.events,[['Time',r=>new Date(r.ts*1000).toLocaleString()],['Level',r=>`<span class="lvl-${r.level}">${r.level}</span>`],['Kind',r=>esc(r.kind)],['Message',r=>`<span title="${esc(r.msg)}">${esc(r.msg)}</span>`]]);
}
async function load(){try{S=await (await fetch('/api/state')).json();render()}catch(e){$('updated').textContent='dashboard cannot reach pmbot ledger'}}
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{MODE=b.dataset.mode;document.querySelectorAll('.seg button').forEach(x=>x.setAttribute('aria-pressed',x===b));render()});
$('theme').onclick=()=>{const r=document.documentElement,d=r.dataset.theme==='dark'||(!r.dataset.theme&&matchMedia('(prefers-color-scheme: dark)').matches);r.dataset.theme=d?'light':'dark'};
$('kill').onclick=async()=>{if(confirm('Engage kill switch? All trading stops and resting orders are cancelled until you run `pmbot resume`.')){await fetch('/api/kill',{method:'POST'});load()}};
addEventListener('resize',render);load();setInterval(load,10000);
</script></body></html>"""
