"""Research helper: build a FaceObservation with MediaPipe + TTA and run aesthetica.measure.compute_all."""
import sys, numpy as np
sys.path.insert(0, "/home/user/aesthetica/engine")
import mp_util as m
from aesthetica.types import FaceObservation, ImageInput
from aesthetica import measure


def observe(path, k=8, seed=0, rgb=None):
    rgb = m.load_rgb(path) if rgb is None else rgb
    d = m.detect(rgb)
    if d is None:
        return None, None
    S = m.tta(rgb, k=k, seed=seed) if k > 1 else d["landmarks"][None]
    L = d["landmarks"]
    face = FaceObservation(input_id=str(path).split("/")[-1], face_index=0, n_faces_in_image=1,
                           bbox=(float(L[:, 0].min()), float(L[:, 1].min()), float(L[:, 0].max()), float(L[:, 1].max())),
                           landmarks=L, landmark_sd=S[..., :2].std(0) if S is not None else None,
                           landmark_samples=S, visibility=None, blendshapes=d["blendshapes"], mp_transform=d["transform"])
    img = ImageInput(input_id=face.input_id, kind="image", source_path=str(path), rgb=rgb)
    return img, face


if __name__ == "__main__":
    img, face = observe(sys.argv[1], k=int(sys.argv[2]) if len(sys.argv) > 2 else 8)
    res = measure.compute_all(img, face, None, None, None)
    for r in res:
        v = "None" if r.value is None else f"{r.value:.4g}"
        sd = "" if r.sd is None else f"+/-{r.sd:.3g}"
        print(f"{r.id:38s} {v:>10s} {sd:12s} {r.unit:14s} {r.status:15s} {r.reliability:10s} | {'; '.join(r.reasons)[:150]}")
