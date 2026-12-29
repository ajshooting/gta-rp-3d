# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""地図画像 → ビューア用の地図区分 mapmask.js（0=海 1=砂浜 2=地面 3=緑地 4=道路 5=建物）。

例: uv run make_mask.py --atlas atlas.webp --area -2900 700 -1798 200 --out ../viewer/mapmask.js --preview mask.png
添付のひな形の mapmask.js（ロスサントス西部〜中心部: x -2900〜700, y -1798〜200）で足りるときは作り直さなくてよい。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, re, zlib

import cv2
import numpy as np

from minimap import AX, AY, BX, BY

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--atlas", required=True)
ap.add_argument("--area", type=float, nargs=4, required=True, metavar=("X0", "X1", "Y0", "Y1"))
ap.add_argument("--cell", type=float, default=6)
ap.add_argument("--out", required=True)
ap.add_argument("--preview")
ap.add_argument("--check", help="既存の mapmask.js と比べる（同じ範囲・メッシュのとき）")
a = ap.parse_args()
x0, x1, y0, y1 = a.area
W, H = round((x1 - x0) / a.cell), round((y1 - y0) / a.cell)
im, q = cv2.imread(a.atlas).astype(np.float32), 3  # 1マスを 3x3 で調べて多数決
xs, ys = x0 + (np.arange(W * q) + 0.5) * a.cell / q, y1 - (np.arange(H * q) + 0.5) * a.cell / q
p = cv2.remap(im, np.tile((AX * xs + BX - 0.5).astype(np.float32), (H * q, 1)), np.tile((AY * ys + BY - 0.5).astype(np.float32)[:, None], (1, W * q)), cv2.INTER_LINEAR)
b, g, r = p[..., 0], p[..., 1], p[..., 2]
c = np.full(p.shape[:2], 2, np.uint8)  # 灰色（地面）を基本に、色と明るさで分ける
gray, m = p.max(-1) - p.min(-1) < 22, p.mean(-1)
c[gray & (m < 204)] = 5
c[(m >= 229) & (p.max(-1) - p.min(-1) < 40)] = 4
c[(r - b > 30) & (g >= r)] = 3
c[(r - b > 45) & (r > g)] = 1
c[b - r > 22] = 0
votes = np.stack([(c == k).reshape(H, q, W, q).sum((1, 3)) for k in range(6)], -1)
mask = votes.argmax(-1).astype(np.uint8)
print("割合:", {n: f"{(mask == k).mean():.0%}" for k, n in enumerate(("海", "砂浜", "地面", "緑地", "道路", "建物"))})
z = zlib.compressobj(9, zlib.DEFLATED, -15)
b64 = base64.b64encode(z.compress(mask.tobytes()) + z.flush()).decode()
cell = int(a.cell) if a.cell == int(a.cell) else a.cell
with open(a.out, "w") as f:
    f.write(f'// 地図区分マスク（{cell}mメッシュ）: 0=海 1=砂浜 2=地面 3=緑地 4=道路 5=建物\n// GTA V の地図画像（(C) Rockstar Games）から区分だけを抽出したもの（make_mask.py）\n')
    f.write(f'export const MASK = {{ W: {W}, H: {H}, C: {cell}, X0: {x0:g}, Y1: {y1:g}, b64: "{b64}" }};\n')
print(a.out, f"{W}x{H}", f"{len(b64) / 1024:.0f}KB")
if a.preview:
    cv2.imwrite(a.preview, np.array([[150, 110, 60], [140, 220, 235], [205, 205, 205], [90, 160, 90], [60, 60, 60], [130, 130, 160]], np.uint8)[mask])
if a.check:
    o = np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64:\s*"([^"]+)"', open(a.check).read()).group(1)), -15), np.uint8)
    if o.size == mask.size:
        print(f"既存との一致 {(o.reshape(H, W) == mask).mean():.1%}")
