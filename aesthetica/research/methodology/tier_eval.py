"""Held-out behaviour of the tier display (D-011) for the selected models: frequency of display kinds, how often
the most likely tier / plausible range contains the panel's actual tier, coverage of the 80 % interval with the
shipped uncertainty composition (model + measurement, studio photos), Brier score of tier probabilities.
Writes results/tier_eval.json."""
import json
import sys

import numpy as np
import pandas as pd
import yaml

from common import DERIVED, RESULTS, ROOT, save_json

sys.path.insert(0, str(ROOT / "engine"))
from aesthetica.aesthetics import tiers as T  # noqa: E402

cfg = yaml.safe_load((ROOT / "registry" / "aesthetic_model.yaml").read_text())
P = json.loads((ROOT / "registry" / "aesthetic_model_params.json").read_text())
bands, rules = cfg["tiers"]["bands"], cfg["tiers"]["rules"]
o = pd.read_csv(DERIVED / "oof_predictions.csv")
out = {}
dom = P["conditions"]["photo_domain_sd"]
for name, block, meas, mode in (("d_siglipn_loose_pooled", P["appearance_model"], P["quality_model"]["modes"]["appearance"]["s0"] * P["quality_model"]["modes"]["appearance"]["scale"], "appearance"),
                                ("c_elig_geometry_3d", P["geometry_model"], 0.03, "geometry")):
  for variant in ("studio_in_domain", "shipped_with_domain_term"):
    res = {}
    for sex in ("female", "male"):
        d = o[o.sex == sex]
        sd = float(np.hypot(block["resid_sd"][sex], meas))
        if variant == "shipped_with_domain_term":
            sd = float(np.hypot(sd, dom[mode]))
        kinds, hit_top, hit_range, cover, brier, widths = [], [], [], [], [], []
        for z, p in zip(d.z, d[name]):
            s = 5 + p
            lo, hi = s - 1.2816 * sd, s + 1.2816 * sd
            probs = T.tier_probabilities(s, sd, bands)
            disp = T.tier_display(probs, (lo, hi), bands, rules)
            true = next(t["id"] for t in bands if (t["score10_range"][0] is None or 5 + z >= t["score10_range"][0])
                        and (t["score10_range"][1] is None or 5 + z < t["score10_range"][1]))
            kinds.append(disp["kind"])
            hit_top.append(disp["most_likely"] == true)
            hit_range.append(true in disp["plausible_range"])
            cover.append(lo <= 5 + z <= hi)
            brier.append(sum((probs[t["id"]] - (t["id"] == true)) ** 2 for t in bands))
            widths.append(len(disp["plausible_range"]))
        res[sex] = {"sd_total": sd, "interval80_width": 2 * 1.2816 * sd,
                    "display_kind_share": {k: float(np.mean(np.array(kinds) == k)) for k in ("single", "boundary", "most_likely_with_range")},
                    "most_likely_tier_correct": float(np.mean(hit_top)), "true_tier_in_plausible_range": float(np.mean(hit_range)),
                    "coverage80": float(np.mean(cover)), "brier": float(np.mean(brier)),
                    "mean_tiers_in_plausible_range": float(np.mean(widths)),
                    "baseline_most_likely_correct_if_always_average": float(np.mean(
                        [(4.5 <= 5 + z < 5.5) for z in d.z]))}
    out[f"{name}:{variant}"] = res
    print(name, variant, {s_: {k: (round(v, 2) if isinstance(v, float) else {kk: round(vv, 2) for kk, vv in v.items()}) for k, v in r.items()} for s_, r in res.items()})
save_json("tier_eval.json", out)
