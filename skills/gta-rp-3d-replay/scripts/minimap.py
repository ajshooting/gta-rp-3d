"""ミニマップの切り抜きを GTA V の地図画像と照合して、座標と向きを出すための共通部品。

座標は GTA のワールド座標（x=東, y=北, m）。向きは「画面の上」の方位（度・北=0・時計回り＝カメラの向き）。
"""
import math
from pathlib import Path

import cv2
import numpy as np

cv2.setNumThreads(1)

SRC = Path(__file__).resolve().parent.parent / "assets/maps/source"  # 地図画像と番地の一覧の、消えない置き場所


def found(c):  # auto.json に書いた場所（作業フォルダなど）から消えていたら、SRC の物を使う
    for k in ("atlas", "postals"):
        if c.get(k) and not Path(c[k]).exists() and (SRC / Path(c[k]).name).exists(): c[k] = str(SRC / Path(c[k]).name)
    return c

# FollowBoard の 2D アトラス（3145x4096）: px = AX*x+BX, py = AY*y+BY
# サイトの係数（0.33073880, 1453.48194, -0.32857088, 2761.50765）は縮尺が約0.3%ずれていて、場所により3〜10mずれる。
# ゲームの車道のデータ（navgrid.npz）と92か所で重ねて決め直した（残りのずれは中央値0.3m）
AX, BX, AY, BY = 0.3296509613528339, 1454.542344591502, -0.3292378699443199, 2762.039139310555
MP = 1.5  # 照合用の地図の 1px = 1.5m
AREA = (-3600, 900, -2400, 800)  # 既定の範囲 x0,x1,y0,y1（ロスサントス西部〜中心部）

# 表示の種類ごとの見え方。u=右, v=上（枠の幅を1とした、自分の矢印からの距離）
#   右 = A*u/(1-k*v) [m],  上 = B*v/(1-k*v) [m],  矢印の位置 = (cx, cy)（枠に対する割合）
CAM = {
    "F": (392, 392, 0.0, 0.5, 0.742),       # 徒歩・水中（真上から。枠の幅が約392.5m）
    "H": (718, 1285, 1.5, 0.498, 0.62),     # ヘリ（傾いた表示）
    "C": (406, 632, 1.305, 0.5, 0.755),     # 車・ボート（傾いた表示）
}
VMAX = {"F": 9, "H": 68, "C": 55}           # つながりを見るときの上限の速さ m/s
RADIUS = {"F": 90, "H": 320, "C": 270}      # 5秒後を探す半径 m


STYLE = "auto"  # color=色の違いで合わせる / city=文字を消して、道路と建物の濃淡で合わせる / auto=徒歩の表示（半透明で文字が多い）は city、傾いた表示は color


def style(cam):
    return STYLE if STYLE != "auto" else "city" if cam == "F" else "color"


def feat(im, mpp, st):
    """照合に使う特徴。mpp は 1px が何mか（city のときだけ使う）"""
    im = im.astype(np.float32)
    b, g, r = im[..., 0], im[..., 1], im[..., 2]
    if st == "city":
        q = (r + g + b) / 3
        q = np.clip(q - cv2.GaussianBlur(q, (0, 0), 50 / mpp), -35, 35)  # 半透明の地図に透ける、大きな明るさのむらを引く
        return np.stack([((r + g) / 2 - b) * 0.2, (g - (r + b) / 2) * 0.3, q], -1).astype(np.float32)
    # 明るさの差に強い特徴（黄-青, 緑-赤紫, 弱めた明るさ）
    return np.stack([(r + g) / 2 - b, (g - (r + b) / 2) * 1.5, (r + g + b) / 3 * 0.35], -1)


def _vcr_story_2026(m, px, mp=MP):
    """VCR STORY 2026 だけにある海上のドーム島（地図画像に無いので描き足す）。形は、ヘリの小さい地図43枚を、陸だけで位置を合わせて重ねて出した"""
    r = lambda v: int(v / mp); line = lambda *q: cv2.polylines(m, [np.array([px(*p) for p in q], np.int32)], False, (195, 200, 192), max(1, r(12)))
    cv2.circle(m, px(-2481, -812), r(99), (185, 215, 210), -1)
    cv2.circle(m, px(-2408, -950), r(139), (200, 215, 215), -1)
    cv2.circle(m, px(-2486, -806), r(76), (120, 205, 170), -1)
    cv2.circle(m, px(-2409, -949), r(102), (178, 184, 188), -1)
    line((-2185, -380), (-2262, -600)); line((-2314, -700), (-2352, -812))
    cv2.fillPoly(m, [np.array([px(*p) for p in ((-2325, -612), (-2246, -585), (-2206, -630), (-2240, -704), (-2335, -662))], np.int32)], (205, 215, 215))


