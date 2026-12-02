"""Simulation context: source photo (never modified), face landmarks, head pose / camera, lazy segmentation masks.

Resolution of the source photo for ``(analysis_dir, input_id)`` (first hit wins):
  1. explicit ``source_path`` argument (absolute, or relative to analysis_dir),
  2. ``result.json`` input entry ``source_path`` / ``path`` / ``frame_path`` (if the file exists),
  3. ``analysis_dir/inputs/<source_name>`` (exact, then case-insensitive),
  4. ``analysis_dir/inputs/<input_id>.<ext>``,
  5. the only image file in ``analysis_dir/inputs/`` (single-input analyses).
Video frames (``kind == "video_frame"``) are decoded from the video file found the same way.
The photo is decoded with ``aesthetica.io.load_image`` (EXIF orientation + ICC -> sRGB, identical to analysis), so
the stored landmarks line up with it. Images written by this module (PNG chunk ``Aesthetica-Simulation``) are
refused as sources: simulations are never chained onto or fed back as originals.

Landmarks / pose: ``inputs/<input_id>_geometry.npz`` (landmarks, R, t, f_px, cx, cy) written by the pipeline, else
``result.json`` landmarks, else fresh detection (``detect_faces`` with TTA 1 + ``estimate_camera_pose``). A
landmark set that does not match the decoded image size (other than by a uniform scale) triggers re-detection.
Nothing is written back into the analysis.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

from .errors import SimulationInputError, SimulationParamError

log = logging.getLogger("aesthetica.simulate")

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp", ".gif"}
VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm"}
_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}")   # engine input ids (A-04)


# ------------------------------------------------------------------------------------------------ camera
class Camera:
    """Head frame (mm; X subject-left, Y down, Z into head) -> work-image pixels.

    kind "perspective": X_cam = R X + t, uv = f * X_cam[:2] / X_cam[2] + (cx, cy) (pose from the analysis).
    kind "weak": X_img = s R X + t (px units, MediaPipe-style z), uv = X_img[:2] (fallback without a PnP pose).
    ``depth`` is camera-frame z in mm (perspective) or px (weak); larger = farther.
    """

    def __init__(self, R, t, f: float = 0.0, cx: float = 0.0, cy: float = 0.0, kind: str = "perspective",
                 s: float = 1.0):
        self.R = np.asarray(R, np.float64)
        self.t = np.asarray(t, np.float64).reshape(3)
        self.f, self.cx, self.cy, self.kind, self.s = float(f), float(cx), float(cy), kind, float(s)

    def to_cam(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, np.float64)
        if self.kind == "weak":
            return self.s * X @ self.R.T + self.t
        return X @ self.R.T + self.t

    def project(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        Xc = self.to_cam(np.atleast_2d(X))
        if self.kind == "weak":
            return Xc[:, :2].copy(), Xc[:, 2].copy()
        z = np.maximum(Xc[:, 2], 1e-6)
        return np.column_stack([self.f * Xc[:, 0] / z + self.cx, self.f * Xc[:, 1] / z + self.cy]), Xc[:, 2].copy()

    def backproject(self, uv: np.ndarray, X_model: np.ndarray) -> np.ndarray:
        """Head-frame points that project exactly onto ``uv`` with the camera-depth of ``X_model``."""
        Xc = self.to_cam(X_model)
        if self.kind == "weak":
            Xc = Xc.copy()
            Xc[:, :2] = uv
            return ((Xc - self.t) @ self.R) / self.s
        z = Xc[:, 2]
        Xn = np.column_stack([(uv[:, 0] - self.cx) / self.f * z, (uv[:, 1] - self.cy) / self.f * z, z])
        return (Xn - self.t) @ self.R

    def scaled(self, k: float) -> "Camera":
        """Camera for an image resized by factor k."""
        if self.kind == "weak":
            return Camera(self.R, self.t * k, kind="weak", s=self.s * k)
        return Camera(self.R, self.t, self.f * k, self.cx * k, self.cy * k)

    def px_per_mm_at(self, X: np.ndarray) -> float:
        """Image scale (px per head-frame mm) at head-frame point X."""
        if self.kind == "weak":
            return self.s
        z = float(self.to_cam(np.atleast_2d(X))[0, 2])
        return self.f / max(z, 1e-6)


def weak_camera_from_landmarks(L: np.ndarray) -> Camera:
    """Similarity fit canonical head frame -> MediaPipe (x, y, z px) landmarks (fallback without pose)."""
    from ..geometry.shape import canonical_shape, umeyama, RIGID_IDS
    C = canonical_shape()
    s, R, t = umeyama(C[RIGID_IDS], np.asarray(L, np.float64)[RIGID_IDS])
    return Camera(R, t, kind="weak", s=s)


# ------------------------------------------------------------------------------------------------ context
@dataclass
class FaceContext:
    rgb: np.ndarray                    # HxWx3 uint8 work image (read-only view)
    landmarks: np.ndarray              # (478,3) work px
    camera: Camera
    input_id: str
    source_path: str
    source_sha256: str
    work_scale: float                  # work px per original px
    original_size: tuple               # (W, H) of the decoded original
    entry: dict = field(default_factory=dict)       # result.json input entry (may be empty)
    analysis_dir: Optional[Path] = None
    metric_scale: Optional[float] = None            # true mm per head-frame mm (iris scale), else None
    pose_source: str = "analysis"
    notes: list = field(default_factory=list)
    other_faces: list = field(default_factory=list)  # bboxes (x0,y0,x1,y1) work px of other people in the photo
    _masks: Any = None
    _head: Optional[np.ndarray] = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # -- basic geometry ---------------------------------------------------------------------------------
    @property
    def H(self) -> int:
        return int(self.rgb.shape[0])

    @property
    def W(self) -> int:
        return int(self.rgb.shape[1])

    @property
    def P(self) -> np.ndarray:
        return self.landmarks[:, :2]

    def face_box(self) -> tuple[float, float, float, float, float]:
        from ..segment.regions import FACE_OVAL
        Q = self.P[FACE_OVAL]
        x0, y0 = Q.min(0)
        x1, y1 = Q.max(0)
        return float(x0), float(y0), float(x1), float(y1), float(max(x1 - x0, y1 - y0))

    @property
    def face_size(self) -> float:
        return self.face_box()[4]

    @property
    def iod(self) -> float:
        """Distance between eye-fissure centres (px)."""
        P = self.P
        return float(np.linalg.norm((P[33] + P[133]) / 2 - (P[362] + P[263]) / 2))

    def head_points(self) -> np.ndarray:
        """Person-specific head-frame landmarks (mm-ish): observed 2D landmarks back-projected at the canonical
        model depth (so they re-project exactly onto the photo)."""
        if self._head is None:
            from ..geometry.shape import canonical_shape
            self._head = self.camera.backproject(self.P, canonical_shape())
        return self._head

    def yaw_deg(self) -> float:
        """Head yaw (deg, + = subject turned to their own left, camera sees the right cheek)."""
        from ..geometry.pose import euler_from_R
        try:
            return float(euler_from_R(self.camera.R)[0])
        except Exception:  # noqa: BLE001
            return 0.0

    def up_vector(self) -> np.ndarray:
        P = self.P
        v = P[10] - P[152]
        return v / (np.linalg.norm(v) + 1e-9)

    # -- segmentation -----------------------------------------------------------------------------------
    @property
    def masks(self):
        """aesthetica.segment MaskSet for the work image (cached per process)."""
        with self._lock:
            if self._masks is None:
                self._masks = _cached_segment(self)
            return self._masks

    def mask(self, name: str, box: Optional[tuple] = None) -> np.ndarray:
        """Mask ``name`` on the full work image or on an integer box (x0,y0,x1,y1)."""
        m = self.masks
        if box is None:
            return m[name]
        x0, y0, x1, y1 = box
        return m.resample(name, box, (y1 - y0, x1 - x0))

    def roi(self, factor: float = 2.6, yoff: float = 0.0) -> tuple[int, int, int, int]:
        x0, y0, x1, y1, S = self.face_box()
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + yoff * S
        h = factor * S / 2
        return (int(max(0, np.floor(cx - h))), int(max(0, np.floor(cy - h))),
                int(min(self.W, np.ceil(cx + h))), int(min(self.H, np.ceil(cy + h))))

    def own_person_weight(self, box) -> np.ndarray:
        """Soft weight (box coords) that is ~0 where a pixel is closer to another detected face than to the subject
        (keeps edits on the subject's own hair/skin in group photos)."""
        x0, y0, x1, y1 = box
        if not self.other_faces:
            return np.ones((y1 - y0, x1 - x0), np.float32)
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32) + 0.5
        fx0, fy0, fx1, fy1, S = self.face_box()
        d0 = np.hypot(xx - (fx0 + fx1) / 2, yy - (fy0 + fy1) / 2) / S
        w = np.ones_like(d0)
        for b in self.other_faces:
            So = max(b[2] - b[0], b[3] - b[1], 1.0)
            di = np.hypot(xx - (b[0] + b[2]) / 2, yy - (b[1] + b[3]) / 2) / So
            t = np.clip((di - d0 + 0.08) / 0.16, 0, 1)
            w = np.minimum(w, t * t * (3 - 2 * t))
        return w.astype(np.float32)

    def rng(self, salt: str, seed: int = 0) -> np.random.Generator:
        h = hashlib.sha256(f"{self.source_sha256}|{self.input_id}|{salt}|{seed}".encode()).digest()
        return np.random.default_rng(int.from_bytes(h[:8], "little"))

    def quality_issue_ids(self) -> list[str]:
        q = (self.entry or {}).get("quality") or {}
        return [str(i.get("id", "")) for i in (q.get("issues") or []) if isinstance(i, dict)]


