"""v3 retake-guidance regression: same protocol as v2 (v2_guidance_fusion.guidance_loop) with DIFFERENT distortion
magnitudes and 3 held-out identities, so that the check is not a replay of the v2 views."""
from __future__ import annotations

import json
import os

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.geometry import OUT_DIR
import validation.scripts.v2_guidance_fusion as G

G.IDS = ["id05", "id06", "id08"]
G.DISTORT = {
    "too_close": {"f35": 24, "dist": 0.30},
    "yaw30": {"yaw": -33},
    "pitch_down20": {"pitch": 24},
    "camera_low": {"cam_pitch": -24},
    "side_light": {"light": {"az": -80, "el": 10}, "key_I": 3.0, "amb_I": 0.12, "shadow_radius": 1},
}


def main():
    out = OUT_DIR / "v3" / "guidance_loop.jsonl"
    done = {(json.loads(l)["identity"], json.loads(l)["distortion"]) for l in out.read_text().splitlines()} if out.exists() else set()
    r = G.SafeRenderer()
    with open(out, "a") as fo:
        G.guidance_loop(r, done, fo)
    r.close()
    print("done")


if __name__ == "__main__":
    main()
