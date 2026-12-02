"""Privacy settings and privacy filtering of an analysis result before any export.

Every export format (PDF, HTML, JSON) is built from the *filtered* copy returned by :func:`apply_privacy`, so a
field removed here cannot appear in any output. Image pixels are handled separately (``images.py`` only loads
photos when ``include_photos`` is true and always re-encodes them from pixels, so no original metadata survives).

Settings (all booleans; unknown keys are rejected so a typo can never silently fall back to a permissive default):

* ``include_photos``   (default True)  - photos, crops, annotated images, engine artefact images, 3D mesh paths.
                                         False => the export contains no face imagery at all.
* ``include_exif``     (default False) - camera make/model/lens/software, capture date/time, file hash and every
                                         other EXIF / file-trait field; EXIF strings are also redacted wherever they
                                         were copied into quality evidence or messages.
* ``include_landmarks`` (default True) - landmark coordinates, landmark SD, visibility, mesh / vertex masks and all
                                         landmark overlays drawn on photos.
* ``include_source_names`` (default True) - original file names (replaced by neutral "Photo 1" style names).

Always: ``result_path`` is dropped and absolute file paths inside any message are shortened to the file name.
"""
from __future__ import annotations

import copy
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

DEFAULTS = {"include_photos": True, "include_exif": False, "include_landmarks": True, "include_source_names": True}

# EXIF / file-trait keys whose *string values* are identifying and are redacted wherever they re-appear.
_EXIF_STRING_KEYS = ("make", "model", "lens_make", "lens_model", "lens_spec", "software", "host_computer",
                     "editing_software", "beauty_app", "datetime", "datetime_digitized", "offset_time",
                     "image_unique_id", "xmp_creator_tool", "file_sha256", "icc_profile")
# keys that carry EXIF-derived values inside other structures (quality evidence etc.)
_EXIF_EVIDENCE_KEYS = set(_EXIF_STRING_KEYS) | {"exif", "software_tag", "make_model", "camera_model", "lens",
                                                "creator_tool", "xmp", "capture_time", "date_time"}
_LANDMARK_KEYS = ("landmarks", "landmark_sd", "visibility", "landmark_samples")
REDACTED = "[redacted]"


class PrivacyError(ValueError):
    """Invalid privacy settings."""


@dataclass(frozen=True)
class Privacy:
    include_photos: bool = DEFAULTS["include_photos"]
    include_exif: bool = DEFAULTS["include_exif"]
    include_landmarks: bool = DEFAULTS["include_landmarks"]
    include_source_names: bool = DEFAULTS["include_source_names"]

    @classmethod
    def from_any(cls, p: Any) -> "Privacy":
        if p is None:
            return cls()
        if isinstance(p, Privacy):
            return p
        if not isinstance(p, dict):
            raise PrivacyError("privacy must be an object like {include_photos: bool, include_exif: bool}")
        unknown = sorted(set(p) - set(DEFAULTS))
        if unknown:
            raise PrivacyError(f"unknown privacy setting(s): {', '.join(unknown)}; allowed: {', '.join(DEFAULTS)}")
        vals = dict(DEFAULTS)
        for k, v in p.items():
            if v is None:
                continue
            if not isinstance(v, bool):
                raise PrivacyError(f"privacy.{k} must be true or false, got {v!r}")
            vals[k] = v
        return cls(**vals)

    def to_dict(self) -> dict:
        return asdict(self)

    def describe(self) -> list[str]:
        """Human-readable statement of what this export contains / omits."""
        out = []
        out.append("Photos included (re-encoded from pixels; no original file metadata)." if self.include_photos
                   else "Photos excluded: this export contains no face imagery (no photos, crops or overlays).")
        out.append("Camera metadata (EXIF) included." if self.include_exif
                   else "Camera metadata (EXIF: device, lens, software, capture time, file hash) excluded.")
        out.append("Landmark coordinates and overlays included." if self.include_landmarks
                   else "Landmark coordinates and landmark overlays excluded.")
        if not self.include_source_names:
            out.append("Original file names replaced by neutral names.")
        return out