def _face_obs(ctx: FaceContext):
    from ..types import FaceObservation
    L = ctx.landmarks
    x0, y0 = L[:, 0].min(), L[:, 1].min()
    x1, y1 = L[:, 0].max(), L[:, 1].max()
    return FaceObservation(input_id=ctx.input_id, face_index=0, n_faces_in_image=1, bbox=(x0, y0, x1, y1),
                           landmarks=L, landmark_sd=np.full((478, 2), np.nan), landmark_samples=L[None],
                           visibility=np.ones(478), blendshapes={})


_SEG_CACHE: "OrderedDict[str, Any]" = OrderedDict()
_SEG_LOCK = threading.Lock()


def _cached_segment(ctx: FaceContext):
    from ..segment import segment
    from ..types import ImageInput
    key = hashlib.sha256(ctx.source_sha256.encode() + np.round(ctx.landmarks[:, :2], 2).tobytes()
                         + str(ctx.rgb.shape).encode()).hexdigest()
    with _SEG_LOCK:
        if key in _SEG_CACHE:
            _SEG_CACHE.move_to_end(key)
            return _SEG_CACHE[key]
    img = ImageInput(input_id=ctx.input_id, kind="image", source_path="", rgb=ctx.rgb)
    ms = segment(img, _face_obs(ctx))
    with _SEG_LOCK:
        _SEG_CACHE[key] = ms
        while len(_SEG_CACHE) > 3:
            _SEG_CACHE.popitem(last=False)
    return ms


