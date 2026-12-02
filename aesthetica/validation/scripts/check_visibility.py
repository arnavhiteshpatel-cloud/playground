"""Cross-check GT visibility (Python ray casting) against the WebGL depth buffer (position pass)."""
import json
import numpy as np
from validation.harness.render import Renderer
from validation.harness.gt_landmarks import load_definition, gt_for_view
from validation.harness.geometry import ViewGeometry, VALIDATION_ROOT, S_MODEL

out = VALIDATION_ROOT / "renders" / "vischeck"
gtd = load_definition("base")
rows = []
with Renderer() as r:
    for yaw, pitch, dist, f35 in [(0, 0, 0.5, 35), (30, 0, 0.5, 35), (60, 0, 1.0, 50), (-75, 10, 1.0, 50),
                                  (0, 30, 0.35, 26), (0, -30, 0.35, 26), (45, -20, 0.3, 26)]:
        view = {"W": 960, "H": 1280, "f35": f35, "dist": dist, "yaw": yaw, "pitch": pitch}
        side = r.render(view, out / f"y{yaw}_p{pitch}.png")
        g = gt_for_view(side, gtd, "base")
        vg = ViewGeometry.from_meta(side)
        inside = g["in_frame"]
        pix = np.floor(g["uv"][inside]).astype(int)
        vals, _ = r.position_pass(view, pix)
        pw = vg.mesh_to_world(vals[:, :3])
        p_gt = vg.mesh_to_world(gtd["p_mesh"][inside])
        d3 = np.linalg.norm(pw - p_gt, axis=1)
        foot = g["depth_m"][inside] / vg.K[0, 0]
        zbuf_vis = (vals[:, 3] > 0.5) & (d3 < 2.5 * foot + 0.0015)
        ray_vis = g["visible"][inside]
        agree = (zbuf_vis == ray_vis)
        vc = g["vis_class"][inside]
        clear = vc != 1
        agree_clear = (zbuf_vis[clear] == (vc[clear] == 2))
        rows.append({"yaw": yaw, "pitch": pitch, "dist": dist, "n_in_frame": int(inside.sum()),
                     "n_visible_ray": int(ray_vis.sum()), "n_visible_zbuf": int(zbuf_vis.sum()),
                     "agreement": float(agree.mean()), "n_disagree": int((~agree).sum()),
                     "n_clear": int(clear.sum()), "agreement_clear": float(agree_clear.mean()),
                     "n_disagree_clear": int((~agree_clear).sum()), "n_ambiguous": int((vc == 1).sum()),
                     "disagree_facing_cos_max": float(np.abs(g["facing_cos"][inside][~agree]).max()) if (~agree).any() else None})
        print(rows[-1])
(VALIDATION_ROOT / "results" / "visibility_crosscheck.json").write_text(json.dumps(rows, indent=1))
