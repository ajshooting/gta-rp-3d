# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "scipy>=1.11", "scikit-image>=0.24"]
# ///
"""真上から見た写真の「影の長さ」から、建物の高さを解く（flat.py が使う部品。単独では走らせない）。

写真の太陽は、街全体で同じ向き（北東 42°、高さ 32.5°）。高さ h の建物は、南西へ h / tan(32.5°) = 約1.57h の影を落とす。
  1. 影が横に伸びる向きへ、写真を回す（影の計算が1行ずつで済む）
  2. 写真を、いろいろな大きさの区画に切って、屋根の候補にする
  3. 「この区画をこの高さにすると、影がここに落ちる」が写真といちばんよく合う候補から、順に採る
  4. 1回目の答えが作る影をお手本に、影の見分け方（暗い道路との違いなど）を学び直して、もう一度解く
屋上に人が立っていた所と、車が走った所は、その高さも手がかりにする。ゲームの3Dの形は使わない。
"""
import win  # Windows のときだけ、文字コードなどを整える
import concurrent.futures as cf, math, os

import cv2, numpy as np
from scipy import ndimage as ni

AZ, EL = math.radians(42), math.radians(32.5)  # 太陽のある向き（東=0、反時計回り）と高さ
TAN, C, NB, TOL = math.tan(EL), 1.5, 330, 0.7  # C = 1マス m、NB = 調べる高さの上限 m、TOL = 影とみなす余裕 m
E, F = np.array([-math.cos(AZ), -math.sin(AZ)]), np.array([math.sin(AZ), -math.cos(AZ)])  # 影の伸びる向きと、それに直角な向き
COST = dict(flat=1.0, open=0.5, green=1.0, edge=0.25, new=6.0, tall=0.002, low=0.6)  # 地図では建物なのに平ら／建物でないのに高い（地面・緑）／境目の長さ／候補を1つ足す／体積／5m未満の建物
HS = np.arange(NB, dtype=float)


def frame(box):
    x0, x1, y0, y1 = box; P = np.array([(a, b) for a in (x0, x1) for b in (y0, y1)], float); u, v = P @ E, P @ F; U, V = np.meshgrid(np.arange(u.min(), u.max(), C), np.arange(v.min(), v.max(), C))
    return (U * E[0] + V * F[0]).astype(np.float32), (U * E[1] + V * F[1]).astype(np.float32), u.min(), v.min()


def cast(H):
    """高さ → 日陰になるマス（影は右へ伸びる）"""
    x = np.arange(H.shape[1], dtype=np.float32) * C * TAN; u = np.maximum.accumulate(H + x, 1); s = np.zeros(H.shape, bool); s[:, 1:] = u[:, :-1] - x[1:] > H[:, 1:] + TOL; return s


def feats(im):
    """影らしさを決める手がかり：明るさ、青さ、緑っぽさ、まわりの明るさと青さ"""
    p = im.astype(np.float32); b, g, r = p[..., 0], p[..., 1], p[..., 2]; m = (r + g + b) / 3; L, q = np.log(m + 8), (b - r) / (m + 20); A = [L, q, (2 * g - r - b) / (m + 20)]
    for v in (L, q):
        s = cv2.resize(v, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA); A += [cv2.resize(cv2.GaussianBlur(s, (0, 0), k / C / 4), v.shape[::-1], interpolation=cv2.INTER_LINEAR) for k in (12, 40)]
    return A


def terms(A):
    """手がかりと、その2つずつの積"""
    yield from A
    for i in range(len(A)):
        for j in range(i, len(A)): yield A[i] * A[j]
    yield np.ones_like(A[0])


def tell(im, cls, M):
    """学んだ重みで、影らしさ（+ なら影）"""
    k, o = kinds(cls), np.zeros(cls.shape, np.float32)
    for t, m, d, w in zip(terms(feats(im)), M[0], M[1], M[2].T): o += (t - m) / d * w[k]
    return np.clip(o, -2.5, 2.5)


