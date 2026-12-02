"""Render markdown result tables from research/methodology/results/*.json (pasted into docs/METHODOLOGY.md) and
write research/methodology/results/tables.md."""
from __future__ import annotations

import json

from common import RESULTS

ORDER = ["a_community_ideals", "b_prior_geometry_only", "b_prior_with_skin", "b_prior_3d_alignment",
         "c_interp_linear", "c_interp_quadratic", "c_interp_no_skin", "c_facespace_pcs",
         "c_elig_geometry", "c_elig_geometry_3d", "c_elig_with_skin",
         "d_dinov2_loose_within_sex", "d_dinov2_loose_pooled", "d_dinov2_tight_pooled", "d_siglip_loose_pooled",
         "d_siglip_tight_pooled", "d_siglipn_loose_pooled", "e_hybrid_elig_dinov2", "e_hybrid_elig_siglip"]


def f2(x):
    return "—" if x is None else f"{x:.2f}"


def ci(v):
    return f"{v['r']:.2f} [{v['r_ci'][0]:.2f}, {v['r_ci'][1]:.2f}]"


def candidates():
    c = json.loads((RESULTS / "candidates.json").read_text())
    rows = ["| Candidate | pooled r [95 % CI] | ρ | MAE | calib. slope | 80 % cov. | female r [CI] | male r [CI] | London→3DSK r | 3DSK→London r |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for n in ORDER:
        if n not in c:
            continue
        v = c[n]
        p = v["pooled"]
        t = v["transfer"]
        rows.append(f"| `{n}` | {ci(p)} | {p['spearman']:.2f} | {p['mae']:.2f} | {p['calib_slope']:.2f} | "
                    f"{p.get('coverage80_mean_over_repeats', float('nan')):.2f} | {ci(v['female'])} | {ci(v['male'])} | "
                    f"{t['london->3dsk']['r']:.2f} | {t['3dsk->london']['r']:.2f} |")
    return "\n".join(rows)


def univariate():
    u = json.loads((RESULTS / "univariate.json").read_text())["rows"]
    keep = ["typ", "dimorph", "adi:whr", "adi:cjwr", "adi:lfw", "m:fwhr", "m:facial_asymmetry_index", "skin:L_mid_sd",
            "skin:a_mid_sd", "skin:a_coarse_sd", "skin:L_fine_sd", "m:canthal_tilt_deg", "m:eye_to_face_width_ratio",
            "m:lip_fullness_ratio", "m:facial_index", "age"]
    by = {(r["sex"], r["feature"]): r for r in u}
    rows = ["| Feature (centred within panel) | female r [95 % CI] (Holm p) | male r [95 % CI] (Holm p) |", "|---|---|---|"]
    for k in keep:
        cells = []
        for s in ("female", "male"):
            r = by.get((s, k))
            cells.append("—" if r is None else f"{r['r']:.2f} [{r['ci_lo']:.2f}, {r['ci_hi']:.2f}] ({r['p_holm']:.3f})")
        rows.append(f"| {k} | {cells[0]} | {cells[1]} |")
    return "\n".join(rows)


def stability():
    p = RESULTS / "stability.json"
    if not p.exists():
        return "(not run)"
    s = json.loads(p.read_text())
    rows = ["| Model | photo | r(same person, vs neutral-front prediction) | mean shift | RMS shift | r with panel z |", "|---|---|---|---|---|---|"]
    for m, v in s["models"].items():
        for pose, x in v.items():
            rows.append(f"| `{m}` | {pose} | {x['r_same_person_vs_neutral_front']:.2f} | {x['mean_shift']:+.2f} | "
                        f"{x['rms_shift']:.2f} | {x['r_vs_panel_z']:.2f} (neutral front: {x['r_neutral_front_vs_panel_z_same_people']:.2f}) |")
    return "\n".join(rows)


def audit():
    p = RESULTS / "audit.json"
    if not p.exists():
        return "(not run)"
    a = json.loads(p.read_text())
    rows = ["| Model | grouping | group: n, mean residual [95 % CI] | Kruskal–Wallis p |", "|---|---|---|---|"]
    for m, v in a["models"].items():
        for g in ("dataset", "sex", "age_band", "eth_group", "eth", "skin_L_tertile"):
            if g not in v:
                continue
            cells = "; ".join(f"{k}: {x['n']}, {x['mean_residual']:+.2f} [{x['ci95'][0]:+.2f}, {x['ci95'][1]:+.2f}]"
                              for k, x in v[g]["groups"].items())
            kp = v[g]["kruskal_p"]
            rows.append(f"| `{m}` | {g} | {cells} | {'—' if kp is None else f'{kp:.2f}'} |")
        col = "; ".join(f"{k[9:]}: ρ {x['spearman']:+.2f} (p {x['p']:.2f})" for k, x in v.items() if k.startswith("resid_vs"))
        rows.append(f"| `{m}` | residual vs audit-only skin colour stats | {col} | |")
    return "\n".join(rows)


def main():
    out = "## Candidates\n\n" + candidates() + "\n\n## Univariate\n\n" + univariate() + "\n\n## Stability\n\n" + stability() + \
          "\n\n## Audit\n\n" + audit() + "\n"
    (RESULTS / "tables.md").write_text(out)
    print(out)


if __name__ == "__main__":
    main()
