# Lateral-view (profile) analysis — `aesthetica.profile`

Owner: Profile Analysis team. Code: `engine/aesthetica/profile/`, tests: `engine/tests/test_profile.py`,
tools: `research/profile/tools/`, results: `research/profile/results/`, sources: `research/profile/sources.json`,
registry proposals: `research/profile/proposed_registry_entries.yaml`, test fixture (CC-BY render):
`research/profile/fixtures/`.

**Why a separate module.** MediaPipe Face Landmarker does not handle true profiles: on development renders it found
the face up to 70° yaw (reporting only 41–47°) and nothing at 75–105°; on real profile photos (London set, 80 checked)
it returned a "face" for ~50 % with yaw either saturated at ~42–57° or a spurious near-0° fit. Profile analysis
therefore does not use face landmarks: it extracts the head/neck **silhouette**, locates soft-tissue landmarks on
its anterior outline and computes sagittal measurements.

## 1. Integration (for the multi-view / pipeline team — `pipeline.py` is not edited by this team)

```python
from aesthetica.profile import analyze_profile          # -> ProfileResult (engine/aesthetica/profile/result.py)

faces = detect_faces(img)                               # may be [] or a spurious fit on profiles
pose = estimate_camera_pose(img, faces[0]) if faces else None
if not faces or abs(pose.yaw) >= 35 or pose.view_class == "profile":     # cheap pre-filter; the module decides
    prof = analyze_profile(img, faces[0] if faces else None, pose, options={"tta": 3})
    # prof.status: "analyzed" | "partial" | "not_lateral" | "failed"   (+ prof.reasons)
    if prof.status in ("analyzed", "partial"):
        measurements += prof.measurements        # MeasurementResult, per_input[0]["method"] == "profile_silhouette"
        issues += prof.quality_issues            # QualityIssue (types: occlusion.hair_forehead, occlusion.beard, ...)
        input_summary["profile"] = prof.to_dict()   # facing, pitch, silhouette, landmarks (+SD, fidelity), flags
```

* Never raises for image content; refusals carry reasons. A near-frontal MediaPipe pose is only *weak* evidence: it
  refuses the image only when the silhouette also lacks a profile-like nasal protrusion (§3.2).
* Options (`aesthetica.profile.DEFAULTS`): `tta` (3), `refine` (`edge+grabcut`), `mm_per_px` (+`scale_source`) to
  enable absolute-mm measurements, `assume_nhp` (photo taken in natural head position → image vertical is the true
  vertical; enables chin-projection measures), `pitch_override_deg` / `yaw_offset_override_deg` (known head pose,
  e.g. from multi-view fusion), thresholds listed in `analyze.py`.
* Registry ids are emitted where `registry/measurements.yaml` defines them (names/regions read from the registry);
  other ids are proposals (`per_input[0]["registry_id"] = false`). Fusion should not average the profile vertical
  proportions blindly with frontal ones (different menton definitions; see the proposals file).
* Runtime (this shared container, load average ≈ 50 during the runs): 4–12 s per image at `tta=3`; ~1/3 of that at
  `tta=1`. Dominated by MediaPipe segmentation and GrabCut.

<!-- RESULTS_PLACEHOLDER -->