def first(im):
    p = im.astype(np.float32); return np.clip(0.055 * (p[..., 0] - p[..., 2]) + 0.03 * (92 - p.mean(-1)), -2.5, 2.5)  # 影は青くて暗い


kinds = lambda c: np.where(c == 4, 0, np.where(c == 5, 1, np.where(c == 3, 2, 3)))  # 道路・建物・緑・ほか で、見分け方を変える


def learn(S):
    """[(手がかり, 地図の区分, 日陰か)] → 区分ごとの重み（ロジスティック回帰）"""
    A, c, y = (np.concatenate([s[i] for s in S]) for i in range(3)); m, d = A.mean(0), A.std(0); m[-1], d[-1] = 0, 1; A = (A - m) / d; W = []
    for k in range(4):
        X, t = A[kinds(c) == k].astype(float), y[kinds(c) == k]; w = np.zeros(X.shape[1])
        for _ in range(12 if len(X) else 0): p = 1 / (1 + np.exp(-np.clip(X @ w, -20, 20))); w -= np.linalg.solve((X * (p * (1 - p) + 1e-4)[:, None]).T @ X + 30 * np.eye(len(w)), X.T @ (p - t) + 30 * w)
        W.append(w)
    return m, d, np.array(W, np.float32)


def parts(im, w, cls):
    """屋根の候補：いろいろな大きさの区画。[(形, 行, 左端, 右端)]"""
    from skimage.segmentation import felzenszwalb
    f = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32) * (1, 2, 2) / 255; B, way = cls == 5, (cls == 4) | (cls == 0); lit = w < -0.2; L, out = [], []
    for sc, mn in ((100, 14), (300, 36), (800, 90), (2000, 270), (5000, 670)): s = felzenszwalb(f, scale=sc / 255, sigma=0.6, min_size=mn, channel_axis=-1) + 1; L += [np.where(B, s, 0), np.where(~way, s, 0)]
    for a in (B, B & lit, ~way & lit & (cls != 3)): L += [cv2.morphologyEx(a.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)).astype(int) for r in (1, 2, 4)]
    for l in L:  # 同じ番号でも離れていれば別の区画。2倍に広げて、境目に壁を立てて数える
        h, k = l.shape; q = np.zeros((2 * h - 1, 2 * k - 1), np.uint8); q[::2, ::2] = l > 0; q[1::2, ::2] = (l[1:] == l[:-1]) & (l[1:] > 0); q[::2, 1::2] = (l[:, 1:] == l[:, :-1]) & (l[:, 1:] > 0); l = cv2.connectedComponents(q, connectivity=4)[1][::2, ::2]
        for i, b in enumerate(ni.find_objects(l)):
            if b and (m := l[b] == i + 1).sum() >= 10: out.append((m, b[0], b[1].start, b[1].stop))
    return out


