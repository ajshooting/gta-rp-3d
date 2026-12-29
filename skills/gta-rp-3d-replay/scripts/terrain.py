# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11", "opencv-python-headless>=4.9", "shapely>=2.0"]
# ///
"""地面の高さ terrain.js を、街の外（山など）まで広げる。床の元データ（約445MB）は要らない。

公開ビューア airupt/gtav-map（MIT）が配っている、粗い街の形（slod1 の区画。1つ約0.7MB）を、上から見た高さに直して使う。今ある terrain.js の範囲の中は、そのまま残す。

  1. 要る区画を調べて落とす:  uv run terrain.py fetch <空のフォルダ> --area -2900 1504 -3504 2700     （x0 x1 y0 y1。大きさを表示してから --yes で落とす）
     地図の全体のように広いときは、人が通る所だけ --fine X0 X1 Y0 Y1 で細かくし、ほかは slod2 にすると半分ほどで済む（1 と 2 の両方に同じ --fine を書く）
  2. 作る:                    uv run terrain.py build <フォルダ> --area -2900 1504 -3504 2700 --base ../assets/maps/los-santos/terrain.js --out ../assets/maps/los-santos-north/terrain.js
  3. 地図区分も同じ範囲で:    uv run make_mask.py --atlas atlas.webp --area -2900 1504 -3504 2700 --out ../assets/maps/los-santos-north/mapmask.js

街の外の橋（鉄橋など）は、場面の decks.js に中心線を書いてから、--decks で渡して作り直す。

高さは、山の斜面で数m、がけでは十数m ずれる（継ぎ目の帯で、今の terrain.js との差を表示する）。元の形の権利は Rockstar Games にある。
"""
import argparse, base64, json, math, multiprocessing, re, urllib.request, zlib
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ni

import blocks
from win import HOW

URL, C = blocks.URL, 12


def res4(): blocks.RES = 4  # 子（top_of）にも同じ細かさを伝える


def need(d, a, base, fine=()):
    """base の外にかかる区画 → [(区画, ファイル名)]。fine があれば、その四角の中だけ slod1、ほかは さらに粗い slod2"""
    M = {q["name"]: q for q in json.load(open(d / "manifest.json"))["levels"]}; o, have = [], []
    cross = lambda p, q: p[0] < q[1] and p[1] > q[0] and p[2] < q[3] and p[3] > q[2]; inside = lambda p, q: p[0] >= q[0] and p[1] <= q[1] and p[2] >= q[2] and p[3] <= q[3]
    for lv in ("slod1", "slod2") if fine else ("slod1",):
        s, w = M[lv]["tileSize"], M[lv]["worldMin"]
        for t in M[lv]["tiles"]:
            b = (w + s * t["x"], w + s * t["x"] + s, w + s * t["y"], w + s * t["y"] + s)
            if not cross(b, a) or (base and inside(b, base)) or (lv == "slod1" and fine and not any(cross(b, f) for f in fine)): continue
            if lv == "slod2":  # 範囲の中が、もう base と slod1 で埋まっている（か海）なら要らない
                P = [(x, y) for x in np.arange(b[0] + 32, b[1], 64) for y in np.arange(b[2] + 32, b[3], 64) if a[0] < x < a[1] and a[2] < y < a[3] and t["min"][0] < x < t["max"][0] and t["min"][1] < y < t["max"][1]]
                if all(any(q[0] <= x <= q[1] and q[2] <= y <= q[3] for q in [*have, *([base] if base else [])]) for x, y in P): continue
            else: have.append(b)
            o.append((t, lv + "_" + Path(t["file"]).name))
    return o


def load(f):
    t = re.search(r'W: (\d+), H: (\d+), C: (\d+), X0: (-?\d+), Y1: (-?\d+), b64: "([^"]+)"', Path(f).read_text()); w, h, c, x, y = map(int, t.groups()[:5])
    return np.cumsum(np.frombuffer(blocks.inflate(t[6]), "<i2").reshape(h, w), 1) / 2 - 20, x, y, c