# ------------------------------------------------------------------------------------------------ loading
def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_result(analysis_dir: Path) -> Optional[dict]:
    p = analysis_dir / "result.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        log.warning("result.json unreadable: %s", e)
        return None


def _find_source(analysis_dir: Path, input_id: str, entry: dict, explicit: Optional[str]) -> Path:
    def resolve(s: str) -> Path:
        p = Path(s).expanduser()
        return p if p.is_absolute() else analysis_dir / p

    if explicit:
        p = resolve(explicit)
        if not p.is_file():
            raise SimulationInputError(f"source photo not found: {p.name}", "not_found", {"path": str(p)})
        return p
    for k in ("source_path", "path", "frame_path"):
        v = entry.get(k)
        if isinstance(v, str) and v and resolve(v).is_file():
            return resolve(v)
    inp = analysis_dir / "inputs"
    files = sorted(f for f in inp.iterdir() if f.is_file() and not f.name.startswith(".")) if inp.is_dir() else []
    media = [f for f in files if f.suffix.lower() in IMAGE_SUFFIXES | VIDEO_SUFFIXES]
    name = entry.get("source_name")
    if isinstance(name, str) and name:
        for f in media:
            if f.name == name:
                return f
        for f in media:
            if f.name.lower() == name.lower():
                return f
    for f in media:
        if f.stem == input_id:
            return f
    images = [f for f in media if f.suffix.lower() in IMAGE_SUFFIXES]
    if len(images) == 1 and entry.get("kind", "image") != "video_frame":
        return images[0]
    raise SimulationInputError(
        f"could not locate the source photo for input '{input_id}' in {analysis_dir.name}/inputs "
        "(pass params.source_path or keep the copied input next to result.json)", "not_found",
        {"input_id": input_id, "source_name": name})


def _simulation_as_source(path: Path) -> SimulationInputError:
    return SimulationInputError("the requested source is itself a simulated image; simulations are always "
                                "generated from the untouched original photo", "simulation_as_source",
                                {"path": path.name})


