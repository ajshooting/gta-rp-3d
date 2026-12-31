# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "scipy>=1.11", "shapely>=2", "scikit-image>=0.24"]
# ///
"""公開用の街を、平面の地図・真上からの写真・測った人の動きから作る（ゲームの3Dの形は使わない）。出力は assets/maps/flat/ で、git に入れる。

  uv run flat.py <リポジトリ> [--preview 絵の置き場所]
  uv run flat.py <リポジトリ> --roads      # 車を道に沿わせるための区分（roads.js）だけを作る

- 道路・海・建物の輪郭：平面の地図の画像から。画像はネットから読んで、その場で区分に直す（保存しない。写真と合わせて約15MB、全部で2分ほど）
- 坂：全部の場面で、車と人が通った所の高さをなめらかにつなぐ
- 建物の高さ：真上から見た写真の、影の長さから（shadow.py）。屋上に人が立っていた所は、その人の高さ。ヘリが上を通っていれば、それより低くする
- 地下（HOLE のある場面）：人が通った所のまわりだけを床にする

場面を足したら、場面のフォルダに map.flat.js を置いて、もう一度走らせる。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, collections, concurrent.futures as cf, heapq, json, math, re, subprocess, time, urllib.request, zlib
from pathlib import Path

import cv2, numpy as np
from scipy import ndimage as ni, sparse as sp
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

import blocks, floor, shadow

URL = "https://raw.githubusercontent.com/CreepPork/GTAV-Maps/master/{}/{}-{}_{}.png"  # 地図の絵の権利は Rockstar Games
KX, BX, KY, BY = 0.885285, 5042.552, -0.884188, 7415.921  # 座標 → いちばん細かい段（7）の画素。手元の atlas.webp と重ねて出した（ずれの中央値 0.6m）
MASKS = {"city": (-2900, 1498, -3498, 600), "north": (-2900, 1912, -3504, 2808), "island": (-3500, 2998, -3506, 7000)}  # 6m の区分。範囲は map.js で使う物と同じ
CITY = (-2300, 1504, -3504, 600)  # 2m の区分と、建物を作る範囲
SPOTS = [(2380, 2640, -520, -240)]  # 街の外で、建物を立てる範囲（サーバールームの施設）。場面の舞台が街の外なら足す
HEAD = "// 公開用の簡略版（flat.py が作る）。GTA V の平面の地図（(C) Rockstar Games）から区分と輪郭だけを写した物。画像と、ゲームの3Dの形は含まない\n"
JS = """import {pathToFileURL as u} from 'node:url'; const o = [];
for (const d of process.argv.slice(1)) { const m = await import(u(d + '/data.js').href), R = (await import(u(d + '/map.flat.js').href)).ROOM;
  o.push({ dir: d, room: R ? { x: R.x, y: R.y, z: R.z, rot: R.rot, cut: R.cut, top: Math.max(0, ...(R.floors || []).map((f) => f.z)) } : null, hole: m.HOLE && !m.HOLE.room ? m.HOLE : null, keys: m.ACTORS.map((a) => a.keys.filter((k) => !k.rel && !k.with && Number.isFinite(k.x) && Number.isFinite(k.z)).map((k) => [k.t, k.mode, k.x, k.y, k.z])) }); }
