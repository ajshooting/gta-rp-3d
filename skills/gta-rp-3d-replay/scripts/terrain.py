# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11", "opencv-python-headless>=4.9", "shapely>=2.0"]
# ///
"""地面の高さ terrain.js を、街の外（山など）まで広げる。床の元データ（約445MB）は要らない。

公開ビューア airupt/gtav-map（MIT）が配っている、粗い街の形（slod1 の区画。1つ約1.3MB）を、上から見た高さに直して使う。今ある terrain.js の範囲の中は、そのまま残す。

  1. 要る区画を調べて落とす:  uv run terrain.py fetch <空のフォルダ> --area -2900 1504 -3504 2700     （x0 x1 y0 y1。大きさを表示してから --yes で落とす）
  2. 作る:                    uv run terrain.py build <フォルダ> --area -2900 1504 -3504 2700 --base ../assets/maps/los-santos/terrain.js --out ../assets/maps/los-santos-north/terrain.js
  3. 地図区分も同じ範囲で:    uv run make_mask.py --atlas atlas.webp --area -2900 1504 -3504 2700 --out ../assets/maps/los-santos-north/mapmask.js

高さは、山の斜面で数m、がけでは十数m ずれる（継ぎ目の帯で、今の terrain.js との差を表示する）。元の形の権利は Rockstar Games にある。
"""
import argparse, base64, json, re, urllib.request, zlib
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ni

import blocks

URL, C = blocks.URL, 12


def need(d, a, base):
    """base の外にかかる区画だけ"""
    L = next(q for q in json.load(open(d / "manifest.json"))["levels"] if q["name"] == "slod1"); s, w = L["tileSize"], L["worldMin"]; box = lambda t: (w + s * t["x"], w + s * t["x"] + s, w + s * t["y"], w + s * t["y"] + s)
    cross = lambda p, q: p[0] < q[1] and p[1] > q[0] and p[2] < q[3] and p[3] > q[2]; inside = lambda p, q: p[0] >= q[0] and p[1] <= q[1] and p[2] >= q[2] and p[3] <= q[3]
    return [t for t in L["tiles"] if cross(box(t), a) and not (base and inside(box(t), base))]


def load(f):
    t = re.search(r'W: (\d+), H: (\d+), C: (\d+), X0: (-?\d+), Y1: (-?\d+), b64: "([^"]+)"', Path(f).read_text()); w, h, c, x, y = map(int, t.groups()[:5])
    return np.cumsum(np.frombuffer(blocks.inflate(t[6]), "<i2").reshape(h, w), 1) / 2 - 20, x, y, c


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("do", choices=("fetch", "build")); ap.add_argument("tiles"); ap.add_argument("--area", type=float, nargs=4, required=True, metavar=("X0", "X1", "Y0", "Y1"))
    ap.add_argument("--base", default=str(Path(__file__).parent.parent / "assets/maps/los-santos/terrain.js")); ap.add_argument("--out"); ap.add_argument("--yes", action="store_true"); a = ap.parse_args(); d = Path(a.tiles); d.mkdir(parents=True, exist_ok=True)
    get = lambda n, o: o.exists() or o.write_bytes(urllib.request.urlopen(urllib.request.Request(URL + n, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read()); get("manifest.json", d / "manifest.json")
    B, bx, by, c = load(a.base); assert c == C, "メッシュは12m"; bb = (bx, bx + B.shape[1] * C, by - B.shape[0] * C, by); T = need(d, a.area, bb)
    if a.do == "fetch":
        print(len(T), "区画", round(sum(t["bytes"] for t in T) / 1e6, 1), "MB")
        for t in T if a.yes else []: get(t["file"], d / Path(t["file"]).name)
        return
    x0 = bx - round((bx - a.area[0]) / C) * C; y1 = by + round((a.area[3] - by) / C) * C; W, H = round((a.area[1] - x0) / C), round((y1 - a.area[2]) / C); blocks.RES = 4; q = C // 4; Z = np.full((H * q, W * q), -1e3, np.float32)
    for t in T:
        f = d / Path(t["file"]).name
        if f.exists(): Z = np.maximum(Z, blocks.top_of((0, f, t["parts"]["near"], (x0, x0 + W * C, y1 - H * C, y1)))[1])
        else: print("!! 区画がありません（先に fetch --yes）:", f.name)
    # マスの角（terrain.js の点）ごとに、まわりの低いほうの高さ。木や建物の上を地面にしない
    Z[Z < -500] = np.nan; P = np.pad(Z, q // 2 + 1, mode="edge"); G = np.stack([P[j + 1 : j + 1 + H * q : q, i + 1 : i + 1 + W * q : q] for j in range(q) for i in range(q)]); hole = np.isnan(G).all(0); G = np.nanpercentile(np.where(np.isnan(G), np.where(hole, -8, np.nan)[None], G), 35, axis=0)
    G = np.where(hole, -8, cv2.GaussianBlur(G.astype(np.float32), (0, 0), 0.7)); i, j = round((bx - x0) / C), round((y1 - by) / C); h, w = min(B.shape[0], H - j), min(B.shape[1], W - i); inb = np.zeros((H, W), bool); inb[j : j + h, i : i + w] = True
    e = (inb & ~ni.binary_erosion(inb, iterations=4)) & ~hole; o = np.zeros((H, W)); o[j : j + h, i : i + w] = B[:h, :w]; v = (G - o)[e]; print(f"継ぎ目の帯での差: 中央値 {np.median(v):+.1f}m、絶対値の中央値 {np.median(abs(v)):.1f}m、90% {np.percentile(abs(v), 90):.1f}m")
    k = np.clip(ni.distance_transform_edt(~inb) / 8, 0, 1); _, (jj, ii) = ni.distance_transform_edt(~inb, return_indices=True); G = np.where(inb, o, G + (1 - k) * np.clip((o - np.where(hole, o, G))[jj, ii], -15, 15) * ~hole)  # 継ぎ目に段を作らない
    D = np.round((np.clip(G, -20, None) + 20) * 2).astype("<i2"); D[:, 1:] = np.diff(D, axis=1); z = zlib.compressobj(9, zlib.DEFLATED, -15); s = base64.b64encode(z.compress(D.astype("<i2").tobytes()) + z.flush()).decode(); Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(f'// 地面の高さ（{C}m間隔・0.5m刻み。GTA V の床の高さを参考にした数値。街の外は、terrain.py が粗い形から足した所）\nexport const TERRAIN = {{ W: {W}, H: {H}, C: {C}, X0: {x0}, Y1: {y1}, b64: "{s}" }};\n'); print(a.out, f"{W}x{H}", len(s) // 1024, "KB")


if __name__ == "__main__":
    main()
