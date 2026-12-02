"""Draw all 478 MediaPipe indices on an image (zoomed crops) for landmark-correspondence verification."""
import sys, cv2, numpy as np
import mp_util as m
src, out = sys.argv[1], sys.argv[2]
rgb = m.load_rgb(src); d = m.detect(rgb); L = d["landmarks"]
x0, y0 = L[:, :2].min(0); x1, y1 = L[:, :2].max(0)
pad = 0.08 * (x1 - x0); x0, y0, x1, y1 = int(x0 - pad), int(y0 - pad), int(x1 + pad), int(y1 + pad)
crop = cv2.cvtColor(rgb[max(0,y0):y1, max(0,x0):x1], cv2.COLOR_RGB2BGR)
S = 2400 / crop.shape[1]
crop = cv2.resize(crop, None, fx=S, fy=S, interpolation=cv2.INTER_CUBIC)
for i, (x, y, z) in enumerate(L):
    p = (int((x - max(0,x0)) * S), int((y - max(0,y0)) * S))
    cv2.circle(crop, p, 3, (0, 255, 255), -1)
    cv2.putText(crop, str(i), (p[0] + 3, p[1] - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 0, 255), 1, cv2.LINE_AA)
cv2.imwrite(out, crop)
print(out, crop.shape)