def under(G, x0, y1, files):
    """橋の下の地面。粗い形では橋の路面まで地面に入り、川の中に土手のような盛り上がりができる。橋の両側の高さをつないだ線より上に出ている所を、その線まで下げる"""
    at = lambda q: float(ni.map_coordinates(G, [[(y1 - q[1]) / C], [(q[0] - x0) / C]], order=1, mode="nearest")[0]); o = G.copy()
    for d in (d for f in files for d in json.loads(re.search(r"DECKS = (\[.*\]);", re.sub(r"//.*", "", Path(f).read_text()), re.S)[1])):
        L = np.array(d["pts"], float); A, V = L[:-1], np.diff(L, axis=0); r = d["w"] / 2 + C; n = 0
        for j in range(max(0, int((y1 - L[:, 1].max() - r) / C)), min(G.shape[0], int((y1 - L[:, 1].min() + r) / C) + 1)):
            for i in range(max(0, int((L[:, 0].min() - r - x0) / C)), min(G.shape[1], int((L[:, 0].max() + r - x0) / C) + 1)):
                p = np.array((x0 + i * C, y1 - j * C)); u = np.clip(((p - A[:, :2]) * V[:, :2]).sum(1) / (V[:, :2] ** 2).sum(1), 0, 1); Q = A + V * u[:, None]; w = np.hypot(*(Q[:, :2] - p).T); k = int(w.argmin())
                if w[k] > r: continue
                m = np.array((-V[k, 1], V[k, 0])) / np.hypot(*V[k, :2]); g = np.interp((p - Q[k, :2]) @ m, (-r - C, r + C), [at(Q[k, :2] + e * m * (r + C)) for e in (-1, 1)])
                if Q[k, 2] - g > 4 and G[j, i] > g: o[j, i] = g; n += 1
        print("橋の下をならした:", d["name"], n, "マス")
    return o


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("do", choices=("fetch", "build")); ap.add_argument("tiles"); ap.add_argument("--area", type=float, nargs=4, required=True, metavar=("X0", "X1", "Y0", "Y1"))
    ap.add_argument("--base", default=str(Path(__file__).parent.parent / "assets/maps/los-santos/terrain.js")); ap.add_argument("--fine", type=float, nargs=4, action="append", default=[], metavar=("X0", "X1", "Y0", "Y1"), help="ここだけ slod1、ほかは さらに粗い slod2 にする（何度でも書ける。広い範囲を小さく落とすとき）"); ap.add_argument("--mask", help="mapmask.js。落とさなかった区画の陸を、となりの高さで埋める"); ap.add_argument("--decks", nargs="*", default=[], help="場面の decks.js。橋の下の地面が、橋の路面まで盛り上がるのを直す"); ap.add_argument("--out"); ap.add_argument("--yes", action="store_true"); a = ap.parse_args(); d = Path(a.tiles); d.mkdir(parents=True, exist_ok=True)
    # 木の形は使わないので、ファイルの前のほう（地面と建物）だけを落とす
    size = lambda t: sum(t["parts"]["near"]); get = lambda n, o, k=0: o.exists() or o.write_bytes(urllib.request.urlopen(urllib.request.Request(URL + n, headers={"User-Agent": "Mozilla/5.0", **({"Range": f"bytes=0-{k - 1}"} if k else {})}), timeout=120).read()); get("manifest.json", d / "manifest.json")
    B, bx, by, c = load(a.base); assert c == C, "メッシュは12m"; bb = (bx, bx + B.shape[1] * C, by - B.shape[0] * C, by); T = need(d, a.area, bb, a.fine)
    if a.do == "fetch":
        print(len(T), "区画", round(sum(size(t) for t, _ in T) / 1e6, 1), "MB")
        for t, n in T if a.yes else []: get(t["file"], d / n, size(t))
        return
    x0 = bx - round((bx - a.area[0]) / C) * C; y1 = by + round((a.area[3] - by) / C) * C; W, H = round((a.area[1] - x0) / C), round((y1 - a.area[2]) / C); blocks.RES = 4; q = C // 4; Z = np.full((H * q, W * q), -1e3, np.float32)
    K, I = {}, []
    for t, n in T:  # 区画ごとの四角だけを作って、はめこむ
        if not (d / n).exists(): print("!! 区画がありません（先に fetch --yes）:", n); continue
        g = lambda v, f: f((v) / C); i0, i1 = max(0, g(t["min"][0] - x0, math.floor)), min(W, g(t["max"][0] - x0, math.ceil)); j0, j1 = max(0, g(y1 - t["max"][1], math.floor)), min(H, g(y1 - t["min"][1], math.ceil))
        if i1 > i0 and j1 > j0: I.append((n.split("_")[0], i0 * q, j0 * q, (0, d / n, t["parts"]["near"], (x0 + i0 * C, x0 + i1 * C, y1 - j1 * C, y1 - j0 * C))))
    with multiprocessing.get_context(HOW).Pool(2, res4) as pool:
        for (lv, i, j, _), (_, z) in zip(I, pool.imap(blocks.top_of, [v[3] for v in I])): k = K.setdefault(lv, Z.copy())[j : j + z.shape[0], i : i + z.shape[1]]; np.maximum(k, z, out=k)
    for q1 in ("slod1", "slod2"): Z = np.where(Z < -500, K.get(q1, Z), Z)  # 細かいほうを先に使い、空いた所だけ粗いほうで埋める
    # マスの角（terrain.js の点）ごとに、まわりの低いほうの高さ。木や建物の上を地面にしない
    Z[Z < -500] = np.nan; P = np.pad(Z, q // 2 + 1, mode="edge"); G = np.stack([P[j + 1 : j + 1 + H * q : q, i + 1 : i + 1 + W * q : q] for j in range(q) for i in range(q)]); hole = np.isnan(G).all(0); G = np.nanpercentile(np.where(np.isnan(G), np.where(hole, -8, np.nan)[None], G), 35, axis=0)
    if a.mask:  # 地図では陸なのに高さが無い所（落とさなかった端の区画）。沈んで見えないよう、いちばん近い陸の高さを写す
        t = open(a.mask).read(); w, h, k, X, Y = (float(re.search(rf"\b{n}: (-?[\d.]+)", t)[1]) for n in ("W", "H", "C", "X0", "Y1")); m = np.frombuffer(blocks.inflate(re.search(r'b64: "([^"]+)"', t)[1]), np.uint8).reshape(int(h), int(w))
        land = m[np.clip(((Y - y1 + (np.arange(H) + 0.5) * C) / k).astype(int), 0, int(h) - 1)[:, None], np.clip(((x0 - X + (np.arange(W) + 0.5) * C) / k).astype(int), 0, int(w) - 1)[None]] > 0
        i, j = round((bx - x0) / C), round((y1 - by) / C); land[max(j, 0) : max(j + B.shape[0], 0), max(i, 0) : max(i + B.shape[1], 0)] = False  # base の中は、あとで base の高さになる
        lo = hole & land; _, (jj, ii) = ni.distance_transform_edt(hole | (G < 0.5), return_indices=True); G = np.where(lo, G[jj, ii], G); hole = hole & ~lo; print("となりの高さで埋めた陸:", int(lo.sum()), "マス")
    G = np.where(hole, -8, cv2.GaussianBlur(G.astype(np.float32), (0, 0), 0.7)); i, j = round((bx - x0) / C), round((y1 - by) / C); h, w = min(B.shape[0], H - j), min(B.shape[1], W - i); inb = np.zeros((H, W), bool); inb[j : j + h, i : i + w] = True
    e = (inb & ~ni.binary_erosion(inb, iterations=4)) & ~hole; o = np.zeros((H, W)); o[j : j + h, i : i + w] = B[:h, :w]; v = (G - o)[e]; print(f"継ぎ目の帯での差: 中央値 {np.median(v):+.1f}m、絶対値の中央値 {np.median(abs(v)):.1f}m、90% {np.percentile(abs(v), 90):.1f}m")
    k = np.clip(ni.distance_transform_edt(~inb) / 8, 0, 1); _, (jj, ii) = ni.distance_transform_edt(~inb, return_indices=True); G = np.where(inb, o, G + (1 - k) * np.clip((o - np.where(hole, o, G))[jj, ii], -15, 15) * ~hole)  # 継ぎ目に段を作らない
    G = under(G, x0, y1, a.decks)
    D = np.round((np.clip(G, -20, None) + 20) * 2).astype("<i2"); D[:, 1:] = np.diff(D, axis=1); z = zlib.compressobj(9, zlib.DEFLATED, -15); s = base64.b64encode(z.compress(D.astype("<i2").tobytes()) + z.flush()).decode(); Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(f'// 地面の高さ（{C}m間隔・0.5m刻み。GTA V の床の高さを参考にした数値。街の外は、terrain.py が粗い形から足した所）\nexport const TERRAIN = {{ W: {W}, H: {H}, C: {C}, X0: {x0}, Y1: {y1}, b64: "{s}" }};\n'); print(a.out, f"{W}x{H}", len(s) // 1024, "KB")


if __name__ == "__main__":
    main()