@dataclass
class FilterLog:
    removed: list = field(default_factory=list)

    def add(self, what: str):
        if what not in self.removed:
            self.removed.append(what)


def _collect_exif_strings(result: dict) -> list[str]:
    vals: set[str] = set()
    for inp in result.get("inputs") or []:
        ex = inp.get("exif") or {}
        for k in _EXIF_STRING_KEYS:
            v = ex.get(k)
            if isinstance(v, str) and len(v.strip()) >= 3:
                vals.add(v.strip())
        raw = ex.get("raw")
        if isinstance(raw, dict):
            for v in raw.values():
                if isinstance(v, str) and len(v.strip()) >= 4:
                    vals.add(v.strip())
    # longest first so that "Canon EOS R5" is redacted before "Canon"
    return sorted(vals, key=lambda s: (-len(s), s))


def _redact_strings(o: Any, needles: list[str], pattern: Optional[re.Pattern]) -> Any:
    if pattern is None:
        return o
    if isinstance(o, str):
        return pattern.sub(REDACTED, o)
    if isinstance(o, list):
        return [_redact_strings(v, needles, pattern) for v in o]
    if isinstance(o, dict):
        return {k: _redact_strings(v, needles, pattern) for k, v in o.items()}
    return o


def _drop_keys(o: Any, keys: set, log: FilterLog, where: str) -> Any:
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k in keys:
                log.add(f"{where}.{k}")
                continue
            out[k] = _drop_keys(v, keys, log, where)
        return out
    if isinstance(o, list):
        return [_drop_keys(v, keys, log, where) for v in o]
    return o


_ROOTS = r"(?:(?<![\w.])(?:/Users|/home|/private|/var/folders|/tmp|/Volumes|/mnt|/media|/root)/|[A-Za-z]:\\Users\\)"
_EXTS = r"(?:jpe?g|png|heic|heif|webp|tiff?|bmp|gif|mov|mp4|m4v|avi|json|npz|pdf|html)"
# 1) paths ending in a known file extension may contain spaces ("Private Album/me.jpg"); 2) other paths up to space
_ABS_PATH = re.compile(_ROOTS + r"[^\n'\"<>|;()]*?\." + _EXTS + r"\b|" + _ROOTS + r"[^\s'\"<>|,;()]+", re.I)


def _scrub_paths(o: Any, hits: list) -> Any:
    """Shorten absolute file paths (which reveal user names / folder structure) to their last component."""
    if isinstance(o, str):
        def rep(m):
            hits.append(1)
            return re.split(r"[/\\]", m.group(0).rstrip("/\\"))[-1] or "[path]"
        return _ABS_PATH.sub(rep, o)
    if isinstance(o, list):
        return [_scrub_paths(v, hits) for v in o]
    if isinstance(o, dict):
        return {k: _scrub_paths(v, hits) for k, v in o.items()}
    return o


def neutral_input_name(index: int, inp: dict) -> str:
    kind = inp.get("kind") or "image"
    if kind == "video_frame":
        fi = inp.get("frame_index")
        return f"Video frame {fi}" if fi is not None else f"Video frame {index + 1}"
    return f"Photo {index + 1}"


