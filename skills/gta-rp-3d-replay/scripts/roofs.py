# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11", "opencv-python-headless>=4.9"]
# ///
"""歩ける床のデータ → 建物の屋根の高さ roofs.js（3mメッシュ）。

例: uv run roofs.py --atlas atlas.webp --nav ../assets/maps/los-santos/navgrid.npz --terrain ../assets/maps/los-santos/terrain.js \
      --area -2900 1498 -3498 600 --out ../assets/maps/los-santos/roofs.js

建物の形は、地図画像の「建物」の色と、地面より高い屋外の床から決める。高さは、そのマスでいちばん高い屋外の床。
床のデータに屋根が無いマスは、同じ建物の中でいちばん近い屋根から移す（45m まで）。それも無ければ「高さ不明」のまま残し、ビューアが仮の高さで描く。

navgrid.npz の読み方: meta = X0, X1, Y0, Y1, マスの大きさ, 横のマス数。k = (行*横+列)*1024 + 高さ*2+100（小さい順）。f の 1 = 室内。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, re, zlib

import cv2
import numpy as np
from scipy import ndimage as ni

from minimap import AX, AY, BX, BY

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--atlas", required=True); ap.add_argument("--nav", required=True); ap.add_argument("--terrain", required=True)
ap.add_argument("--area", type=float, nargs=4, required=True, metavar=("X0", "X1", "Y0", "Y1")); ap.add_argument("--out", required=True); ap.add_argument("--preview")
a = ap.parse_args(); x0, x1, y0, y1 = a.area; C = 3; W, H = round((x1 - x0) / C), round((y1 - y0) / C)
inflate = lambda s: zlib.decompress(base64.b64decode(s), -15)

# 地図画像の色で「建物」（make_mask.py と同じ見分け方。画像は1画素が約3mなので、これより細かくはならない）
im = cv2.imread(a.atlas).astype(np.float32); xs, ys = x0 + (np.arange(W * 3) + 0.5) * C / 3, y1 - (np.arange(H * 3) + 0.5) * C / 3
p = cv2.remap(im, np.tile((AX * xs + BX - 0.5).astype(np.float32), (H * 3, 1)), np.tile((AY * ys + BY - 0.5).astype(np.float32)[:, None], (1, W * 3)), cv2.INTER_LINEAR)
sp, m = p.max(-1) - p.min(-1), p.mean(-1); b = (sp < 22) & (m < 204) & ~(p[..., 0] - p[..., 2] > 22)
bld = b.reshape(H, 3, W, 3).sum((1, 3)) >= 5

# 地面と、いちばん高い屋外の床
t = re.search(r'W: (\d+), H: (\d+), C: (\d+), X0: (-?\d+), Y1: (-?\d+), b64: "([^"]+)"', open(a.terrain).read()); tw, th, tc, tx, ty = map(int, t.groups()[:5])
G = np.cumsum(np.frombuffer(inflate(t[6]), "<i2").reshape(th, tw).astype(int), 1) / 2 - 20
def ground(x, y):
    i, j = np.clip((x - tx) / tc, 0, tw - 1.001), np.clip((ty - y) / tc, 0, th - 1.001); u, v = i - np.floor(i), j - np.floor(j); i, j = i.astype(int), j.astype(int)
    return (G[j, i] * (1 - u) + G[j, i + 1] * u) * (1 - v) + (G[j + 1, i] * (1 - u) + G[j + 1, i + 1] * u) * v
n = np.load(a.nav); nx, _, ny, _, nc, nw = n["meta"]; c, z = np.divmod(n["k"].astype(np.int64), 1024); z = (z - 100) / 2 + 0.25; r, q = np.divmod(c, int(nw)); x, y = nx + (q + 0.5) * nc, ny + (r + 0.5) * nc
i, j = ((x - x0) // C).astype(int), ((y1 - y) // C).astype(int); ok = (i >= 0) & (i < W) & (j >= 0) & (j < H) & ((n["f"].astype(int) & 5) == 0) & (z - ground(x, y) > 3)
top = np.full((H, W), -1e3, np.float32); np.maximum.at(top, (j[ok], i[ok]), z[ok])
have = top > -500; near = ni.binary_dilation(bld, iterations=2)  # 橋や高架を建物にしないよう、建物の色のすぐそばだけ
foot = ni.binary_closing(bld | (have & near), iterations=1) | bld; have &= foot
lab, k = ni.label(foot, np.ones((3, 3))); hole = foot & ~have; done = np.zeros_like(foot)
for s, box in enumerate(ni.find_objects(lab), 1):  # 屋根の抜けは、同じ建物のいちばん近い屋根から
    L = lab[box] == s; h = have[box] & L
    if not h.any(): continue
    d, (jj, ii) = ni.distance_transform_edt(~h, return_indices=True); f = L & ~h & (d * C <= 45); T = top[box]; T[f] = T[jj, ii][f]; done[box] |= f
known = have | done; foot = known | ni.binary_opening(foot & ~known, np.ones((4, 4)))  # 高さの分からない細い帯（高速道路の間など）は建物ではない
v = np.where(foot, 1, 0).astype(int); v[known] = np.clip(np.round((top[known] + 20) * 2), 2, 2000)
d = np.diff(v, axis=1, prepend=0).astype("<i2"); e = zlib.compressobj(9, zlib.DEFLATED, -15); s = base64.b64encode(e.compress(d.tobytes()) + e.flush()).decode()
open(a.out, "w").write(f"// 建物の屋根の高さ（{C}mメッシュ。roofs.py が作る）。0=建物なし 1=高さ不明 それ以外=(高さ+20)*2\n// GTA V の歩ける床の高さを参考にした数値と、地図画像（(C) Rockstar Games）の建物の区分から\nexport const ROOFS = {{ W: {W}, H: {H}, C: {C}, X0: {x0:g}, Y1: {y1:g}, b64: \"{s}\" }};\n")
B = foot.sum(); print(f"{W}x{H} 建物 {B}マス 屋根を測れた {have.sum() / B:.0%} 近くの屋根から {done.sum() / B:.0%} 不明 {(foot & ~known).sum() / B:.0%} {len(s) // 1024}KB")
if a.preview: cv2.imwrite(a.preview, cv2.applyColorMap(np.clip(np.where(known, (top - ground(*np.meshgrid(x0 + (np.arange(W) + .5) * C, y1 - (np.arange(H) + .5) * C))) * 3, 0), 0, 255).astype(np.uint8), cv2.COLORMAP_VIRIDIS) * (v[..., None] > 1) + np.uint8([[[60, 60, 200]]]) * (v[..., None] == 1))