PATCHES = {"none": None, "vcr-story-2026": _vcr_story_2026}


def cell_feat(c, cam, half=False, blur=0):
    """コマの特徴。city では、番号や道の名前（細い黒い文字）を先に消す（枠の幅100pxで5px）"""
    st, mpp = style(cam), CAM[cam][0] / c.shape[1]
    if st == "city":
        e = max(3, round(c.shape[1] / 20)) | 1
        c = cv2.morphologyEx(c, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (e, e)))
    if blur:
        c = cv2.GaussianBlur(c, (0, 0), blur)
    if half:
        c = cv2.resize(c, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    return feat(c, mpp * (2 if half else 1), st)


class World:
    def __init__(self, atlas, area=AREA, patch="none"):
        im = cv2.imread(atlas)
        if im is None:
            raise SystemExit(f"地図画像を読めません: {atlas}")
        x0, x1, y0, y1 = area
        self.x0, self.y1 = x0, y1
        w, h = int((x1 - x0) / MP), int((y1 - y0) / MP)
        xs, ys = x0 + (np.arange(w) + 0.5) * MP, y1 - (np.arange(h) + 0.5) * MP
        mx, my = (AX * xs + BX - 0.5).astype(np.float32), (AY * ys + BY - 0.5).astype(np.float32)
        rgb = np.ascontiguousarray(cv2.remap(im.astype(np.float32), np.tile(mx, (h, 1)), np.tile(my[:, None], (1, w)), cv2.INTER_CUBIC))
        if PATCHES[patch]:
            PATCHES[patch](rgb, lambda x, y: (int((x - x0) / MP), int((y1 - y) / MP)))
        small = lambda q: cv2.resize(rgb, None, fx=1 / q, fy=1 / q, interpolation=cv2.INTER_AREA)
        ims = {2: small(2), 4: small(4), 8: cv2.GaussianBlur(small(8), (0, 0), 0.7)}
        self.lv = {(st, q): feat(v, MP * q, st) for st in {style(k) for k in CAM} for q, v in ims.items()}


def cells(files, cols, w, h, rows, n, skip=0, sub=None):
    """シート画像（1枚に rows 行）を1コマずつに切る。sub=(x,y,w,h) はコマの中の切り直し。"""
    ims = []
    for f in files:
        im = cv2.imread(f)
        if im is None:
            raise SystemExit(f"シートを読めません: {f}")
        ims.append(im)
    out = [None] * n
    ow, oh = (100, round(100 * (sub[3] / sub[2]))) if sub else (round(w), round(h))
    x0, y0, sw, sh = sub or (0, 0, w, h)
    for i in range(skip, n):
        r, c = divmod(i - skip, cols)
        f, rr = divmod(r, rows)
        if f >= len(ims):
            break
        if (rr + 1) * h > ims[f].shape[0] + 1 or (c + 1) * w > ims[f].shape[1] + 1:
            continue
        m = np.float32([[sw / ow, 0, c * w + x0 + (sw / ow - 1) / 2], [0, sh / oh, rr * h + y0 + (sh / oh - 1) / 2]])
        q = cv2.warpAffine(ims[f], m, (ow, oh), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        if q.mean() > 6:  # 真っ黒（読み込めなかったコマ）は捨てる
            out[i] = q.astype(np.float32)
    return out


def hide(CS, box):
    """アバターなどで隠れている所（枠に対する割合 x0 y0 x1 y1 を4つずつ）を、照合に使わない青で塗る"""
    for n in range(0, len(box or ()), 4):
        x0, y0, x1, y1 = box[n:n + 4]
        for c in CS:
            if c is not None:
                h, w = c.shape[:2]
                c[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = (255, 0, 0)


def usable(c, cy):
    """照合に使う画素。枠のふち、自分の矢印、青・赤・紫のマークを除く"""
    h, w = c.shape[:2]
    m = np.ones((h, w), np.uint8)
    m[:3] = m[-3:] = 0
    m[:, :3] = m[:, -3:] = 0
    y, x = np.mgrid[:h, :w]
    m[np.hypot(x - 0.5 * w, y - cy * h) < 7] = 0
    if cy < 0.7:  # ヘリ：機首の線と水平の線
        m[(abs(x - 0.5 * w) < 7) & (y < cy * h + 3)] = 0
        m[abs(y - cy * h) < 2] = 0
    hsv = cv2.cvtColor(np.clip(c, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
    hu, s = hsv[..., 0], hsv[..., 1]
    bad = ((s > 125) & (hu > 92) & (hu < 165)) | ((s > 150) & ((hu < 8) | (hu > 172)))
    m[cv2.dilate(bad.astype(np.uint8), np.ones((3, 3))) > 0] = 0
    return m > 0


def coarse(W, c, cam, x0, x1, y0, y1, step=36, dpsi=15, top=5, n=260):
    """範囲の中を（位置×向き）で粗く総当たり。[(一致度, x, y, 向き)]"""
    A, B, k, cx, cy = CAM[cam]
    h, w = c.shape[:2]
    F, m = cell_feat(c, cam, blur=1.6), usable(c, cy)
    Y, X = np.nonzero(m)
    v = (cy * h - Y - 0.5) / w
    ok = k * v < 0.62  # 傾いた表示の、遠すぎる上の端は使わない
    Y, X, v = Y[ok], X[ok], v[ok]
    if len(Y) < 150:
        return []
    s = np.random.default_rng(0).choice(len(Y), min(n, len(Y)), False)
    Y, X, v = Y[s], X[s], v[s]
    d = 1 - k * v
    U, V = A * (X + 0.5 - cx * w) / w / d, B * v / d
    f = F[Y, X]
    f = f - f.mean(0)
    fn = math.sqrt((f * f).sum()) + 1e-6
    if fn / math.sqrt(len(Y)) < 3:  # 模様がない（海だけ・真っ暗）
        return []
    L, mp = W.lv[style(cam), 8], MP * 8
    gx, gy = np.meshgrid(np.arange(x0, x1 + 1, step), np.arange(y0, y1 + 1, step))
    gx, gy, out = gx.ravel(), gy.ravel(), []
    h, w = L.shape[:2]
    T, fv = L.reshape(-1, 3), f.ravel()
    bx, by = ((gx - W.x0) / mp)[:, None], ((W.y1 - gy) / mp)[:, None]
    for p in range(0, 360, dpsi):
        a = math.radians(p)
        E, N = (U * math.cos(a) + V * math.sin(a)) / mp, (-U * math.sin(a) + V * math.cos(a)) / mp
        i = np.clip((bx + E).astype(np.int32), 0, w - 1)
        j = np.clip((by - N).astype(np.int32), 0, h - 1)
        R = T.take(j * w + i, 0).reshape(len(gx), -1)
        S = np.stack([R[:, z::3].sum(1) for z in range(3)], 1)  # f は平均が0なので、R の平均は分母だけで引けばよい
        sc = (R @ fv) / (np.sqrt(np.maximum(np.einsum("nk,nk->n", R, R) - (S * S).sum(1) / len(Y), 0)) + 1e-6) / fn
        for q in np.argsort(-sc)[:2]:
            out.append((float(sc[q]), float(gx[q]), float(gy[q]), p))
    out.sort(reverse=True)
    return out[:top]


class _Fit:
    def __init__(self, W, F, m, base, lv, st):
        A, B, k, cx, cy = base
        h, w = F.shape[:2]
        Y, X = np.nonzero(m)
        v = (cy * h - Y - 0.5) / w
        d = 1 - k * v
        ok = d > 0.3
        self.U = (A * (X + 0.5 - cx * w) / w / d)[ok].astype(np.float32)
        self.V = (B * v / d)[ok].astype(np.float32)
        f = F[Y[ok], X[ok]]
        self.f = f - f.mean(0)
        self.n = math.sqrt((self.f**2).sum()) + 1e-6
        self.W, self.L, self.mp = W, W.lv[st, lv], MP * lv

    def __call__(self, p):
        a = math.radians(p[2])
        c, s = math.cos(a), math.sin(a)
        mx = (p[0] + self.U * c + self.V * s - self.W.x0) / self.mp - 0.5
        my = (self.W.y1 - p[1] + self.U * s - self.V * c) / self.mp - 0.5
        R = cv2.remap(self.L, mx.astype(np.float32)[None], my.astype(np.float32)[None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
        R = R - R.mean(0)
        return float((R * self.f).sum() / self.n / (math.sqrt((R * R).sum()) + 1e-6))


def cma(f, x0, s0, it=60, lam=24, seed=0):
    """CMA-ES（小さな自前実装）。f を最大にする点を探す"""
    rng = np.random.default_rng(seed)
    n, m, D = len(x0), np.array(x0, float), np.array(s0, float)
    C, sg, mu = np.eye(n), 1.0, lam // 2
    w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1))
    w /= w.sum()
    me = 1 / (w**2).sum()
    cs = (me + 2) / (n + me + 5)
    ds, cc, c1 = 1 + cs, 4 / (n + 4), 2 / ((n + 1.3) ** 2 + me)
    cm = min(1 - c1, 2 * (me - 2 + 1 / me) / ((n + 2) ** 2 + me))
    ps, pc, ch, best = np.zeros(n), np.zeros(n), math.sqrt(n) * (1 - 1 / (4 * n)), (-9, m.copy())
    for _ in range(it):
        e, V = np.linalg.eigh(C)
        e = np.sqrt(np.maximum(e, 1e-12))
        Y = (rng.standard_normal((lam, n)) * e) @ V.T
        X = m + sg * Y * D
        fs = np.array([f(x) for x in X])
        o = np.argsort(-fs)
        if fs[o[0]] > best[0]:
            best = (float(fs[o[0]]), X[o[0]].copy())
        yw = w @ Y[o[:mu]]
        m = m + sg * yw * D
        ps = (1 - cs) * ps + math.sqrt(cs * (2 - cs) * me) * (V @ ((V.T @ yw) / e))
        sg *= math.exp(min(1, (cs / ds) * (np.linalg.norm(ps) / ch - 1)))
        pc = (1 - cc) * pc + math.sqrt(cc * (2 - cc) * me) * yw
        C = (1 - c1 - cm) * C + c1 * np.outer(pc, pc) + cm * sum(wi * np.outer(y, y) for wi, y in zip(w, Y[o[:mu]]))
        if sg < 1e-3:
            break
    return best


def refine(W, c, cam, cand, seed=0, it=14):
    """粗い候補のまわりを細かく合わせる。(一致度, [x, y, 向き])"""
    base = CAM[cam]
    m = usable(c, base[4])
    hf = cell_feat(c, cam, half=True)
    hm = cv2.resize(m.astype(np.uint8), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA) > 0
    f, best = _Fit(W, hf, hm, base, 4, style(cam)), (-9, None)
    for r in cand:
        b = cma(f, [r[1], r[2], r[3]], [16, 16, 5], it, 10, seed)
        if b[0] > best[0]:
            best = b
    return cma(_Fit(W, cell_feat(c, cam), m, base, 2, style(cam)), best[1], [4, 4, 1], 5, 8, seed)


def viterbi(C, step, vmax=None):
    """コマごとの候補 {i: [[一致度, x, y, 向き, 種類], ...]} から、つながりの良い1本を選ぶ"""
    vm = {**VMAX, **(vmax or {})}
    I, S, B = sorted(C), [], []
    for n, i in enumerate(I):
        s_, b_ = [], []
        for r in C[i]:
            best = (0.0 if n == 0 else -0.4, None)
            for l in range(max(0, n - 4), n):
                j = I[l]
                dt = step * (i - j)
                for k, q in enumerate(C[j]):
                    d = math.hypot(r[1] - q[1], r[2] - q[2])
                    lim = (vm[r[4]] if r[4] == q[4] else 45) * dt
                    pen = (max(0, d - lim) / 50) ** 2 * 0.4 + 0.05 * min(d / lim, 3) + (0.25 if r[4] != q[4] else 0) + 0.02 * (i - j - 1)
                    s = S[l][k] - min(pen, 1.6)
                    if s > best[0]:
                        best = (s, (l, k))
            s_.append(best[0] + max(0, r[0] - 0.45) * 1.2)
            b_.append(best[1])
        S.append(s_)
        B.append(b_)
    if not I:
        return {}
    e = max((S[n][k], (n, k)) for n in range(max(0, len(I) - 4), len(I)) for k in range(len(S[n])))[1]
    P = {}
    while e:
        P[I[e[0]]] = C[I[e[0]]][e[1]]
        e = B[e[0]][e[1]]
    return dict(sorted(P.items()))
