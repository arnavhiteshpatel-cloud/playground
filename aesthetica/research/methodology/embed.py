"""Task 3(d) - image-embedding ceiling model features: DINOv2-small and SigLIP-B/16 vision embeddings (ONNX,
onnxruntime CPU) of landmark-aligned face crops.  Cached in data/derived/embeddings_<model>_<crop>.npz.

Crops (similarity-aligned on the eye centres and mouth centre, 224 x 224):
  loose : head incl. hair and some neck (inter-ocular distance = 0.22 x crop width)
  tight : face interior, hair mostly excluded (inter-ocular distance = 0.36 x crop width)
Each embedding = mean of the original and the horizontally flipped crop.
Run: .venv/bin/python research/methodology/embed.py [--sets ...]
"""
from __future__ import annotations

import argparse
import time

import cv2
import numpy as np

from common import DERIVED, FEAT, ROOT, load_feature

MODELS = {
    "dinov2s": dict(file="dinov2_small.onnx", mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)),
    "siglipb16": dict(file="siglip_b16_vision.onnx", mean=(0.5, 0.5, 0.5), std=(0.5, 0.5, 0.5)),
}
CROPS = {"loose": 0.22, "tight": 0.36}
OUT_SIZE = 224


def aligned_crop(rgb: np.ndarray, lm: np.ndarray, iod_frac: float, size: int = OUT_SIZE) -> np.ndarray:
    L = np.asarray(lm)[:, :2]
    er = L[[33, 133]].mean(0)       # subject right eye (image left)
    el = L[[263, 362]].mean(0)
    mouth = L[[13, 14, 61, 291]].mean(0)
    eye_c = (er + el) / 2
    d = np.linalg.norm(el - er)
    ang = np.arctan2(el[1] - er[1], el[0] - er[0])
    s = iod_frac * size / d
    # target: eye centre at (0.5, 0.40 (loose) / 0.36 (tight)) of the crop
    ty = 0.42 if iod_frac < 0.3 else 0.36
    c, si = np.cos(-ang) * s, np.sin(-ang) * s
    A = np.array([[c, -si, 0.0], [si, c, 0.0]])
    p = A[:, :2] @ eye_c
    A[:, 2] = np.array([0.5 * size, ty * size]) - p
    return cv2.warpAffine(rgb, A, (size, size), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


class Embedder:
    def __init__(self, name: str, threads: int = 2):
        import onnxruntime as ort
        cfg = MODELS[name]
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        self.sess = ort.InferenceSession(str(DERIVED / "models" / cfg["file"]), so, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.outs = [o.name for o in self.sess.get_outputs()]
        self.mean = np.array(cfg["mean"], np.float32)
        self.std = np.array(cfg["std"], np.float32)
        self.name = name

    def __call__(self, crops: np.ndarray) -> np.ndarray:
        x = (crops.astype(np.float32) / 255.0 - self.mean) / self.std
        x = np.transpose(x, (0, 3, 1, 2))
        res = dict(zip(self.outs, self.sess.run(None, {self.inp: x})))
        if "pooler_output" in res:
            v = res["pooler_output"]
            if self.name.startswith("dinov2"):
                # DINOv2: concat CLS (pooler = layernormed CLS) and mean patch token
                v = np.concatenate([v, res["last_hidden_state"][:, 1:].mean(1)], 1)
            return v
        h = res[self.outs[0]]
        if self.name.startswith("dinov2"):
            return np.concatenate([h[:, 0], h[:, 1:].mean(1)], 1)    # CLS + mean patch token
        return h[:, 0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="london_nf,3dsk,london_sf,london_nl3,london_nr3,london_sl3,london_sr3")
    ap.add_argument("--models", default="dinov2s,siglipb16")
    ap.add_argument("--threads", type=int, default=2)
    a = ap.parse_args()
    from aesthetica.io import load_image
    keys = sorted(p.stem for p in FEAT.glob("*.json") if p.stem.split("__")[0] in a.sets.split(","))
    print(len(keys), "images")
    for mname in a.models.split(","):
        emb = Embedder(mname, a.threads)
        for crop_name, frac in CROPS.items():
            outp = DERIVED / f"embeddings_{mname}_{crop_name}.npz"
            have = {}
            if outp.exists():
                z = np.load(outp)
                have = dict(zip(z["keys"].tolist(), z["emb"]))
            todo = [k for k in keys if k not in have]
            t0 = time.time()
            for i, k in enumerate(todo):
                js, arr = load_feature(k)
                if js is None or "landmarks" not in arr:
                    continue
                img = load_image(str(ROOT / js["path"]))
                cr = aligned_crop(img.rgb, arr["landmarks"], frac)
                batch = np.stack([cr, cr[:, ::-1]])
                v = emb(batch).mean(0)
                have[k] = v
                if (i + 1) % 100 == 0:
                    print(mname, crop_name, i + 1, len(todo), f"{(time.time()-t0)/(i+1):.3f}s/img", flush=True)
            ks = sorted(have)
            np.savez_compressed(outp, keys=np.array(ks), emb=np.stack([have[k] for k in ks]))
            print("saved", outp, len(ks), f"{(time.time()-t0)/max(1,len(todo)):.3f}s/img")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "engine"))
    main()
