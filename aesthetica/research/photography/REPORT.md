# Team 6 — Photography & Optics: report index

The subagent could not write a separate REPORT.md (subagent write guard). The narrative review is **Part 0 of `ROBUSTNESS_SPEC_DRAFT.md`**; derivations are in `formulas.md` and `derivations/` (sensitivity_sim.py + output); sources in `sources.json` (82 verified entries).

Key quantitative facts (from T6 hand-back, 2026-12-02):
- Distance, not focal length, causes perspective distortion; focal length and cropping change only scale (Burgos-Artizzu 2014).
- Nose width relative to face width overstated by ~25–31% at 0.3 m, 15–19% at 0.5 m, 8–10% at 1 m, 5–6.5% at 1.5 m, 4–5% at 2 m vs orthographic (derived; reproduces Ward 2018's ~30% at 12 in). Measured smartphone midface stretch 18% at 8 in and 12% at 12 in (Derakhshan 2023).
- HVID 11.71 ± 0.42 mm (Rüfer, n=390); 11.80 mm, ±2 SD 10.8–12.8 (Hashemi, n=4787); 11.69 ± 0.46 mm (Wei, 39,986 eyes). MediaPipe Iris uses 11.7 ± 0.5 mm. Iris-based distance ~4–5% if focal length known (derived).
- MediaPipe landmark noise floor 2.62–3.24% of IOD (model card) → ~2 mm per landmark at any resolution; single photo gives roughly ±20% on eyelid aperture.
- Yaw adds ~4.5 percentage points of apparent half-face asymmetry per degree; 15° pitch shifts facial thirds by 4–6% and canthal tilt by ~3.4° (derived; consistent with Vaca 2022).
- MediaPipe's transformation matrix assumes a 63° vertical-FOV virtual camera → re-solve pose with real intrinsics.
Implementation order recommended: EXIF focal → pose re-solve with real intrinsics → iris distance (full-res limbus fit) → roll correction → per-measurement uncertainty inflation & quality gates → retake rules → live auto-capture. Analytic perspective/pitch/yaw corrections stay off until validated. Never measure on generatively corrected images. Beauty-filter/warp detection = "suspicious" flags only.