def apply_privacy(result: dict, privacy: Privacy) -> tuple[dict, list[str]]:
    """Return (filtered deep copy of ``result``, list of removed field descriptions)."""
    r = copy.deepcopy(result)
    log = FilterLog()
    # never exported: absolute paths of the analysis on this machine
    for k in ("result_path", "analysis_dir"):
        if k in r:
            r.pop(k)
            log.add(k)
    hits: list = []
    r = _scrub_paths(r, hits)
    if hits:
        log.add("absolute file paths shortened to file names")

    if not privacy.include_exif:
        needles = _collect_exif_strings(r)
        pattern = re.compile("|".join(re.escape(n) for n in needles)) if needles else None
        for inp in r.get("inputs") or []:
            if "exif" in inp:
                inp.pop("exif")
                log.add("inputs[].exif")
            q = inp.get("quality")
            if isinstance(q, dict):
                inp["quality"] = _drop_keys(q, _EXIF_EVIDENCE_KEYS, log, "inputs[].quality")
            cam = inp.get("camera")
            if isinstance(cam, dict):
                # camera *estimates* stay (they are analysis results); EXIF free-text notes do not
                for k in ("exif", "lens_model", "make", "model"):
                    if k in cam:
                        cam.pop(k)
                        log.add(f"inputs[].camera.{k}")
        if pattern is not None:
            r = _redact_strings(r, needles, pattern)
            log.add("EXIF strings redacted in messages")

    if not privacy.include_landmarks:
        for inp in r.get("inputs") or []:
            for k in _LANDMARK_KEYS:
                if k in inp:
                    inp.pop(k)
                    log.add(f"inputs[].{k}")
        rec = r.get("reconstruction")
        if isinstance(rec, dict):
            for k in ("mesh_path", "observed_vertex_mask"):
                if rec.get(k) is not None:
                    log.add(f"reconstruction.{k}")
                rec[k] = None
        # Coordinates also live in per-measurement drawing geometry, profile silhouettes/landmarks and mesh
        # exports: scrub them recursively in every section that can carry them (adversarial audit / app finding).
        _coord_keys = {"geometry", "contour", "silhouette", "silhouette_px", "landmarks", "landmarks_px",
                       "landmark_sd", "landmark_samples", "visibility", "points", "vertices", "faces",
                       "mesh_json", "mesh_obj", "vertex_flags", "vertex_uncertainty", "observed_vertex_mask",
                       # adversarial audit v2 (V2-06): face boxes are the landmark extremes (exact coordinates) -
                       # inputs[].bbox, detection.other_faces[].bbox, videos[].selection.frames[].bbox
                       "bbox", "manual_landmarks"}

        def _scrub(o, path):
            if isinstance(o, dict):
                for k in list(o.keys()):
                    if k in _coord_keys and o[k] is not None:
                        o.pop(k)
                        log.add(f"{path}.{k}")
                    else:
                        _scrub(o[k], f"{path}.{k}")
            elif isinstance(o, list):
                for it in o:
                    _scrub(it, path + "[]")
        mo = r.get("manual_overrides")
        if isinstance(mo, dict) and mo.get("overrides") is not None:   # user-placed landmark pixel positions
            mo.pop("overrides")
            log.add("manual_overrides.overrides")
        for sec in ("measurements", "inputs", "reconstruction", "fusion", "videos", "separate_analyses",
                    "manual_overrides", "same_subject_check"):
            if sec in r:
                _scrub(r[sec], sec)

    if not privacy.include_photos:
        arts = r.get("artifacts")
        if isinstance(arts, dict):
            for k, v in list(arts.items()):
                if v:
                    log.add(f"artifacts.{k}")
                arts[k] = []
        rec = r.get("reconstruction")
        if isinstance(rec, dict) and rec.get("mesh_path") is not None:
            rec["mesh_path"] = None
            log.add("reconstruction.mesh_path")

    if not privacy.include_source_names:
        mapping = {}
        for i, inp in enumerate(r.get("inputs") or []):
            old = inp.get("source_name")
            if isinstance(old, str) and len(old) >= 3:
                mapping.setdefault(old, neutral_input_name(i, inp))
        if mapping:
            # the original file name may also appear in limitation / error messages
            pat = re.compile("|".join(re.escape(k) for k in sorted(mapping, key=lambda s: (-len(s), s))))
            r = _map_strings(r, pat, mapping)
            log.add("inputs[].source_name")
        for i, inp in enumerate(r.get("inputs") or []):
            inp["source_name"] = neutral_input_name(i, inp)
    return r, log.removed


def _map_strings(o: Any, pat: re.Pattern, mapping: dict) -> Any:
    if isinstance(o, str):
        return pat.sub(lambda m: mapping.get(m.group(0), REDACTED), o)
    if isinstance(o, list):
        return [_map_strings(v, pat, mapping) for v in o]
    if isinstance(o, dict):
        return {k: _map_strings(v, pat, mapping) for k, v in o.items()}
    return o
