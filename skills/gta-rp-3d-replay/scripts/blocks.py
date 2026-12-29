# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11", "opencv-python-headless>=4.9", "shapely>=2.0"]
# ///
"""建物を、壁がまっすぐな多角形の柱にする → blocks.js（ビューアの建物の形）。

細かく作る範囲は、公開ビューア airupt/gtav-map（MIT）が配っている街の形（near の区画。1つ約3MB）を、50cm間隔の「上から見た高さ」に直して使う。
それ以外の街は、roofs.js（3m間隔）の輪郭をまっすぐな線に直すだけなので、何も落とさなくてよい。

  1. 要る区画を調べて落とす:  uv run blocks.py fetch tiles --area -630 -235 620 --area 0 -680 620     （中心x 中心y 半径m。大きさを表示してから --yes で落とす）
  2. 作る:                    uv run blocks.py build tiles --maps ../assets/maps/los-santos --area -630 -235 620 --area 0 -680 620
  3. 後から1か所足す:         uv run blocks.py add tiles --maps ../assets/maps/los-santos --area -165 -2400 560     （今の blocks.js を読み、その円の中だけ差しかえる。前の範囲の区画は要らない）
  4. 街の外の施設を足す:      uv run blocks.py add tiles --maps ../assets/maps/los-santos --area 2511 -385 90 --wide ../assets/maps/san-andreas --only 2450 2600 -458 -270     （roofs.js が無い山や海辺。--only は木や崖を除くために必ず書く）

blocks.js には、自分で引き直した輪郭（10cm単位）と高さだけを入れる。元の形や模様は入れない。元の形の権利は Rockstar Games にある。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, gzip, json, math, os, re, struct, sys, urllib.request, zlib
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ni
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import Polygon

URL = "https://cdn.airupt.dev/gtav/map/v5/"
RES, MIN_H = 0.5, 2.5  # 細かい範囲の間隔 m、これより低い物は建物にしない
inflate = lambda s: zlib.decompress(base64.b64decode(s), -15)


# ---------------------------------------------------------------- 落とす・読む
def near_tiles(d, areas):
    m = json.load(open(d / "manifest.json")); L = next(q for q in m["levels"] if q["name"] == "near"); s, w = L["tileSize"], L["worldMin"]
    hit = lambda t: any(math.hypot(max(w + s * t["x"] - x, 0, x - w - s * t["x"] - s), max(w + s * t["y"] - y, 0, y - w - s * t["y"] - s)) < r for x, y, r in areas)
    return [t for t in L["tiles"] if hit(t)]


def fetch(a):
    d = Path(a.tiles); d.mkdir(parents=True, exist_ok=True)
    get = lambda n, o: o.exists() or o.write_bytes(urllib.request.urlopen(urllib.request.Request(URL + n, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read())
    get("manifest.json", d / "manifest.json"); T = near_tiles(d, a.area); print(len(T), "区画", round(sum(t["bytes"] for t in T) / 1e6), "MB")
    for t in T if a.yes else []:
        get(t["file"], d / Path(t["file"]).name)


def triangles(path, part):
    """GTN1（airupt/gtav-map の形式）から、不透明な面の三角形だけを読む"""
    b = open(path, "rb").read(); b = b[part[0]:part[0] + part[1]]; b = gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b; assert b[:4] == b"GTN1"
    ver, = struct.unpack_from("<I", b, 4); o, st = struct.unpack_from("<3f", b, 8), struct.unpack_from("<3f", b, 20); mats, nc = struct.unpack_from("<2I", b, 32); p = 40
    cl = [struct.unpack_from("<3I", b, p + 12 * i) for i in range(nc)]; p += 12 * nc + mats * (20 if ver >= 10 else 16 if ver == 9 else 15) * 16 + sum(40 * c[2] for c in cl)
    if ver >= 8:
        p += 16
        for _ in cl: p += 4 + 28 * struct.unpack_from("<I", b, p)[0]
    p += 12; p += 8 + 20 * struct.unpack_from("<I", b, p)[0]; x, = struct.unpack_from("<I", b, p); p += 4 + x + -x % 4
    n, m, _ = cl[0]; plane = lambda at, cnt, w: np.frombuffer(b, np.uint8, cnt * w, at).reshape(w, cnt).T.copy().view({2: "<u2", 4: "<i4"}[w]).ravel(); pad = lambda v: v + -v % 4
    q = np.cumsum(plane(p, 3 * n, 2).reshape(3, n).astype(np.int64), 1) & 0xFFFF; p += pad(6 * n) + pad(3 * n) + 4 * 4 * n + pad(2 * n)
    return np.stack([o[i] + q[i] * st[i] for i in range(3)], 1)[np.cumsum(plane(p, m, 4).astype(np.int64)).reshape(-1, 3)]


def top_of(job):
    """三角形 → 上から見た、いちばん高い面の高さ"""
    n, path, part, (x0, x1, y0, y1) = job; T = triangles(path, part); W, H = round((x1 - x0) / RES), round((y1 - y0) / RES); Z = np.full((H, W), -1e3, np.float32)
    T = T[(T[:, :, 0].max(1) > x0) & (T[:, :, 0].min(1) < x1) & (T[:, :, 1].max(1) > y0) & (T[:, :, 1].min(1) < y1)]
    N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); k = np.abs(N[:, 2]) > 1e-4; T, N = T[k], N[k]; P = np.stack([(T[:, :, 0] - x0) / RES - 0.5, (y1 - T[:, :, 1]) / RES - 0.5], -1)
    for p, t, v in zip(P, T, N):
        a, b = np.maximum(np.ceil(p.min(0)).astype(int), 0), np.minimum(np.floor(p.max(0)).astype(int), [W - 1, H - 1])
        if (b < a).any(): continue
        X, Y = np.meshgrid(np.arange(a[0], b[0] + 1), np.arange(a[1], b[1] + 1)); s = np.stack([(p[j, 0] - p[i, 0]) * (Y - p[i, 1]) - (p[j, 1] - p[i, 1]) * (X - p[i, 0]) for i, j in ((0, 1), (1, 2), (2, 0))])
        k = (s >= -1e-6).all(0) | (s <= 1e-6).all(0)
        if not k.any(): continue
        z = t[0, 2] - (v[0] * (x0 + (X + 0.5) * RES - t[0, 0]) + v[1] * (y1 - (Y + 0.5) * RES - t[0, 1])) / v[2]; w = Z[a[1]:b[1] + 1, a[0]:b[0] + 1]; w[k] = np.maximum(w[k], np.clip(z, t[:, 2].min(), t[:, 2].max())[k])
    return n, Z


class Maps:
    """地面の高さ・屋根の高さ（3m）・道路・歩ける床"""
    def __init__(self, d):
        t = re.search(r'W: (\d+), H: (\d+), C: (\d+), X0: (-?\d+), Y1: (-?\d+), b64: "([^"]+)"', open(d / "terrain.js").read()); w, h, self.tc, self.tx, self.ty = map(int, t.groups()[:5]); self.G = np.cumsum(np.frombuffer(inflate(t[6]), "<i2").reshape(h, w).astype(int), 1) / 2 - 20
        s = open(d / "roofs.js").read(); w, h, self.rc, self.rx, self.ry = (int(re.search(rf"\b{k}: (-?\d+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1")); self.R = np.cumsum(np.frombuffer(inflate(re.search(r'b64: "([^"]+)"', s)[1]), "<i2").reshape(h, w).astype(int), 1)
        s = open(d / "mapmask.js").read(); w, h, c, x, y = (float(re.search(rf"\b{k}: (-?[\d.]+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1")); m = np.frombuffer(inflate(re.search(r'b64: "([^"]+)"', s)[1]), np.uint8).reshape(int(h), int(w)); self.m, self.mc, self.mx, self.my = m, c, x, y
        n = np.load(d / "navgrid.npz"); nx, _, ny, _, nc, nw = n["meta"]; c, z = np.divmod(n["k"].astype(np.int64), 1024); r, q = np.divmod(c, int(nw)); k = (n["f"].astype(int) & 5) == 0; self.nav = np.stack([nx + (q + 0.5) * nc, ny + (r + 0.5) * nc, (z - 100) / 2 + 0.25], 1)[k]

    def road(self, x, y):
        return self.m[np.clip(((self.my - y) / self.mc).astype(int), 0, len(self.m) - 1), np.clip(((x - self.mx) / self.mc).astype(int), 0, self.m.shape[1] - 1)] == 4

    def ground(self, x, y):
        G = self.G; i, j = np.clip((x - self.tx) / self.tc, 0, G.shape[1] - 1.001), np.clip((self.ty - y) / self.tc, 0, G.shape[0] - 1.001); u, v = i % 1, j % 1; i, j = np.asarray(i).astype(int), np.asarray(j).astype(int)
        return (G[j, i] * (1 - u) + G[j, i + 1] * u) * (1 - v) + (G[j + 1, i] * (1 - u) + G[j + 1, i + 1] * u) * v


# ---------------------------------------------------------------- 形にする
class Wide(Maps):
    """細かい街（los-santos）の外。roofs.js も歩ける床のデータも無いので、島全体の地図（san-andreas）の地面だけを使う"""
    def __init__(self, d):
        t = re.search(r'W: (\d+), H: (\d+), C: (\d+), X0: (-?\d+), Y1: (-?\d+), b64: "([^"]+)"', open(d / "terrain.js").read()); w, h, self.tc, self.tx, self.ty = map(int, t.groups()[:5]); self.G = np.cumsum(np.frombuffer(inflate(t[6]), "<i2").reshape(h, w).astype(int), 1) / 2 - 20
        s = open(d / "mapmask.js").read(); w, h, self.mc, self.mx, self.my = (float(re.search(rf"\b{k}: (-?[\d.]+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1")); self.m = np.frombuffer(inflate(re.search(r'b64: "([^"]+)"', s)[1]), np.uint8).reshape(int(h), int(w))
        self.nav = np.zeros((0, 3)); self.R, self.rc, self.rx, self.ry = np.zeros((1, 1)), 6, 0, 0


def segments(Z, B, step, small):
    """高さがなめらかに続く所を1つの屋根にまとめる。小さい物（手すり・室外機・アンテナ）は、まわりの屋根に入れる。屋根より低い小物（日よけ・ひさし・植木）は、縁をでこぼこにするので捨てる"""
    H, W = Z.shape; I = np.arange(H * W).reshape(H, W); e = [(I[:, :-1][k], I[:, 1:][k]) for k in [B[:, :-1] & B[:, 1:] & (np.abs(np.diff(Z, axis=1)) < step)]] + [(I[:-1][k], I[1:][k]) for k in [B[:-1] & B[1:] & (np.abs(np.diff(Z, axis=0)) < step)]]
    p, q = (np.concatenate(v) for v in zip(*e)); _, L = connected_components(coo_matrix((np.ones(len(p), np.int8), (p, q)), (H * W, H * W)), False); L = L.reshape(H, W); _, L = np.unique(np.where(B, L, -1), return_inverse=True); L = L.reshape(H, W)
    n = np.bincount(L.ravel()); big = n >= small; big[0] = False; keep = big[L]
    d, (jj, ii) = ni.distance_transform_edt(~keep, return_indices=True); L = np.where(keep, L, np.where(B & (d <= 8) & (Z > Z[jj, ii] - 2.5), L[jj, ii], 0)); return np.unique(L, return_inverse=True)[1].reshape(H, W)


def straight(c, eps):
    """でこぼこの輪郭 → まっすぐな辺。辺ごとに、輪郭の点へ直線を当て直して、角はその交点にする"""
    c = c[:, 0].astype(float); k = cv2.approxPolyDP(c.astype(np.float32)[:, None], eps, True)[:, 0]
    if len(k) < 3: return None
    at = sorted({int(np.argmin(((c - q) ** 2).sum(1))) for q in k}); m = len(at); L = []
    for a, b in zip(at, at[1:] + [at[0] + len(c)]):
        q = c[np.arange(a, b + 1) % len(c)]; t = max(1, len(q) // 10); r = q[t:-t] if len(q) - 2 * t >= 4 else q; o = r.mean(0); L.append((o, np.linalg.svd(r - o, full_matrices=False)[2][0] if len(r) > 1 else np.array([1.0, 0])))
    P = []
    for i in range(m):
        (o, u), (w, v), v0 = L[i - 1], L[i], c[at[i]]; x = u[0] * v[1] - u[1] * v[0]
        if abs(x) > 0.3: s = ((w - o)[0] * v[1] - (w - o)[1] * v[0]) / x; q = o + s * u; v0 = q if np.hypot(*(q - v0)) < 2.5 * eps else v0
        P.append(v0)
    return np.array(P)


def outline(M, eps):
    """1つの屋根の形（True のマス）→ [外側, 穴…]（単位はマス）"""
    M = np.kron(np.pad(M, 1).astype(np.uint8), np.ones((2, 2), np.uint8)); C, h = cv2.findContours(M, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE); out = []
    for i, c in enumerate(C):
        if h[0][i][3] >= 0: continue
        r = straight(c, eps * 2); j, holes = h[0][i][2], []
        if r is None: continue
        while j >= 0:
            q = straight(C[j], eps * 2); j = h[0][j][0]; holes += [] if q is None or Polygon(q).area < 60 else [q]
        g = Polygon(r).buffer(0)
        for q in holes: g = g.difference(Polygon(q).buffer(0))
        g = g.buffer(0.5, join_style="mitre", mitre_limit=2)  # 輪郭の点はマスの真ん中を通るので、その半マスぶん
        out += [[(np.array(w.coords)[:-1] + 0.5) / 2 - 1 for w in (p.exterior, *p.interiors)] for p in (g.geoms if hasattr(g, "geoms") else [g]) if p.area > 16]
    return out


def shapes(job):
    """建物1棟（つながった屋根の集まり）→ 柱の一覧"""
    Z, L, F, U, gnd, x0, y1, res, eps, bid = job; out = []; top = {}
    for s in np.unique(L[L > 0]):
        m = L == s; j, i = np.nonzero(m); z = Z[m]; A = np.stack([i - i.mean(), j - j.mean(), np.ones(len(i))], 1); w = np.ones(len(z), bool)
        for _ in range(3): p = np.linalg.lstsq(A[w], z[w], rcond=None)[0]; r = np.abs(A @ p - z); w = r <= max(0.4, 1.5 * np.median(r))
        flat = float(np.median(z)); slope = math.hypot(p[0], p[1]) / res; ok = slope > 0.04 and len(z) * res * res > 40 and np.percentile(r, 85) < 0.5 and np.median(np.abs(z - flat)) > 0.35
        u = U[m]; k = ~np.isnan(u); d = u[k] - (A[k] @ p if ok else flat); d = d[np.abs(d) < 1.3]; up = float(np.median(d)) if len(d) * res * res > 4 and len(d) > 0.3 * k.sum() else 0.0; flat += up; p[2] += up  # 屋上は、人が歩ける高さに合わせる
        top[s] = (flat, (p[0] / res, -p[1] / res) if ok else (0, 0), (float(p[2]) if ok else flat), x0 + (i.mean() + 0.5) * res, y1 - (j.mean() + 0.5) * res)
    T = np.zeros(L.max() + 1); T[list(top)] = [v[0] for v in top.values()]; T = np.where(L > 0, T[L], -1e3)
    for s, (flat, g, z, cx, cy) in top.items():
        m = L == s; m = m | (ni.binary_dilation(m, iterations=1) & (T > flat))  # 高いとなりの下へ少し入れて、すき間をなくす
        h = ni.binary_fill_holes(m) & ~m; lab, k = ni.label(h)
        for q in range(1, k + 1):
            if (T[lab == q] > flat).all(): m |= lab == q  # 高い建物が立っている穴は、ふさいでおく
        base = flat - 1.5 if (F[L == s] > 0).mean() > 0.6 and flat - gnd > 4 else None  # 道路をまたぐ渡り廊下は、下をあける
        for rings in outline(m, eps):
            out.append((bid, z, g, cx, cy, base, [np.stack([x0 + r[:, 0] * res, y1 - r[:, 1] * res], 1) for r in rings]))
    return out


def solve(Z, foot, x0, y1, res, step, small, eps, bands, M, pool, pick=None):
    """高さの地図 → 柱の一覧。foot=建物のある所の目安（無ければ全部）。pick(建物のマス) が False の棟は捨てる"""
    H, W = Z.shape; X, Y = np.meshgrid(x0 + (np.arange(W) + 0.5) * res, y1 - (np.arange(H) + 0.5) * res); G = M.ground(X, Y); B = Z - G > MIN_H; L = segments(Z, B, step, small)
    n = L.max() + 1; med = ni.median(Z, L, np.arange(n)); lo, hi = (ni.minimum(Z, L, np.arange(n)), ni.maximum(Z, L, np.arange(n))); bad = (hi - lo > bands * 1.7) & (ni.standard_deviation(Z, L, np.arange(n)) > bands * 0.45)
    if bad[1:].any():  # 丸屋根や坂は、高さの帯に分ける
        k = bad[L] & (L > 0); L = np.where(k, n + L * 200 + np.clip((Z - lo[L]) / bands, 0, 199).astype(int), L); L = np.where(L > 0, L, 0); lab = np.zeros_like(L); c = 0
        _, L = np.unique(L, return_inverse=True); L = L.reshape(H, W)
        for s, box in enumerate(ni.find_objects(L)[0:], 1): m = L[box] == s; q, v = ni.label(m); lab[box] = np.where(m, q + c, lab[box]); c += v
        n = np.bincount(lab.ravel()); keep = (n >= small)[lab] & (lab > 0); d, (jj, ii) = ni.distance_transform_edt(~keep, return_indices=True); L = np.where(keep, lab, np.where((lab > 0) & (d <= 8), lab[jj, ii], 0)); L = np.unique(L, return_inverse=True)[1].reshape(H, W)
    if foot is not None:  # 橋・高架・がけは建物にしない
        n = L.max() + 1; r = ni.mean(foot, L, np.arange(n)); r[0] = 0; L = np.where((r > 0.5)[L], L, 0)
    F = np.zeros((H, W), np.uint8); i, j = ((M.nav[:, 0] - x0) / res).astype(int), ((y1 - M.nav[:, 1]) / res).astype(int); k = (i >= 0) & (i < W) & (j >= 0) & (j < H); k[k] &= (M.nav[k, 2] < Z[j[k], i[k]] - 2.5) & (M.nav[k, 2] > G[j[k], i[k]] - 2)
    U = np.full((H, W), np.nan, np.float32); q = (i >= 0) & (i < W) & (j >= 0) & (j < H); q[q] &= np.abs(M.nav[q, 2] - Z[j[q], i[q]]) < 1.5; U[j[q], i[q]] = M.nav[q, 2]
    F[j[k], i[k]] = 1; F = (cv2.dilate(F, np.ones((max(1, round(3 / res)) | 1,) * 2, np.uint8)) if res < 3 else F) * M.road(X, Y)
    lab, n = ni.label(L > 0, np.ones((3, 3))); jobs = []
    for b, box in enumerate(ni.find_objects(lab), 1):
        m = lab[box] == b; y, x = box
        if pick is not None and not pick(x0 + (x.start + np.nonzero(m)[1] + 0.5) * res, y1 - (y.start + np.nonzero(m)[0] + 0.5) * res): continue
        l = np.where(m, L[box], 0); l = np.unique(l, return_inverse=True)[1].reshape(l.shape) if (l == 0).any() else np.unique(l, return_inverse=True)[1].reshape(l.shape) + 1
        if m.sum() * res < 2 * np.count_nonzero(m & ~ni.binary_erosion(m)) and np.median((Z - G)[box][m]) < 9: continue  # 幅4mに満たない低い帯（塀・道の縁）
        jobs.append((Z[box], l, F[box], U[box], float(G[box][m].min()), x0 + x.start * res, y1 - y.start * res, res, eps, b))
    return [q for r in pool.imap(shapes, jobs, 8) for q in r]


def build(a):
    d, M = Path(a.tiles), Maps(Path(a.maps)); R, C = M.R, M.rc; H, W = R.shape; done = np.zeros((H, W), bool); P = []
    X, Y = np.meshgrid(M.rx + (np.arange(W) + 0.5) * C, M.ry - (np.arange(H) + 0.5) * C); near = ni.binary_dilation(R > 0, iterations=1)
    with Pool(a.jobs) as pool:
        for cx, cy, r in a.area:
            box = [round(v / C) * C + o for v, o in ((cx - r - 60, M.rx % C), (cx + r + 60, M.rx % C), (cy - r - 60, M.ry % C), (cy + r + 60, M.ry % C))]; Z = None
            for _, z in pool.imap_unordered(top_of, [(0, d / Path(t["file"]).name, t["parts"]["near"], box) for t in near_tiles(d, [(cx, cy, r + 60)]) if (d / Path(t["file"]).name).exists()]): Z = z if Z is None else np.maximum(Z, z)
            Z = cv2.medianBlur(Z, 3); h, w = Z.shape; i, j = np.clip(((box[0] + (np.arange(w) + 0.5) * RES - M.rx) / C).astype(int), 0, W - 1), np.clip(((M.ry - box[3] + (np.arange(h) + 0.5) * RES) / C).astype(int), 0, H - 1); foot = near[np.ix_(j, i)] & ~done[np.ix_(j, i)]
            q = solve(Z, foot, box[0], box[3], RES, 0.5, 64, 1.0 / RES, 3.0, M, pool, lambda x, y: np.median(np.hypot(x - cx, y - cy)) < r); P += [(len(P), *v) for v in q]
            for v in q:  # 作った建物の所は、粗い版から外す
                g = v[6][0]; m = np.zeros((H, W), np.uint8); cv2.fillPoly(m, [np.round(np.stack([(g[:, 0] - M.rx) / C - 0.5, (M.ry - g[:, 1]) / C - 0.5], 1) * 16).astype(np.int32)], 1, shift=4); k = np.nonzero(m); done[k] = True
            done |= np.hypot(X - cx, Y - cy) < r - 40; print("細かい範囲", (cx, cy, r), len(q), "個の柱")
        fine = len(P); done = ni.binary_dilation(done, iterations=2) if a.area else done; g = M.ground(X, Y); known = (R > 1) & ~done; Z = np.where(known, R / 2 - 20, -1e3).astype(np.float32)
        fill = (R == 1) & ~done; Z[fill] = (g + 6)[fill]; Z = np.where((Z > -500) & (Z < g + MIN_H + 0.1), g + MIN_H + 0.1, Z).astype(np.float32); k = Z > -500; m = ni.generic_filter(np.where(k, Z, np.nan), np.nanmedian, 3) if a.smooth else cv2.medianBlur(Z, 3); Z = np.where(k & (m > -500), m, Z)
        P += [(len(P), *v) for v in solve(Z, None, M.rx, M.ry, C, 1.6, 5, 2.2 / C, 6.0, M, pool)]
    save(P, fine, Path(a.out or Path(a.maps) / "blocks.js"), a.area)


def load(f):
    """blocks.js → [柱]（長さは原点 (ox, oy) からの 10cm 単位のまま）と、原点、細かく作った範囲"""
    s = Path(f).read_text(); n, ox, oy = (int(re.search(rf"\b{k}: (-?\d+)", s)[1]) for k in ("N", "X0", "Y1")); d = np.frombuffer(inflate(re.search(r'b64: "([^"]+)"', s)[1]), "<i2").astype(int); i, o = 0, []
    while i < len(d):
        h, R = d[i:i + 6], []; i += 6
        for _ in range(h[5]): k = d[i]; R.append(np.cumsum(d[i + 1:i + 1 + 2 * k].reshape(k, 2), 0)); i += 1 + 2 * k
        o.append((h, R))
    assert len(o) == n; return o, ox, oy, json.loads(re.search(r"半径m）: (\[.*\])", s)[1])


def add(a):
    """今の blocks.js に、新しい範囲だけを細かくして足す。前の範囲の区画を落とし直さなくてよい"""
    d, M = Path(a.tiles), Wide(Path(a.wide)) if a.wide else Maps(Path(a.maps)); f = Path(a.out or Path(a.maps) / "blocks.js"); old, ox, oy, areas = load(Path(a.maps) / "blocks.js"); P, gone = [], np.zeros(len(old), bool)
    mid = np.array([np.median(R[0], 0) / 10 + (ox, oy) for _, R in old]); H, W = M.R.shape; near = ni.binary_dilation(M.R > 0, iterations=1)
    with Pool(a.jobs) as pool:
        for cx, cy, r in a.area:
            box = [round(v / M.rc) * M.rc + o for v, o in ((cx - r - 60, M.rx % M.rc), (cx + r + 60, M.rx % M.rc), (cy - r - 60, M.ry % M.rc), (cy + r + 60, M.ry % M.rc))]; Z = None
            for _, z in pool.imap_unordered(top_of, [(0, d / Path(t["file"]).name, t["parts"]["near"], box) for t in near_tiles(d, [(cx, cy, r + 60)]) if (d / Path(t["file"]).name).exists()]): Z = z if Z is None else np.maximum(Z, z)
            Z = cv2.medianBlur(Z, 3); h, w = Z.shape; i, j = np.clip(((box[0] + (np.arange(w) + 0.5) * RES - M.rx) / M.rc).astype(int), 0, W - 1), np.clip(((M.ry - box[3] + (np.arange(h) + 0.5) * RES) / M.rc).astype(int), 0, H - 1)
            foot = near[np.ix_(j, i)]
            if a.wide: foot = Z - M.ground(*np.meshgrid(box[0] + (np.arange(w) + 0.5) * RES, box[3] - (np.arange(h) + 0.5) * RES)) > 3.5  # 建物の目安が無いので、地面より 3.5m 高い所を全部見る。--only で、木や崖の無い範囲に絞る
            q = solve(Z, foot, box[0], box[3], RES, 0.5, 64, 1.0 / RES, 3.0, M, pool, (lambda x, y: a.only[0] < np.median(x) < a.only[1] and a.only[2] < np.median(y) < a.only[3]) if a.only else lambda x, y: np.median(np.hypot(x - cx, y - cy)) < r); P += [(len(P), *v) for v in q]
            new = np.zeros((h, w), np.uint8)
            for v in q: cv2.fillPoly(new, [np.round(np.stack([(v[6][0][:, 0] - box[0]) / RES, (box[3] - v[6][0][:, 1]) / RES], 1)).astype(np.int32)], 1)
            k, l = ((mid[:, 0] - box[0]) / RES).astype(int), ((box[3] - mid[:, 1]) / RES).astype(int); on = (k >= 0) & (k < w) & (l >= 0) & (l < h); on[on] = new[l[on], k[on]] > 0
            gone |= on | (np.hypot(*(mid - (cx, cy)).T) < r - 40); print("細かい範囲", (cx, cy, r), len(q), "個の柱")
    keep = []
    for (b, z, gx, gy, base, _), R in (v for v, k in zip(old, gone) if not k):
        c = R[0].mean(0) / 10 + (ox, oy); keep.append((0, -1 - b, z / 10, (gx / 1000, gy / 1000), *c, None if base == -9999 else base / 10, [q / 10 + (ox, oy) for q in R]))
    save([(n, *v[1:]) for n, v in enumerate(P + keep)], len(P), f, areas + a.area); print("前の柱", len(old), "→ 残した", len(keep))


def save(P, fine, out, areas):
    """1本 = [棟, 高さ, 傾きx, 傾きy, 下の高さ, 輪の数, (点の数, 最初のx, 最初のy, 差…)…]。長さは10cm単位、傾きは1/1000"""
    ox, oy = (round(float(np.mean([q[7][0][:, k].mean() for q in P]))) for k in (0, 1)); D, npt, nb, seen = [], 0, 0, {}
    for n, bid, z, g, cx, cy, base, rings in P:
        b = seen.setdefault((n < fine, bid), len(seen)); z0 = z + g[0] * (ox - cx) + g[1] * (oy - cy)  # 傾きのある屋根は、中心から見た高さで表す
        R = []
        for r in rings:
            q = np.round((r - (ox, oy)) * 10).astype(int); q = q[np.r_[True, (np.diff(q, axis=0) != 0).any(1)]]
            if len(q) >= 3: R.append(q)
        if not R: continue
        c = R[0].mean(0) / 10 + (ox, oy); zc = z + g[0] * (c[0] - cx) + g[1] * (c[1] - cy); D += [b % 30000, round(zc * 10), round(g[0] * 1000), round(g[1] * 1000), -9999 if base is None else round(base * 10), len(R)]
        for q in R: D += [len(q), *q[0], *np.diff(q, axis=0).ravel()]; npt += len(q)
        nb += 1
    a = np.array(D, "<i2"); assert (np.array(D) == a).all(); e = zlib.compressobj(9, zlib.DEFLATED, -15); s = base64.b64encode(e.compress(a.tobytes()) + e.flush()).decode()
    out.write_text(f"// 建物の形（壁がまっすぐな柱。blocks.py が作る）。長さは10cm単位、点は原点 (X0, Y1) からの差\n// GTA V の街の形と歩ける床の高さ（(C) Rockstar Games）を参考に、輪郭と高さを引き直した簡易モデル。元の形・模様・地図画像は含まない\n// 細かく作った範囲（中心x, 中心y, 半径m）: {areas}\nexport const BLOCKS = {{ N: {nb}, X0: {ox}, Y1: {oy}, b64: \"{s}\" }};\n")
    print("柱", nb, "点", npt, "棟", len(seen), len(s) // 1024, "KB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = ap.add_subparsers(dest="cmd", required=True); area = dict(type=float, nargs=3, action="append", default=[], metavar=("X", "Y", "R"))
    p = s.add_parser("fetch"); p.add_argument("tiles"); p.add_argument("--area", **area); p.add_argument("--yes", action="store_true")
    p = s.add_parser("build"); p.add_argument("tiles"); p.add_argument("--maps", required=True); p.add_argument("--area", **area); p.add_argument("--out"); p.add_argument("--jobs", type=int, default=6); p.add_argument("--smooth", action="store_true")
    p = s.add_parser("add", help="今の blocks.js に、新しい範囲だけ足す"); p.add_argument("tiles"); p.add_argument("--maps", required=True); p.add_argument("--area", **area); p.add_argument("--out"); p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--wide", metavar="san-andreasのフォルダ", help="細かい街の外の施設を足すとき。地面だけを島全体の地図から取る"); p.add_argument("--only", type=float, nargs=4, metavar=("X0", "X1", "Y0", "Y1"), help="この四角の中の建物だけを足す")
    a = ap.parse_args(); {"fetch": fetch, "build": build, "add": add}[a.cmd](a)