def _decode(path: Path, entry: dict, input_id: str):
    from ..errors import InputError
    from ..io import load_image
    from .label import is_simulation
    is_video = entry.get("kind") == "video_frame" or path.suffix.lower() in VIDEO_SUFFIXES
    # Photos: io.load_image runs the same full check (metadata, badge, hash registry) and raises
    # InputError("simulated_image"); checking here as well doubled the cost of every simulation (~1 s with a
    # populated registry, docs/PERFORMANCE.md). Videos are not decoded by load_image, so they are checked here.
    if is_video and is_simulation(path):
        raise _simulation_as_source(path)
    if is_video:
        idx = entry.get("frame_index")
        if idx is None:
            raise SimulationInputError(f"input '{input_id}' is a video frame without frame_index", "not_found")
        try:
            from ..io.video import _decode_opencv, probe_video  # noqa: PLC2701 (Core Engine helper)
            from ..types import ImageInput
            meta = probe_video(str(path))
            fr = _decode_opencv(str(path), meta, [int(idx)], 1920)
            if not fr:
                raise RuntimeError("frame not decodable")
            return ImageInput(input_id=input_id, kind="video_frame", source_path=str(path), rgb=fr[0][1])
        except Exception as e:  # noqa: BLE001
            raise SimulationInputError(f"could not decode frame {idx} of {path.name}: {e}", "video_decode_failed")
    try:
        return load_image(str(path), input_id)
    except InputError as e:
        if e.code == "simulated_image":
            raise _simulation_as_source(path) from None
        raise


def _geometry_npz(analysis_dir: Path, input_id: str) -> Optional[dict]:
    p = analysis_dir / "inputs" / f"{input_id}_geometry.npz"
    if not p.is_file():
        return None
    try:
        with np.load(p, allow_pickle=False) as d:
            return {k: np.asarray(d[k]) for k in d.files}
    except Exception as e:  # noqa: BLE001
        log.warning("geometry npz unreadable: %s", e)
        return None


def _detect(img) -> tuple[np.ndarray, Optional[Camera], str, list]:
    from ..detect import detect_faces
    faces = detect_faces(img, tta=1)
    if not faces:
        raise SimulationInputError("no face found in the source photo", "no_face")
    face = faces[0]
    others = [list(map(float, f.bbox)) for f in faces[1:]]
    try:
        from ..geometry import estimate_camera_pose
        pose = estimate_camera_pose(img, face)
        return face.landmarks, Camera(pose.R, pose.t, pose.f_px, pose.cx, pose.cy), "re-estimated", others
    except Exception as e:  # noqa: BLE001
        log.warning("pose estimation failed (%s); using weak-perspective fallback", e)
        return face.landmarks, None, "weak_perspective_fallback", others


