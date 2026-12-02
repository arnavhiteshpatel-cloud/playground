"""Print markdown tables from research/simulation/results/bench.json (used to fill BENCHMARK.md)."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

p = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "results" / "bench.json")
R = json.loads(p.read_text())
print("host:", R["host"])
by = defaultdict(list)
for r in R["runs"]:
    key = (r["kind"], json.dumps(r["params"], sort_keys=True))
    by[key].append(r)
print("\n| kind | params | n ok/n | runtime s (median / max) | tracemalloc peak MB (max) | changed px outside mask "
      "(max) | SSIM unaffected (min) | stable-landmark shift %IOD (median of medians / max) | errors/warnings |")
print("|---|---|---|---|---|---|---|---|---|")
for (k, pj), rs in by.items():
    ok = [r for r in rs if r.get("ok")]
    rt = [r["runtime_s"] for r in ok]
    mem = [r["tracemalloc_peak_mb"] for r in ok]
    ch = [r["changed_outside_mask"] for r in ok]
    ss = [r["ssim_unaffected"] for r in ok if "ssim_unaffected" in r]
    lm = [r["stable_landmark_shift_pct_iod"] for r in ok if "stable_landmark_shift_pct_iod" in r]
    errs = sorted({r["error"].split(":")[0] + ":" + r["error"].split(":")[1][:60] for r in rs if not r.get("ok")})
    nwarn = sum(1 for r in ok if r.get("warnings"))
    print(f"| {k} | `{pj[:60]}` | {len(ok)}/{len(rs)} | "
          f"{np.median(rt):.2f} / {max(rt):.2f} | {max(mem):.0f} | {max(ch)} | {min(ss):.4f} | "
          f"{np.median([x['median'] for x in lm]):.2f} / {max(x['max'] for x in lm):.2f} | "
          f"{'; '.join(errs)[:120]}{' warn x' + str(nwarn) if nwarn else ''} |" if ok else
          f"| {k} | `{pj[:60]}` | 0/{len(rs)} | - | - | - | - | - | {'; '.join(errs)[:160]} |")
print("\nhair segmentation:")
print("| face | tags | matte area / face^2 | colour confidence | hair-skin separation |")
print("|---|---|---|---|---|")
for k, v in R["hair_segmentation"].items():
    print(f"| {k} | {', '.join(v['tags'])} | {v.get('matte_area_rel_face', float('nan')):.3f} | "
          f"{v.get('matte_colour_confidence', float('nan')):.2f} | {v.get('hair_skin_separation', float('nan')):.2f} |")
print("\nrepeatability:", R["repeatability"])
print("\nglasses pose (analysis vs harness GT):")
for g in R["glasses_pose"]:
    print(g)
print("\nwarp vs detector:")
print("| face | feature | requested | achieved 2D | detector-registered |")
print("|---|---|---|---|---|")
for w in R["warp_detector"]:
    print(f"| {w['face']} | {w['feature']} | {w['requested']:+.2f} | {w['achieved_2d']:+.3f} | {w['detector_registered']:+.3f} |")
