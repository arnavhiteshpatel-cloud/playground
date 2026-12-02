"""Tests for aesthetica.segment (region polygons, mesh orientation, MediaPipe segmentation wrapper)."""
from __future__ import annotations

import io as pyio

import numpy as np
import pytest
from PIL import Image

from aesthetica.segment import regions as R, mesh
from aesthetica.types import ImageInput


def _model_ok(name) -> bool:
    try:
        from aesthetica.segment.models import find_model
        find_model(name)
        return True
    except Exception:
        return False


def _lm_ok() -> bool:
    try:
        from aesthetica.detect.landmarker import _resolve_model
        import os
        return os.path.exists(_resolve_model())
    except Exception:
        return False


needs_seg = pytest.mark.skipif(not (_model_ok("selfie_multiclass_256x256.tflite") and _lm_ok()),
                               reason="segmentation / landmark models not installed")
needs_lm = pytest.mark.skipif(not _lm_ok(), reason="face_landmarker.task not installed")


@pytest.fixture(scope="module")
def face_img():
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.detect import detect_faces
    rgb = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))
    rgb = np.ascontiguousarray(np.asarray(Image.fromarray(rgb).resize((640, 640), Image.BICUBIC)))
    img = ImageInput("t", "image", "mem", rgb, {})
    faces = detect_faces(img, tta=0)
    assert faces
    return img, faces[0]


# --------------------------------------------------------------------------------------------- polygons
def test_polygon_indices_valid():
    for name, idx in R.REGION_POLYGONS.items():
        assert len(idx) >= 3, name
        assert all(0 <= i < 468 for i in idx), name
        assert len(set(idx)) == len(idx), f"duplicate vertex in {name}"
    for name in R.UNIONS.values():
        for part in name:
            assert part in R.REGION_POLYGONS


def test_left_right_polygons_are_mirror_images():
    """Left polygons must equal the right ones mapped by the core team's verified symmetry permutation."""
    from aesthetica.detect.topology import SYMMETRY_PERM as P
    for r in [k for k in R.REGION_POLYGONS if k.endswith("_r")]:
        l = r[:-2] + "_l"
        assert R.REGION_POLYGONS[l] == [int(P[i]) for i in R.REGION_POLYGONS[r]], r
    # midline-symmetric polygons map onto themselves as sets
    for n in ("forehead", "nose", "upper_lip", "lips", "mouth_aperture", "chin", "jaw_zone"):
        s = set(R.REGION_POLYGONS[n])
        assert {int(P[i]) for i in s} == s, n


def test_mesh_triangles_consistently_oriented():
    tri = mesh.triangles()
    assert tri.shape == (852, 3)
    directed = {}
    for a, b, c in tri:
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] = directed.get((u, v), 0) + 1
    # a consistently oriented manifold traverses every directed edge at most once
    assert max(directed.values()) == 1


@needs_lm
def test_normals_point_to_camera_for_frontal_face(face_img):
    img, face = face_img
    vn = mesh.vertex_normals(face.landmarks)
    assert vn[4, 2] > 0.8                      # nose tip faces the camera
    assert vn[234, 0] < -0.5 < 0.5 < vn[454, 0]  # face sides point left / right (image)
    assert vn[10, 1] > 0 > vn[152, 1]          # forehead up, chin down


@needs_lm
def test_rasterized_regions_geometry(face_img):
    img, face = face_img
    polys = R.region_polygons(face.landmarks)
    H, W = img.rgb.shape[:2]
    m = R.rasterize(polys, (0, 0, W, H), 1.0, (H, W))
    oval = m["face_oval"] > 0.5
    for n in ("forehead", "nose", "cheek_r", "cheek_l", "lips", "chin", "eye_r", "eye_l", "brow_r", "brow_l"):
        assert m[n].sum() > 50, n
        # lateral cheek vertices sit next to the outline and can project slightly outside it when the head is
        # turned (this face: yaw ~8 deg -> 10% of cheek_r)
        assert ((m[n] > 0.5) & ~oval).sum() / (m[n] > 0.5).sum() < 0.15, f"{n} leaks outside the face oval"
    # right-side regions are on the image left for an unmirrored frontal photo
    cx = lambda a: np.nonzero(a > 0.5)[1].mean()
    assert cx(m["eye_r"]) < cx(m["nose"]) < cx(m["eye_l"])
    assert cx(m["cheek_r"]) < cx(m["cheek_l"])
    # vertical order
    cy = lambda a: np.nonzero(a > 0.5)[0].mean()
    assert cy(m["hairline_band"]) < cy(m["forehead"]) < cy(m["brows"]) < cy(m["eyes"]) < cy(m["nose"]) < cy(m["lips"]) < cy(m["chin"]) < cy(m["neck"])
    # little overlap between disjoint anatomical regions
    for a, b in (("eye_r", "cheek_r"), ("nose", "cheek_l"), ("lips", "nose"), ("forehead", "eye_l")):
        inter = ((m[a] > 0.5) & (m[b] > 0.5)).sum()
        assert inter / min((m[a] > 0.5).sum(), (m[b] > 0.5).sum()) < 0.1, (a, b)
    # unions are the max of their parts
    assert np.allclose(m["eyes"], np.maximum(m["eye_r"], m["eye_l"]), atol=1 / 255 + 1e-6)


# --------------------------------------------------------------------------------------------- segmentation
@needs_seg
def test_segment_keys_ranges_and_consistency(face_img):
    from aesthetica.segment import segment, SEG_CLASSES
    img, face = face_img
    m = segment(img, face)
    H, W = img.rgb.shape[:2]
    for k in list(SEG_CLASSES) + ["forehead", "eye_r", "nose", "lips", "jaw_zone", "jawline_band", "neck", "hairline_band"]:
        assert k in m, k
        a = m[k]
        assert a.shape == (H, W) and a.dtype == np.float32
        assert 0.0 <= a.min() and a.max() <= 1.0
    # class probabilities sum to ~1 inside the ROI
    roi = m.roi
    s = sum(m.roi_mask(k) for k in SEG_CLASSES)
    assert np.abs(s - 1).max() < 0.02
    # most of the face oval (minus eyes/mouth/brows) is face skin or hair
    oval = m.roi_mask("face_oval") > 0.5
    feat = (m.roi_mask("eyes") + m.roi_mask("brows") + m.roi_mask("lips")) > 0.5
    fs = m.roi_mask("face_skin") + m.roi_mask("hair")
    assert fs[oval & ~feat].mean() > 0.7
    # resample() agrees with full-resolution access
    box = (roi[0] + 10, roi[1] + 20, roi[0] + 210, roi[1] + 220)
    full = m["nose"][box[1]:box[3], box[0]:box[2]]
    rs = m.resample("nose", box, (200, 200))
    assert np.abs(full - rs).mean() < 0.02


@needs_seg
def test_segment_without_face_and_grayscale(face_img):
    from aesthetica.segment import segment, SEG_CLASSES
    img, face = face_img
    m = segment(img, None)
    assert set(SEG_CLASSES) <= set(m.keys()) and "nose" not in m
    g = img.rgb.mean(axis=2).astype(np.uint8)
    m2 = segment(g, face)                       # 2-D grayscale array accepted
    assert m2["face_skin"].shape == g.shape