process.stdout.write(JSON.stringify(o));"""


def pack(a): z = zlib.compressobj(9, zlib.DEFLATED, -15); return base64.b64encode(z.compress(a.tobytes()) + z.flush()).decode()


def tile(q):
    for n in range(4):  # 通信が一瞬切れることがあるので、少し待ってやり直す
        try: r = urllib.request.urlopen(urllib.request.Request(URL.format(*q), headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read(); break
        except OSError:
            if n == 3: raise
            time.sleep(2 * n + 1)
    return cv2.imdecode(np.frombuffer(r, np.uint8), cv2.IMREAD_COLOR)


def sheet(area, z, style="atlas"):
    """範囲にかかるタイルを1枚につなぐ → (絵, 座標を絵の点に直す関数2つ, タイルの数)"""
    x0, x1, y0, y1 = area; s = 2 ** (7 - z); px, py = lambda x: (KX * x + BX) / s, lambda y: (KY * y + BY) / s
    a, b, c, d = int(px(x0)) // 256, int(px(x1)) // 256, int(py(y1)) // 256, int(py(y0)) // 256; I = np.zeros(((d - c + 1) * 256, (b - a + 1) * 256, 3), np.uint8); Q = [(style, z, i, j) for j in range(c, d + 1) for i in range(a, b + 1)]
    with cf.ThreadPoolExecutor(8) as p:
        for (*_, i, j), t in zip(Q, p.map(tile, Q)): I[(j - c) * 256 : (j - c) * 256 + t.shape[0], (i - a) * 256 : (i - a) * 256 + t.shape[1]] = t
    return I, lambda x: px(x) - a * 256 - 0.5, lambda y: py(y) - c * 256 - 0.5, len(Q)


def picture(area, z, cell, q=2):
    """範囲の絵を、1マス q×q 点で読む"""
    x0, x1, y0, y1 = area; W, H = round((x1 - x0) / cell), round((y1 - y0) / cell); I, px, py, n0 = sheet(area, z)
    # 地名の文字（濃い灰色の細い線）と白いふちを消して、まわりの色で埋める
    f = I.astype(np.int16); dark = ((f.max(-1) - f.min(-1) < 16) & (f.mean(-1) < 172)).astype(np.uint8); thin = dark & (1 - cv2.dilate(cv2.erode(dark, np.ones((5, 5), np.uint8)), np.ones((9, 9), np.uint8)))
    n, L, st, _ = cv2.connectedComponentsWithStats(thin, connectivity=8); keep = np.r_[False, st[1:, 4] >= 6]; I = cv2.inpaint(I, cv2.dilate(keep[L].astype(np.uint8), np.ones((9, 9), np.uint8)), 5, cv2.INPAINT_TELEA)
    X, Y = px(x0 + (np.arange(W * q) + 0.5) * cell / q), py(y1 - (np.arange(H * q) + 0.5) * cell / q)
    return np.vstack([cv2.remap(I, np.tile(X.astype(np.float32), (len(y), 1)), np.tile(y.astype(np.float32)[:, None], (1, W * q)), cv2.INTER_AREA if X[1] - X[0] > 1 else cv2.INTER_LINEAR) for y in np.array_split(Y, 8)]), W, H, n0


def classes(p, W, H, cell, q=2):
    """0=海 1=砂浜 2=地面 3=緑地 4=道路 5=建物（色の分け方は make_mask.py と同じ。高速のうす黄だけ、道路に足す）"""
    p = p.astype(np.float32); b, g, r = p[..., 0], p[..., 1], p[..., 2]; w, m = p.max(-1) - p.min(-1), p.mean(-1); c = np.full(p.shape[:2], 2, np.uint8)
    c[(w < 22) & (m < 204)] = 5; c[(m >= 229) & (w < 40)] = 4; c[(r - b > 30) & (g >= r)] = 3; c[(r - b > 45) & (r > g)] = 1; c[b - r > 22] = 0; way = (r > 240) & (g > 235) & (b > 190) & (b < 235); c[way] = 4
    M = np.stack([(c == k).reshape(H, q, W, q).sum((1, 3), dtype=np.uint8) for k in range(6)], -1).argmax(-1).astype(np.uint8); n = max(1, round(9 / cell)); way = way.reshape(H, q, W, q).sum((1, 3)) >= q * q / 2
    way = cv2.dilate(cv2.morphologyEx(way.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((2 * n + 1,) * 2, np.uint8)), np.ones((3, 3), np.uint8)); M[(way > 0) & (M == 5)] = 2; return M  # 高速の車線のすき間にできる影は、建物ではない


def ways(p, W, H, q=3):
    """道に沿わせるための区分（roads.py が使う）。classes の6つに、6=土の道（茶色の線）を足し、細い道と高速（うす黄）を途切れさせずに拾う"""
    M = classes(p, W, H, 6, q); f = p.astype(np.int16); b, g, r = f[..., 0], f[..., 1], f[..., 2]; many = lambda c: c.reshape(H, q, W, q).sum((1, 3)) >= 3
    M[many((r - g > 18) & (r - b > 45) & (r < 225))] = 6; M[many((r >= 230) & (g >= 234) & (b >= 180))] = 4; return M


def grid(M, c, x0, y1, x, y, out=0):
    i, j = np.floor((np.asarray(x) - x0) / c).astype(int), np.floor((y1 - np.asarray(y)) / c).astype(int); ok = (i >= 0) & (j >= 0) & (i < M.shape[1]) & (j < M.shape[0]); return np.where(ok, M[np.clip(j, 0, M.shape[0] - 1), np.clip(i, 0, M.shape[1] - 1)], out)


def scenes(R):
    D = sorted(p.parent for p in R.glob("servers/*/*/map.flat.js")); S = json.loads(subprocess.run(["node", "--input-type=module", "-e", JS, *map(str, D)], capture_output=True, check=True, text=True).stdout)
    for s in S:
        d = Path(s["dir"]); m = re.search(r"X0: m\.X0 \+ (-?[\d.]+), Y1: m\.Y1 - (-?[\d.]+)", (d / "map.flat.js").read_text()); s["dx"], s["dy"] = (float(m[1]), -float(m[2])) if m else (0, 0)  # 場面の座標のずれを、地図に合わせて戻す
        s["keys"] = [[(t, k, x - s["dx"], y - s["dy"], z) for t, k, x, y, z in a] for a in s["keys"]]; f = d / "decks.js"; s["decks"] = json.loads(re.search(r"DECKS = (\[.*\]);", re.sub(r"//.*", "", f.read_text()), re.S)[1]) if f.exists() else []
        f = next((q for q in (d / "ship.js", d / "rig.js") if q.exists()), None); s["hull"] = np.array(json.loads(re.search(r"(?:SHIP|RIG) = (\{.*?\n\});", f.read_text(), re.S)[1])["hull"], np.float32) if f else None  # 停まっている船と、海の上のリグ。乗っている人の高さは、地面にも屋上にも使わない
        if s["hull"] is not None: s["keys"] = [[k for k in a if k[1] == "heli" or cv2.pointPolygonTest(s["hull"], (float(k[2]), float(k[3])), True) < -1] for a in s["keys"]]
    return S


def inside(s, q):
    """店や施設の中（room.js の範囲）にいる点。地面や屋上の高さには使わない"""
    r = s["room"]
    if not r or not len(q): return np.zeros(len(q), bool)
    a = math.radians(r["rot"]); x, y = q[:, 0] + s["dx"] - r["x"], q[:, 1] + s["dy"] - r["y"]; u, v = x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a); p = r["cut"].get("pit")
    return ((u > p[0]) & (u < p[2]) & (v > p[1]) & (v < p[3]) if p else np.hypot(u - r["cut"]["x"], v - r["cut"]["y"]) < r["cut"]["r"]) & (q[:, 2] < r["z"] + r["top"] + 2.5)


def afloat(M, S, c, x0, y1):
    """平面の地図は、停まっている船を建物の色で描いている。船は場面の ship.js で描くので、下は海にする"""
    for s in S:
        if s["hull"] is None: continue
        m = np.zeros(M.shape, np.uint8); cv2.fillPoly(m, [np.round((s["hull"] - (x0, y1)) * (1 / c, -1 / c) - 0.5).astype(np.int32)], 1); M[(cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=max(1, round(6 / c))) > 0) & (M == 5)] = 0
    return M


def steps(a, modes, far, step):
    """同じ動き方の2点の間を step m おきに"""
    for p, q in zip(a, a[1:]):
        if p[1] == q[1] and p[1] in modes and (d := math.dist(p[2:4], q[2:4])) < far:
            for u in np.arange(0, 1, 1 / max(1, math.ceil(d / step))): yield tuple(p[k] + (q[k] - p[k]) * u for k in (2, 3, 4))


def ground(S, M, D):
    """車と人が通った高さ → 地面。24m のマスごとに低い所を採り、なめらかにつなぐ"""
    x0, x1, y0, y1 = MASKS["island"]; C = 24; W, H = round((x1 - x0) / C), round((y1 - y0) / C); P, Q = [], []
    town, xy = lambda p: (p[:, 0] > CITY[0]) & (p[:, 0] < CITY[1]) & (p[:, 1] > CITY[2]) & (p[:, 1] < CITY[3]), lambda p: (p[:, 0], p[:, 1])
    far = ni.distance_transform_edt(D != 5) * 2; gap = lambda p: np.where(town(p), grid(far, 2, CITY[0], CITY[3], *xy(p)), np.where(grid(M, 6, x0, y1, *xy(p)) == 5, 0, 99))  # いちばん近い建物までの距離
    def road(q, s):  # 地下・橋の上・建物の中（駐車場など）を除く
        k = (gap(q) > 0) & ~(inside(s, q) & (q[:, 2] < (s["room"] or {"z": 0})["z"] - 2))
        if s["hole"]: k &= (np.hypot(q[:, 0] + s["dx"] - s["hole"]["x"], q[:, 1] + s["dy"] - s["hole"]["y"]) > s["hole"]["r"]) | (q[:, 2] > 28)
        for d in s["decks"]:
            L = np.array([(a + (b - a) * u) for a, b in zip(np.array(d["pts"][:-1], float), np.array(d["pts"][1:], float)) for u in np.linspace(0, 1, 12)]); e, i = cKDTree(L[:, :2]).query(q[:, :2]); k &= (e > d["w"] / 2 + 6) | (np.abs(L[i, 2] - q[:, 2]) > 4)
        return q[k]
    for s in S:
        P.append(road(np.array([v for a in s["keys"] for v in steps(a, ("car", "bike"), 60, 8)]).reshape(-1, 3), s)); Q.append(road(np.array([k[2:] for a in s["keys"] for k in a if k[1] in ("foot", "lying")]).reshape(-1, 3), s))
    P, Q = np.vstack(P), np.vstack(Q); T = cKDTree(P[:, :2]); P = P[P[:, 2] < np.array([P[i, 2].min() for i in T.query_ball_point(P[:, :2], 45)]) + 8]  # 高架の上は、下の道があれば使わない
    wet = ni.zoom((M == 0).astype(np.float32), (H / M.shape[0], W / M.shape[1]), order=1) > 0.6; L, _ = ni.label(np.pad(wet, 1, constant_values=True)); e = lambda n: sp.diags([-np.ones(n), np.ones(n - 1)], [0, 1], shape=(n - 1, n)); G = sp.vstack([sp.kron(sp.eye(H), e(W)), sp.kron(e(H), sp.eye(W))]).tocsr(); G = G.T @ G
    def fit(*sets):
        w, v = np.zeros((H, W)), np.full((H, W), np.inf)
        for p, k in sets:
            i, j = ((p[:, 0] - x0) / C).astype(int), ((y1 - p[:, 1]) / C).astype(int); ok = (i >= 0) & (j >= 0) & (i < W) & (j < H); Z = np.full((H, W), np.inf); np.minimum.at(Z, (j[ok], i[ok]), p[ok, 2] - 0.3); new = np.isfinite(Z) & (w == 0); w[new], v[new] = k, Z[new]
        known = w > 0; sea = (L == L[0, 0])[1:-1, 1:-1] & ~known; coast = ni.binary_dilation(sea) & ~sea & ~known; w = np.where(known, w, np.where(sea, 2.0, np.where(coast, 0.5, 0))); v = np.where(known, v, np.where(sea, -1.0, 2.5))
        h = spsolve((sp.diags(w.ravel()) + 0.004 * G + 0.05 * G @ G).tocsc(), (w * v).ravel()).reshape(H, W); h[sea] = -1; return np.clip(h, -1, 400), known, np.abs(h - v)[known]
    h, *_ = fit((P, 4.0)); e = Q[:, 2] - ni.map_coordinates(h, [(y1 - Q[:, 1]) / C - 0.5, (Q[:, 0] - x0) / C - 0.5], order=1, mode="nearest")  # 歩いた所も足す。街の中は、屋上でない所だけ
    h, known, r = fit((P, 4.0), (Q[~town(Q) | (np.abs(e) < 3) | ((gap(Q) > 8) & (np.abs(e) < 8))], 2.0)); print("地面", W, H, "通ったマス", int(known.sum()), "残差の中央値 %.2f m" % np.median(r)); return h, C, x0, y1


def tops(S, hz):
    """屋上などに立っていた人の高さ（同じ高さに何度もいた所だけ）と、ヘリの通り道"""
    F, A = [], []
    for s in S:
        q = np.array([k[2:] for a in s["keys"] for k in a if k[1] in ("foot", "lying")]).reshape(-1, 3); q = q[(q[:, 2] > hz(q[:, 0], q[:, 1]) + 2.5) & ~inside(s, q)]
        if len(q):
            ok = np.array([len(v) for v in cKDTree(q * [1, 1, 4]).query_ball_point(q * [1, 1, 4], 3.5)]) >= 4; F.append(q[ok])
            if ok.any(): F.append(q[~ok][np.array([len(v) for v in cKDTree(q[ok] * [1, 1, 40]).query_ball_point(q[~ok] * [1, 1, 40], 45)], int) >= 8])  # 広い屋上を歩いて通っただけの所も、45m 以内に同じ高さ（1m ほど）で立っていた点が8つあれば、同じ屋上とみなす
        A += [np.array(list(steps(a, ("heli",), 600, 6))).reshape(-1, 3) for a in s["keys"]]
    return np.vstack(F), np.vstack(A)


def level(Z, L):
    """建物 L（番号）の中で、高さの近いとなりどうし（1.2m 以内）と、小さな切れはし（56㎡ 未満）をまとめる → (面の番号, 面ごとの高さ)"""
    q = np.where(L > 0, np.round(Z * 5).astype(int), -(10**6)); H, W = L.shape; B = np.zeros((2 * H - 1, 2 * W - 1), np.uint8); B[::2, ::2] = L > 0; B[1::2, ::2] = (q[1:] == q[:-1]) & (L[1:] > 0) & (L[:-1] > 0); B[::2, 1::2] = (q[:, 1:] == q[:, :-1]) & (L[:, 1:] > 0) & (L[:, :-1] > 0)
    R = cv2.connectedComponents(B, connectivity=4)[1][::2, ::2]; n = R.max() + 1; size = np.bincount(R.ravel(), minlength=n).astype(float); z = np.bincount(R.ravel(), np.where(L > 0, Z, 0).ravel(), n) / size
    k = np.concatenate([np.stack([R[p], R[r]], -1)[(R[p] != R[r]) & (R[p] > 0) & (R[r] > 0)] for p, r in ((np.s_[:, 1:], np.s_[:, :-1]), (np.s_[1:], np.s_[:-1]))]); k, m = np.unique(np.sort(k, 1), axis=0, return_counts=True); near = collections.defaultdict(collections.Counter)
    for (i, j), e in zip(k.tolist(), m.tolist()): near[i][j] += e; near[j][i] += e
    to = np.arange(n); heap = [(size[i], i) for i in range(1, n)]; heapq.heapify(heap)  # 小さい面から、いちばん高さの近いとなりへ
    while heap:
        e, i = heapq.heappop(heap)
        if to[i] != i or e != size[i] or not near[i]: continue
        j = min(near[i], key=lambda v: (round(abs(z[v] - z[i])), -near[i][v]))
        if size[i] >= 14 and abs(z[j] - z[i]) > 1.2: continue
        if size[i] >= 14 or size[j] < 14: z[j] = (z[j] * size[j] + z[i] * size[i]) / (size[i] + size[j])
        size[j] += size[i]; to[i] = j; heapq.heappush(heap, (size[j], j))
        for v, e in near.pop(i).items():
            near[v].pop(i)
            if v != j: near[v][j] += e; near[j][v] += e
    while (to != to[to]).any(): to = to[to]
    return to[R], z


def city(M, hz, F, A, sun, box=CITY, c=2):
    """建物の輪郭（2m のマス）と、影から解いた高さ → 柱の一覧"""
    x0, x1, y0, y1 = box; X, Y = np.meshgrid(x0 + (np.arange(M.shape[1]) + 0.5) * c, y1 - (np.arange(M.shape[0]) + 0.5) * c); g = hz(X, Y); Z = sun(X, Y); disc = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2); two = lambda B: cv2.morphologyEx(B.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    B = two(M == 5); Z = np.maximum(Z, g + 6)  # 輪郭は地図だけから（影だけから立てた建物は、4分の1しか当たらなかった）。影が見えない小さな建物は、6m にしておく
    N = np.zeros_like(B); i, j = ((F[:, 0] - x0) / c).astype(int), ((y1 - F[:, 1]) / c).astype(int); ok = (i >= 0) & (j >= 0) & (i < B.shape[1]) & (j < B.shape[0]); N[j[ok], i[ok]] = 1  # 屋上の人が輪郭の少し外にいたら、足もとまで建物を広げる
    B |= cv2.dilate(N, disc(1)) | (cv2.morphologyEx(B | cv2.dilate(N, disc(1)), cv2.MORPH_CLOSE, disc(4)) & cv2.dilate(N, disc(4)) & (M != 4)); L, n = ni.label(B)
    R, z = level(Z, L); Z = z[R]; low = np.full(len(z), 1e9); np.minimum.at(low, grid(R, c, x0, y1, A[:, 0], A[:, 1]), A[:, 2] - 0.5); low[0] = 1e9; Z = np.minimum(Z, np.maximum(low[R], g + 3))  # ヘリが上を通っていたら、それより低い
    t = cKDTree(F[ok][:, :2]); jj, ii = np.nonzero(cv2.dilate(N, disc(4)) & B); real = np.zeros(B.shape, bool)  # 人が立っていた所のまわり 9m は、その高さ
    for y, x, v in zip(jj, ii, t.query_ball_point(np.c_[X[jj, ii], Y[jj, ii]], 9)):
        if v: Z[y, x] = F[ok][v, 2].max(); real[y, x] = True
    R, z = level(Z, L); P = []; at = ni.find_objects(R)
    for k, s in enumerate(at, 1):
        if s is None: continue
        s = tuple(np.s_[max(0, e.start - 1) : e.stop + 1] for e in s); m = R[s] == k
        if m.sum() < 14: continue
        zs = np.where(R[s] > 0, z[R[s]], -1e3); top = max(z[k], float(g[s][m].max()) + 3); m |= ni.binary_dilation(m) & (zs > z[k]); y, x = s[0].start, s[1].start  # 高いとなりの下へ1マス広げて、すき間を作らない
        for o in blocks.outline(m, 1.2): P.append((0, int(np.bincount(L[s][R[s] == k]).argmax()), top, (0, 0), 0, 0, None, [np.c_[x0 + (x + q[:, 0]) * c, y1 - (y + q[:, 1]) * c] for q in o]))
    print("建物", n, "面", len(P), "うち人の高さを使った建物", len(np.unique(L[real]))); return [(a, i, z, g, q[7][0][:, 0].mean(), q[7][0][:, 1].mean(), b, r) for q in P for a, i, z, g, _, _, b, r in [q]]


def check(P, S, hz):
    """徒歩の人が、屋根や地面からどれだけ離れるか（公開版の見え方の点検）"""
    from shapely import Polygon, STRtree, points
    G = [Polygon(r[0], r[1:]).buffer(0) for *_, r in P]; Z = np.array([q[2] for q in P]); T = STRtree(G)
    for s in S:
        q = np.array([k[2:] for a in s["keys"] for k in a if k[1] in ("foot", "lying") and (not s["hole"] or k[4] > 28)]).reshape(-1, 3); g = hz(q[:, 0], q[:, 1]); top = np.full(len(q), -1e9); i, j = T.query(points(q[:, :2]), predicate="within"); np.maximum.at(top, i, Z[j])
        up = q[:, 2] > g + 2.5; on = up & (top > -1e8); d = (q[:, 2] - top)[on]; e = (q[:, 2] - g)[~up & (top < -1e8)]
        print(Path(s["dir"]).name[:22], "屋上", int(on.sum()), "点 屋根との差が1.5m以内 %.0f%%" % (100 * (np.abs(d) < 1.5).mean() if len(d) else 0), "| 建物の外で高い所", int((up & ~on).sum()), "| 地上", len(e), "点 1.5m以内 %.0f%% 埋まる最大 %.1fm" % (100 * (np.abs(e) < 1.5).mean(), -e.min()) if len(e) else "")


def under(s, R, OUT, wide=3.4):
    """人が通った所のまわりを床にする"""
    h = s["hole"]; N = collections.defaultdict(list); disc = [(i, j, math.hypot(i, j)) for i in range(-4, 5) for j in range(-4, 5) if math.hypot(i, j) <= wide]
    for a in s["keys"]:
        for x, y, z in steps([k if k[1] != "lying" else (k[0], "foot", *k[2:]) for k in a], ("foot", "car", "bike"), 25, 1.0):
            x += s["dx"]; y += s["dy"]
            if z > 28 or math.hypot(x - h["x"], y - h["y"]) > h["r"]: continue
            for i, j, d in disc: N[round(x) + i, round(y) + j].append((z, 1 / (1 + d * d)))
    P = []
    for (i, j), v in N.items():
        v.sort(); g = [[v[0]]]
        for q in v[1:]: g[-1].append(q) if q[0] - g[-1][-1][0] < 1.4 else g.append([q])
        P += [[i, j, sum(z * w for z, w in q) / sum(w for _, w in q)] for q in g if sum(w for _, w in q) > 0.25]
    P, T, W = floor.mesh(P); used = re.search(r"maps/([\w-]+)/undermesh\.js", (Path(s["dir"]) / "map.js").read_text())[1]; Zs = R / "maps" / used / "zones.json"; Zs = json.loads(Zs.read_text()) if Zs.exists() else [{"name": "地下", "color": "#8c8a6a", "wall": 6}]; zone = np.zeros(len(P), int)
    for k, q in enumerate(Zs):
        for b in q.get("boxes", []): lo, hi = b[4:6] if len(b) > 4 else (-1e9, 1e9); zone[(P[:, 0] > b[0]) & (P[:, 0] < b[1]) & (P[:, 1] > b[2]) & (P[:, 1] < b[3]) & (P[:, 2] >= lo) & (P[:, 2] <= hi)] = k
    f = OUT / f"{used}.js"; floor.write_js(f, P, T, W, zone, [{k: q[k] for k in ("name", "color", "wall") if k in q} for q in Zs]); f.write_text("// 公開用の簡略版（flat.py が作る）。人が通った所のまわりだけを床にした地下\n" + f.read_text().split("\n", 1)[1]); print(f.name, f.stat().st_size // 1024, "KB")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("repo"); ap.add_argument("--preview"); ap.add_argument("--roads", action="store_true", help="道の区分 roads.js だけを作る（場面は要らない。1分ほど）"); a = ap.parse_args(); R = Path(a.repo).resolve(); OUT = Path(__file__).resolve().parent.parent / "assets/maps/flat"; OUT.mkdir(exist_ok=True); x0, x1, y0, y1 = MASKS["island"]
    if a.roads or not (OUT / "roads.js").exists():  # 場面によらないので、1回作れば作り直さなくてよい
        p, W, H, n = picture(MASKS["island"], 6, 6, 3); M = ways(p, W, H); f = OUT / "roads.js"; f.write_text(HEAD + f'// 車を道に沿わせるための区分。0=海 1=砂浜 2=地面 3=緑地 4=道路 5=建物 6=土の道（6mメッシュ）\nexport const MASK = {{ W: {W}, H: {H}, C: 6, X0: {x0}, Y1: {y1}, b64: "{pack(M)}" }};\n'); print(f.name, W, H, "タイル", n, f.stat().st_size // 1024, "KB", "道 %.1f%% 土の道 %.1f%%" % (100 * (M == 4).mean(), 100 * (M == 6).mean()))
        if a.roads: return
    S = scenes(R); print("場面", len(S))
    p, W, H, n = picture(MASKS["island"], 6, 6); I = afloat(classes(p, W, H, 6), S, 6, x0, y1); print("島全体", W, H, "タイル", n)
    for k, (u0, u1, v0, v1) in MASKS.items():
        i, j, w, h = (u0 - x0) // 6, (y1 - v1) // 6, (u1 - u0) // 6, (v1 - v0) // 6; m = I[j : j + h, i : i + w].copy(); f = OUT / f"mask-{k}.js"; w, h = m.shape[::-1]; f.write_text(HEAD + f'// 0=海 1=砂浜 2=地面 3=緑地 4=道路 5=建物（6mメッシュ）\nexport const MASK = {{ W: {w}, H: {h}, C: 6, X0: {x0 + i * 6}, Y1: {y1 - j * 6}, b64: "{pack(m)}" }};\n'); print(f.name, w, h, f.stat().st_size // 1024, "KB")
    p, W, H, n = picture(CITY, 7, 2); D = afloat(classes(p, W, H, 2), S, 2, CITY[0], CITY[3]); f = OUT / "detail.js"; f.write_text(HEAD + f'// 街の細かい区分（2mメッシュ）。色を塗るのにだけ使う\nexport const DETAIL = {{ W: {W}, H: {H}, C: 2, X0: {CITY[0]}, Y1: {CITY[3]}, b64: "{pack(D)}" }};\n'); print(f.name, W, H, "タイル", n, f.stat().st_size // 1024, "KB")
    h, c, gx, gy = ground(S, I, D); d = np.round((h + 20) * 2).astype(int); f = OUT / "ground.js"; f.write_text("// 公開用の簡略版（flat.py が作る）。車と人が通った所の高さから作った、おおまかな地面。(高さ+20)×2 を、左のマスとの差で並べた物\n" + f'export const TERRAIN = {{ W: {h.shape[1]}, H: {h.shape[0]}, C: {c}, X0: {gx + c / 2:g}, Y1: {gy - c / 2:g}, b64: "{pack(np.diff(d, axis=1, prepend=0).astype("<i2"))}" }};\n'); print(f.name, f.stat().st_size // 1024, "KB")
    hz = lambda x, y: ni.map_coordinates(h, [(gy - np.asarray(y)) / c - 0.5, (np.asarray(x) - gx) / c - 0.5], order=1, mode="nearest"); F, A = tops(S, hz); I2, px, py, n = sheet(CITY, 7, "satellite"); look = lambda I, u, v, how: cv2.remap(I, u.astype(np.float32), v.astype(np.float32), how)
    t = time.time(); sun = shadow.heights(lambda x, y: look(I2, px(x), py(y), cv2.INTER_LINEAR), lambda x, y: look(D, (x - CITY[0]) / 2 - 0.5, (CITY[3] - y) / 2 - 0.5, cv2.INTER_NEAREST), hz, F, CITY); print("影から高さ", "タイル", n, "%.0f秒" % (time.time() - t)); P = city(D, hz, F, A, sun)
    for n, b in enumerate(SPOTS, 1):  # 街の外の建物。影の見分け方は、街で学んだ物を使う
        p, W, H, _ = picture(b, 7, 2); K = classes(p, W, H, 2); I3, qx, qy, _ = sheet(b, 7, "satellite"); one = shadow.heights(lambda x, y: look(I3, qx(x), qy(y), cv2.INTER_LINEAR), lambda x, y: look(K, (x - b[0]) / 2 - 0.5, (b[3] - y) / 2 - 0.5, cv2.INTER_NEAREST), hz, F, b, M=sun.M); P += [(q[0], q[1] + 100000 * n, *q[2:]) for q in city(K, hz, F, A, one, b)]
    f = OUT / "blocks.js"; blocks.save(P, 0, f, []); f.write_text(HEAD + "// 建物の輪郭と高さ。長さは10cm単位、点は原点 (X0, Y1) からの差。高さは、写真の影の長さと、屋上に人が立っていた所から\n" + f.read_text().split("\n", 3)[3])
    check(P, S, hz)
    for s in S:
        if s["hole"]: under(s, R, OUT)
    if a.preview:
        K = np.array([[150, 110, 60], [140, 220, 235], [205, 205, 205], [90, 160, 90], [60, 60, 60], [130, 130, 160]], np.uint8); cv2.imwrite(a.preview + "/flat-city.png", K[D]); cv2.imwrite(a.preview + "/flat-island.png", K[I]); cv2.imwrite(a.preview + "/flat-ground.png", cv2.applyColorMap(np.clip(h * 1.2, 0, 255).astype(np.uint8), cv2.COLORMAP_TURBO))


if __name__ == "__main__": main()
