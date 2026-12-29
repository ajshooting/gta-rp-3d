# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""針の高度計（赤い長針・1周=1000m）のシート画像 → 高度の列（JSON）。

例: uv run altimeter.py --sheet d1.png d2.png --cell 120x59 --cols 10 --rows 14 --n 277 --t0 1020 \
      --center 0.243 0.49 --radius 0.235 --out out/alice.alt.json
center / radius は、計器のコマの幅・高さに対する割合（radius は幅に対する割合）。数字表示の計器は、目で読んで同じ形のJSONにする。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json

import cv2
import numpy as np

from minimap import cells


def polar(c, cx, cy, r):
    u = c.astype(np.float32)
    red = np.clip(u[..., 2] - np.maximum(u[..., 0], u[..., 1]) * 1.12 - 12, 0, 120)
    th, rr = np.radians(np.arange(360)), np.arange(0.15, 0.92, 0.05) * r
    return cv2.remap(red, (cx + np.outer(rr, np.sin(th))).astype(np.float32), (cy - np.outer(rr, np.cos(th))).astype(np.float32), cv2.INTER_LINEAR)


def peak(p):
    q = np.convolve(np.r_[p[-6:], p, p[:6]], np.ones(5) / 5, "same")[6:-6]
    i = int(q.argmax())
    w = [(k, p[(i + k) % 360]) for k in range(-7, 8)]
    return (i + sum(k * v for k, v in w) / (sum(v for _, v in w) + 1e-6)) % 360, float(q[i])


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--sheet", nargs="+", required=True)
ap.add_argument("--cell", required=True)
ap.add_argument("--cols", type=int, default=10)
ap.add_argument("--rows", type=int, default=14)
ap.add_argument("--n", type=int, required=True)
ap.add_argument("--skip", type=int, default=0)
ap.add_argument("--t0", type=float, required=True)
ap.add_argument("--step", type=float, default=5)
ap.add_argument("--center", type=float, nargs=2, required=True)
ap.add_argument("--radius", type=float, required=True)
ap.add_argument("--min", type=float, default=4, help="針の赤さの下限。読めないコマを捨てる")
ap.add_argument("--max-alt", type=float, default=430, help="これより高い値は読み違いとして捨てる")
ap.add_argument("--out", required=True)
a = ap.parse_args()
w, h = (float(v) for v in a.cell.split("x"))
A = {}
for i, c in enumerate(cells(a.sheet, a.cols, w, h, a.rows, a.n, a.skip)):
    if c is None:
        continue
    q = polar(c, a.center[0] * c.shape[1], a.center[1] * c.shape[0], a.radius * c.shape[1])
    deg, s = peak(q[10:15].mean(0))  # 長針は先端の側だけを見る
    alt = (deg if deg < 330 else deg - 360) / 0.36
    if s >= a.min and alt < a.max_alt:
        A[i] = round(max(0.0, float(alt)), 1)
json.dump({"t0": a.t0, "step": a.step, "alt": A}, open(a.out, "w"))
print(f"{a.out}: {len(A)}/{a.n} コマ")
print(" ".join(f"{int((a.t0 + a.step * i) % 3600 // 60):02d}:{int((a.t0 + a.step * i) % 60):02d}={v:.0f}" for i, v in list(A.items())[:: max(1, len(A) // 40)]))