class Solver:
    def __init__(s, w, g, cls, Z, K):
        s.w, s.g, s.Z, s.K, s.H = w, g, Z, int(K / TAN / C), g.copy(); s.x = np.arange(g.shape[1], dtype=np.float32) * C * TAN; s.up = np.select([cls == 5, cls == 3], [0, COST["green"]], COST["open"]).astype(np.float32); s.down = np.where(cls == 5, COST["flat"], 0).astype(np.float32)
        s.U = np.maximum.accumulate(np.c_[np.full((len(g), 1), -1e4, np.float32), (s.H + s.x)[:, :-1]], 1)  # それより左の物が落とす影の高さ（+x）
        d = cv2.morphologyEx((w > 0).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8)); s.run = np.zeros(g.shape, np.int32); n = np.zeros(len(g), int)  # そこから右へ、暗い所が何マス続くか
        for k in range(g.shape[1] - 1, -1, -1): n = (n + 1) * d[:, k]; s.run[:, k] = n

    def gain(s, m, r, a, b):
        """区画 m をいちばん合う高さにしたとき、どれだけ良くなるか → (良くなる量, 地面からの高さ, 地面)"""
        W = s.H.shape[1]; e = b - 1 - np.argmax(m[:, ::-1], 1); e = e[m.any(1)]; y = r.start + np.nonzero(m.any(1))[0]; far = max(s.run[y, np.minimum(e + k, W - 1)].max() for k in (1, 4)) + 24  # 影の届きそうな所まで見れば足りる
        u1 = min(W, b + min(s.K, int(far))); M = np.zeros((m.shape[0], u1 - a), bool); M[:, : b - a] = m; H, w, x = s.H[r, a:u1], s.w[r, a:u1], s.x[a:u1]
        now = s.U[r, a:u1] - x; rest = np.maximum.accumulate(np.c_[s.U[r, a], np.where(M, -1e4, H + x)[:, :-1]], 1) - x  # いまの影と、自分を除いた影
        i = np.arange(a, u1); near = np.maximum.accumulate(np.where(M, i, -(10**6)), 1); o = ~M & (near >= 0); g = s.g[r, a:b][m]; base = float(np.median(g))
        S = w[o & (rest > H + TOL)].sum() - w[(o | M) & (now > H + TOL)].sum(); q = o & (rest <= H + TOL); t = np.ceil((H + (i - near) * C * TAN + TOL - base)[q]); k = t < NB
        J = np.bincount(np.clip(np.ceil(rest[M] - TOL - base), 0, NB - 1).astype(int), w[M], NB); S = S + np.bincount(np.maximum(t[k], 0).astype(int), w[q][k], NB).cumsum() + J.sum() - J.cumsum()  # 落とす影と、自分にかかる影
        h, n = s.H[r, a:b][m], int(m.sum()); u, up, dn = h > g + 1, s.up[r, a:b][m], s.down[r, a:b][m]; new = up.sum() + COST["tall"] * n * HS; new[0] = dn.sum(); new[1:3] += 1e3; new[3:5] += COST["low"] * n**0.5
        S = S - new + up[u].sum() + dn[~u].sum() + COST["tall"] * np.maximum(h - g, 0).sum()
        y0, z0 = max(0, r.start - 1), max(0, a - 1); R = np.s_[y0 : r.stop + 1, z0 : b + 1]; h2 = s.H[R]; P = np.zeros(h2.shape, bool); P[r.start - y0 : r.stop - y0, a - z0 : b - z0] = m; ed, nb = 0, []  # 境目の段差
        for A, B in ((np.s_[:, 1:], np.s_[:, :-1]), (np.s_[1:], np.s_[:-1])): pa, pb, ha, hb = P[A], P[B], h2[A], h2[B]; ed += np.minimum(np.abs(ha - hb)[pa | pb], 6).sum() / 6; nb += [hb[pa & ~pb], ha[pb & ~pa]]
        z, c = np.unique(np.round(np.concatenate(nb) - base), return_counts=True); S = S + COST["edge"] * (ed - (c[:, None] * np.minimum(np.abs(z[:, None] - HS), 6) / 6).sum(0))
        z = s.Z[r, a:b][m]; k = np.isfinite(z)
        if k.any(): z = z[k] - base; S = S - (25 * np.minimum(np.abs(z[:, None] - HS), 4) / 4).sum(0) + (25 * np.minimum(np.abs(z - h[k] + base), 4) / 4).sum()  # 人がいた高さ
        j = int(S.argmax()); return S[j] - COST["new"], j, base

    def solve(s, Q, rounds=3):
        size = np.array([q[0].sum() for q in Q], float) ** 0.6  # 同じだけ合うなら、小さい区画から（広場ごと持ち上げないように）
        for _ in range(rounds):
            v = np.array([s.gain(*q)[0] for q in Q]); n = 0
            for i in np.argsort(-v / size):
                if v[i] <= 0: break
                m, r, a, b = Q[i]; d, j, base = s.gain(m, r, a, b)
                if d > 0: s.H[r, a:b][m] = base + j if j else s.g[r, a:b][m]; s.U[r, a:] = np.maximum.accumulate(np.c_[s.U[r, a], (s.H[r, a:] + s.x[a:])[:, :-1]], 1); n += 1
            if n < 5: break
        return s.H