def load_context(analysis_dir, input_id: Optional[str], source_path: Optional[str] = None,
                 max_side: int = 2048) -> FaceContext:
    import cv2
    if analysis_dir is None or not isinstance(analysis_dir, (str, Path)) or not str(analysis_dir):
        raise SimulationParamError("simulate requires analysis_dir (the analysis folder containing result.json)",
                                   param="analysis_dir")
    adir = Path(analysis_dir).expanduser()
    if not adir.is_dir():
        raise SimulationInputError(f"analysis directory not found: {adir}", "not_found", {"path": str(adir)})
    result = _read_result(adir)
    entries = [e for e in (result or {}).get("inputs", []) if isinstance(e, dict)]
    if input_id is None:
        sel = [e for e in entries if e.get("selected")] or [e for e in entries if e.get("face_detected")] or entries
        input_id = sel[0]["input_id"] if sel else "img0"
    if not isinstance(input_id, str):
        raise SimulationParamError("input_id must be a string", param="input_id")
    # Adversarial audit A-04: input_id becomes part of the output file name (<dir>/simulations/<input_id>__...png);
    # "../../x" or "/abs/x" wrote simulations (and their JSON sidecars) outside the analysis folder whenever
    # result.json listed no inputs. Engine input ids are "img0", "vid0_f00012", ...
    if not _SAFE_ID.fullmatch(input_id):
        raise SimulationParamError(f"invalid input_id {input_id[:40]!r} (letters, digits, '_' and '-' only)",
                                   param="input_id")
    entry = next((e for e in entries if e.get("input_id") == input_id), None)
    if entries and entry is None:
        raise SimulationParamError(f"unknown input_id '{input_id}'. Inputs in this analysis: "
                                   f"{', '.join(str(e.get('input_id')) for e in entries)}", param="input_id",
                                   valid=[e.get("input_id") for e in entries])
    entry = entry or {}
    src = _find_source(adir, input_id, entry, source_path)
    img = _decode(src, entry, input_id)
    sha = _sha256_file(src)
    H0, W0 = img.rgb.shape[:2]
    notes: list[str] = []

    L = cam = None
    pose_src = "analysis"
    g = _geometry_npz(adir, input_id)
    if g is not None and "landmarks" in g:
        L = g["landmarks"].astype(np.float64)
        if all(k in g for k in ("R", "t", "f_px", "cx", "cy")):
            cam = Camera(g["R"], g["t"], float(g["f_px"]), float(g["cx"]), float(g["cy"]))
    elif entry.get("landmarks"):
        try:
            L = np.asarray(entry["landmarks"], np.float64)
        except Exception:  # noqa: BLE001
            L = None
    if L is not None:
        ew, eh = entry.get("width"), entry.get("height")
        if L.shape != (478, 3) or not np.isfinite(L).all():
            L, cam = None, None
        elif ew and eh and (int(ew), int(eh)) != (W0, H0):
            k = W0 / float(ew)
            if abs(H0 / float(eh) - k) < 0.01 * k:
                L = L * k
                cam = cam.scaled(k) if cam is not None else None
            else:
                L, cam = None, None
    others = []
    try:
        for o in ((entry.get("detection") or {}).get("other_faces") or []):
            if o.get("bbox") and len(o["bbox"]) == 4:
                others.append([float(v) for v in o["bbox"]])
    except Exception:  # noqa: BLE001
        others = []
    if L is None:
        L, cam, pose_src, others = _detect(img)
        notes.append("Landmarks were re-detected for this simulation (stored analysis geometry unavailable).")
    if cam is None:
        cam = weak_camera_from_landmarks(L)
        pose_src = "weak_perspective_fallback"

    # metric scale (iris) if the analysis established one
    metric = None
    try:
        if g is not None and "normalized" in g:
            arts = (result or {}).get("artifacts", {}).get("normalized", [])
            units = next((a.get("units") for a in arts if a.get("input_id") == input_id), None)
            if units == "mm":
                N = g["normalized"]
                ipd_mm = float(np.linalg.norm((N[33] + N[133]) / 2 - (N[362] + N[263]) / 2))
                if 50 < ipd_mm < 80:
                    metric = ipd_mm / 63.02
    except Exception:  # noqa: BLE001
        metric = None

    k = min(1.0, float(max_side) / max(H0, W0))
    rgb = img.rgb
    if k < 1.0:
        rgb = cv2.resize(rgb, (max(1, round(W0 * k)), max(1, round(H0 * k))), interpolation=cv2.INTER_AREA)
        L = L * k
        cam = cam.scaled(k)
        others = [[v * k for v in b] for b in others]
        notes.append(f"Preview rendered at {rgb.shape[1]}x{rgb.shape[0]} (original {W0}x{H0} untouched).")
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    rgb.setflags(write=False)
    return FaceContext(rgb=rgb, landmarks=np.asarray(L, np.float64), camera=cam, input_id=input_id,
                       source_path=str(src), source_sha256=sha, work_scale=k, original_size=(W0, H0),
                       entry=entry, analysis_dir=adir, metric_scale=metric, pose_source=pose_src, notes=notes,
                       other_faces=others)


def context_from_image(rgb: np.ndarray, input_id: str = "img0", max_side: int = 2048) -> FaceContext:
    """Context from an in-memory RGB image (benchmarks/tests): detection + pose, no analysis directory."""
    import cv2
    from ..types import ImageInput
    img = ImageInput(input_id=input_id, kind="image", source_path="", rgb=np.ascontiguousarray(rgb, np.uint8))
    L, cam, src, others = _detect(img)
    if cam is None:
        cam = weak_camera_from_landmarks(L)
    H0, W0 = rgb.shape[:2]
    k = min(1.0, float(max_side) / max(H0, W0))
    if k < 1.0:
        rgb = cv2.resize(rgb, (round(W0 * k), round(H0 * k)), interpolation=cv2.INTER_AREA)
        L = L * k
        cam = cam.scaled(k)
        others = [[v * k for v in b] for b in others]
    rgb = np.ascontiguousarray(rgb, np.uint8)
    rgb.setflags(write=False)
    sha = hashlib.sha256(rgb.tobytes()).hexdigest()
    return FaceContext(rgb=rgb, landmarks=np.asarray(L, np.float64), camera=cam, input_id=input_id,
                       source_path="<memory>", source_sha256=sha, work_scale=k, original_size=(W0, H0),
                       pose_source=src, other_faces=others)