def strip(job):
    im, cls, g, Z, M, K = job; w = np.where(cls == 0, 0, first(im) if M is None else tell(im, cls, M)).astype(np.float32)  # 海は暗くて影と見分けられないので、手がかりにしない
    H = Solver(w, g, cls, Z, K).solve(parts(im, w, cls))
    if M is not None: return H
    # お手本は、建物の多い所だけから取る（郊外の木や斜面の暗さを混ぜると、街なかの見分けが鈍る）
    k = np.flatnonzero((cls > 0) & (cv2.boxFilter((cls == 5).astype(np.float32), -1, (101, 101)) > 0.2)); k = np.random.default_rng(0).choice(k, min(len(k), 90000), replace=False); return np.stack([t.ravel()[k] for t in terms(feats(im))], -1), cls.ravel()[k], cast(H).ravel()[k]


def heights(photo, cls, hz, pts, box, wide=330, lap=48, jobs=max(1, (os.cpu_count() or 4) - 3), K=300, M=None):
    """photo(X, Y) = 写真の色、cls(X, Y) = 地図の区分、hz(X, Y) = 地面、pts = 高さの分かっている点 → 座標から高さを引く関数（.M は、影の見分け方。狭い範囲では、街で学んだ物を M に渡す）"""
    X, Y, u0, v0 = frame(box); H, W = X.shape; im, c, g = photo(X, Y), cls(X, Y), hz(X, Y).astype(np.float32); ins = (X > box[0]) & (X < box[1]) & (Y > box[2]) & (Y < box[3]); c = np.where(ins, c, 0).astype(np.uint8); Z = np.full(g.shape, np.nan, np.float32); i, j = np.round((pts[:, :2] @ E - u0) / C).astype(int), np.round((pts[:, :2] @ F - v0) / C).astype(int); k = (i >= 0) & (j >= 0) & (i < W) & (j < H); Z[j[k], i[k]] = pts[k, 2]
    cut = []
    for a in range(0, H, wide):  # 影の向きの帯。帯どうしは影が届かない。写真の外は切り落とす
        r = np.s_[max(0, a - lap) : min(H, a + wide + lap)]; x = np.nonzero(ins[r].any(0))[0]; cut.append((a, r, np.s_[x[0] : x[-1] + 1]))
    job = lambda q, M: (im[q[1], q[2]], c[q[1], q[2]], g[q[1], q[2]], Z[q[1], q[2]], M, K); out = g.copy()
    with cf.ProcessPoolExecutor(jobs) as p:
        M = M or learn(list(p.map(strip, [job(q, None) for q in cut[len(cut) // 4 : -(len(cut) // 4) or None : 2]])))
        for (a, r, x), h in zip(cut, p.map(strip, [job(q, M) for q in cut])):  # 帯をまたぐ建物は、真ん中のある帯の答えを使う
            up = h > g[r, x] + 0.5; l, n = ni.label(up); y = np.array(ni.center_of_mass(up, l, np.arange(1, n + 1)))[:, 0] + r.start if n else np.zeros(0); keep = np.r_[False, (y >= a) & (y < a + wide)][l]; out[r, x][keep] = h[keep]
    f = lambda x, y: ni.map_coordinates(out, [(x * F[0] + y * F[1] - v0) / C, (x * E[0] + y * E[1] - u0) / C], order=0, mode="nearest"); f.M = M; return f  # 座標 → 高さ
