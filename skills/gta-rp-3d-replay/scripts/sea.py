# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""海の上の施設（オイルリグなど）にいる人の位置を、ミニマップに映る「海の深さの境目の線」で測る。陸も番地も映らない所で使う

  uv run sea.py lines <場面> <基準の id>@<h:mm:ss> <id>=<開始>-<終了> [<id>=… …]   線の地図を作る → build/measured/sea-lines.json。同じ場所にいる2〜4人の、下に帯や顔が重ならない区間を渡す
  uv run sea.py fit   <場面> <id> [<id>…] [--start h:mm:ss --end h:mm:ss]            その線に、5秒おきのコマを1つずつ合わせる → build/measured/sea.json（すでにある人は差しかえる）

出てくる座標は「線の地図の中だけの座標」（m）。原点は、基準のコマで本人がいた所、x は基準のコマの画面の右、y は上。施設の形・本当の方角とのずれは、画面の景色で場所が分かるコマ
（階段の下、ヘリポートの真ん中など）を3つ以上使って、spec.py の中で直す。1人ぶん（35分）で30秒〜1分。階（高さ）は出ないので、景色で決める"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json, math, sys, time
from pathlib import Path
import cv2
import numpy as np
from minimap import CAM

W, H = 343, 248  # ミニマップをこの大きさにそろえる（392m 分）
T = lambda s: sum(float(v) * 60 ** i for i, v in enumerate(reversed(s.split(":"))))
hms = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"


class Man:
    """1人ぶんの切り出し（build/cap/<id>-2.z.webp）から、時刻 t のミニマップを出す"""
    def __init__(s, B, k):
        c = json.load(open(B / "auto.json"))["people"][k]; s.v = json.load(open(B / "screens.json"))[k]; z = c["crop"]["z"]; m = [v / 100 for v in s.v["map"]]; f = B / f"cap/{k}-2.z"
        s.w, s.h, s.cols, s.n = map(int, f.with_suffix(".z.meta").read_text().split(",")[:4]); s.im = cv2.imread(str(f.with_suffix(".z.webp"))); s.t0 = json.load(open(B / f"measured/{k}.json"))["t0"]
        s.b = ((m[0] - z[0]) / z[2] * s.w, (m[1] - z[1]) / z[3] * s.h, (m[2] - z[0]) / z[2] * s.w, (m[3] - z[1]) / z[3] * s.h)

    def at(s, t):
        i = min(s.n - 1, max(0, round((t - s.t0) / 5))); b = s.b; M = np.float32([[(b[2] - b[0]) / W, 0, i % s.cols * s.w + b[0]], [0, (b[3] - b[1]) / H, i // s.cols * s.h + b[1]]])
        return cv2.warpAffine(s.im, M, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP).astype(np.float32)

    def times(s, a, b): return [s.t0 + 5 * i for i in range(s.n) if a <= s.t0 + 5 * i <= b]

    def hide(s, c, t, band=None):
        """顔の枠・無線の一覧（screens.json の hide）と、倒れている間に下へ出る帯を、照合に使わない色で塗る。帯の始まる行も返す（無ければ 0）"""
        m = s.v["map"]; L = s.v.get("hide", []); c = c.copy()
        for q in s.v.get("changes", []):
            if t >= T(q["from"]): L = q.get("hide", L)
        for a, b, d, e in L:
            x = lambda z: int(np.clip((z - m[0]) / (m[2] - m[0]), 0, 1) * W); y = lambda z: int(np.clip((z - m[1]) / (m[3] - m[1]), 0, 1) * H); c[max(0, y(b) - 3):y(e) + 4, max(0, x(a) - 3):x(d) + 4] = (255, 0, 0)
        if band: c[band - 12:] = (255, 0, 0); return c, band
        g = cv2.GaussianBlur(c[..., 1], (0, 0), 1); d = g[4:] - g[:-4]; lo = H // 2; j = np.where(((np.mean(d < -12, axis=1) > 0.8) & (np.median(d, axis=1) < -18))[lo:H - 6])[0]; return c, int(lo + j[0]) if len(j) else 0


def edges(c, minlen):
    """1コマから線を取り出す → [x右, y上, 明るい側への向き nx, ny]。自分の位置が原点（m）"""
    q = cv2.GaussianBlur(c[..., 1] * 0.5 + c[..., 2] * 0.5, (0, 0), 1.5); gx = cv2.Sobel(q, cv2.CV_32F, 1, 0) / 8; gy = cv2.Sobel(q, cv2.CV_32F, 0, 1) / 8; m = np.hypot(gx, gy) + 1e-6
    E = cv2.Canny((gx * 64).astype(np.int16), (gy * 64).astype(np.int16), 64 * 1.6, 64 * 3.5) > 0; E[:7] = 0; E[-7:] = 0; E[:, :7] = 0; E[:, -7:] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(E.astype(np.uint8), connectivity=8); yy, xx = np.where(np.isin(lab, [i for i in range(1, n) if st[i, 2] + st[i, 3] > minlen])); f = 392 / W
    return np.stack([(xx + 0.5 - 0.5 * W) * f, -(yy + 0.5 - 0.742 * H) * f, gx[yy, xx] / m[yy, xx], -gy[yy, xx] / m[yy, xx]], 1)


def thin(P, sp=2.0):
    """2m のます目ごとに1点へまとめる。向きがばらばらなます目は捨てる"""
    g = {}
    for p in P: g.setdefault((round(p[0] / sp), round(p[1] / sp)), []).append(p)
    M = [np.mean(v, 0) for v in g.values()]; return np.array([(m[0], m[1], *(m[2:] / math.hypot(*m[2:]))) for m in M if math.hypot(*m[2:]) > 0.6])


class Fit:
    """線の地図 C（[x, y, nx, ny]）に、1コマを合わせる"""
    def __init__(s, C): s.C = np.array(C, float); s.mask = None

    def prep(s, c, sg):
        q = cv2.GaussianBlur(c[..., 1] * 0.5 + c[..., 2] * 0.5, (0, 0), sg); gx = cv2.Sobel(q, cv2.CV_32F, 1, 0) / 8 * sg; gy = cv2.Sobel(q, cv2.CV_32F, 0, 1) / 8 * sg; m = np.maximum(np.hypot(gx, gy), 2.5); M = np.zeros((H, W), np.float32); M[5:-5, 5:-5] = 1
        hi, lo = c.max(2), c.min(2); bad = ((hi - lo > 110) | (hi < 45) | ((c[..., 2] > c[..., 1] + 40) & (c[..., 2] > c[..., 0] + 10))).astype(np.uint8); M *= 1 - cv2.dilate(bad, np.ones((7, 7)))  # 人の印・線・塗りつぶした所
        z = (c[..., 0] > 250) & (c[..., 1] < 2) & (c[..., 2] < 2); s.mask = cv2.dilate(z.astype(np.uint8), np.ones((9, 9))) > 0 if z.any() else None; return gx / m * M, gy / m * M

    def pix(s, cam, X, Y, x, y, a):
        A, b, k, cx, cy = CAM[cam]; dx, dy = X - x, Y - y; r = dx * math.cos(a) - dy * math.sin(a); u = dx * math.sin(a) + dy * math.cos(a); d = b + k * u; ok = d > b * 0.2; v = np.where(ok, u / np.where(ok, d, 1), 9); return cx * W + r * (1 - k * v) / A * W, cy * H - v * W

    def score(s, G, cam, P, x, y, a):
        X, Y, nx, ny = P.T; px, py = s.pix(cam, X, Y, x, y, a); qx, qy = s.pix(cam, X + nx * 3, Y + ny * 3, x, y, a); L = np.hypot(qx - px, qy - py) + 1e-6; i = np.round(px).astype(int); j = np.round(py).astype(int); A = CAM[cam]
        o = (i >= 5) & (j >= 5) & (i < W - 5) & (j < H - 5) & (np.hypot(px - A[3] * W, py - A[4] * H) > 0.035 * W); i, j = np.where(o, i, 0), np.where(o, j, 0); v = (G[0][j, i] * (qx - px) / L + G[1][j, i] * (qy - py) / L) * o; n = o.sum(-1); return v.sum(-1) / np.sqrt(n + 25), n, v.sum(-1) / np.maximum(n, 1)

    def coarse(s, G, P, xs, ys, ST):
        """徒歩の縮尺だけ。向きごとに、位置の格子を一度に"""
        A, _, _, cx, cy = CAM["F"]; X, Y, nx, ny = P.T; f = W / A; gx, gy = (v.ravel() for v in np.meshgrid(xs, ys)); O = []
        for a in ST:
            c, n_ = math.cos(a), math.sin(a); r = (X * c - Y * n_) * f; u = (X * n_ + Y * c) * f; nr = nx * c - ny * n_; nu = nx * n_ + ny * c; sr = (gx * c - gy * n_) * f; su = (gx * n_ + gy * c) * f
            i = np.round(cx * W + r[None] - sr[:, None]).astype(np.int32); j = np.round(cy * H - u[None] + su[:, None]).astype(np.int32); o = (i >= 5) & (j >= 5) & (i < W - 5) & (j < H - 5); q = np.where(o, j * W + i, 0); v = (G[0].ravel()[q] * nr - G[1].ravel()[q] * nu) * o; O.append(v.sum(1) / np.sqrt(o.sum(1) + 25))
        return np.array(O), gx, gy

    def frame(s, c, rad=120, K=5):
        """→ [(点, x, y, 画面の上の向き, 使えた線の点の数, 一致度 -1〜1)]"""
        G4, G, P = s.prep(c, 4.0), s.prep(c, 1.6), s.C; ST = np.radians(np.arange(0, 360, 5)); g = np.arange(-rad, rad + 1, 7); O, gx, gy = s.coarse(G4, P[::5], g, g, ST); o = []
        for _ in range(9):
            i, j = np.unravel_index(O.argmax(), O.shape)
            if O[i, j] < 1: break
            x, y, a = gx[j], gy[j], ST[i]
            for st, g_, p in ((3, G4, P[::3]), (1.5, G, P[::2]), (0.7, G, P[::2])):
                for _ in range(3):
                    X, Y = np.meshgrid(np.arange(-2, 3) * st + x, np.arange(-2, 3) * st + y); X = X.ravel()[:, None]; Y = Y.ravel()[:, None]; best = None
                    for k in range(-2, 3):
                        an = a + math.radians(k * st * 0.8); v = s.score(g_, "F", p, X, Y, an)[0]; z = int(np.argmax(v))
                        if best is None or v[z] > best[0]: best = (v[z], X[z, 0], Y[z, 0], an)
                    if best[1:] == (x, y, a): break
                    _, x, y, a = best
            sc, n, m = s.score(G, "F", P, x, y, a); f = 1.0
            if s.mask is not None:
                px, py = s.pix("F", P[:, 0], P[:, 1], x, y, a); u, w = np.round(px).astype(int), np.round(py).astype(int); q = (u >= 5) & (w >= 5) & (u < W - 5) & (w < H - 5); f = float((q & ~s.mask[np.where(q, w, 0), np.where(q, u, 0)]).sum() / max(q.sum(), 1))
            o.append((float(sc), float(x), float(y), math.degrees(a) % 360, int(n * f), float(m / max(f, 0.25)))); O[np.ix_(np.abs((np.arange(len(ST)) - i + 36) % 72 - 36) <= 3, np.hypot(gx - gx[j], gy - gy[j]) < 15)] = -9
        r = []
        for q in sorted(o, reverse=True):
            if all(math.hypot(q[1] - p[1], q[2] - p[2]) > 4 or abs((q[3] - p[3] + 180) % 360 - 180) > 6 for p in r): r.append(q)
        return r[:K]


def votes(L, need=2, frac=0.3, sp=2.0):
    """L = [(線の点, (x, y, 向き))]。見えるはずのコマの3割以上が「線がある」と言った所だけを残す"""
    g = {}
    for n, (P, _) in enumerate(L):
        for p in P: g.setdefault((round(p[0] / sp), round(p[1] / sp)), {}).setdefault(n, p)
    X = np.array(list(g)); C = np.zeros(len(X)); o = []
    for _, (x, y, a) in L:
        dx = X[:, 0] * sp - x; dy = X[:, 1] * sp - y; r = dx * math.cos(a) - dy * math.sin(a); u = dx * math.sin(a) + dy * math.cos(a); C += (abs(r) < 188) & (u < 200) & (u > -68)
    for k, cov in zip(g, C):
        if len({n for i in (-1, 0, 1) for j in (-1, 0, 1) for n in g.get((k[0] + i, k[1] + j), ())}) >= max(need, frac * cov): o += g[k].values()
    return thin(np.array(o), sp)


def lines(B, a):
    k, t = a.ref.split("@"); F = Fit(thin(edges(Man(B, k).at(T(t)), 120))); print("基準のコマの線", len(F.C)); R = []
    for q in a.id:
        k, s = q.split("="); u, v = s.split("-"); M = Man(B, k); R += [(k, t, M.hide(M.at(t), t)[0]) for t in M.times(T(u), T(v))]
    for it in range(4):
        L = []
        for k, t, c in R:
            r = F.frame(c, 110, 2)
            if r and r[0][5] > (0.62 if it else 0.7) and r[0][4] > 60 and (len(r) < 2 or r[0][0] - r[1][0] > 0.6):
                _, x, y, d, *_ = r[0]; P = edges(c, 70); e, n = math.cos(math.radians(d)), math.sin(math.radians(d)); L.append((np.stack([x + P[:, 0] * e + P[:, 1] * n, y - P[:, 0] * n + P[:, 1] * e, P[:, 2] * e + P[:, 3] * n, -P[:, 2] * n + P[:, 3] * e], 1), (x, y, math.radians(d))))
        if not L: sys.exit("基準のコマと合うコマが無い。海の色の境目がはっきり見えるコマを基準にする")
        F.C = votes(L); print(f"{it + 1}回目 使えたコマ {len(L)}/{len(R)} 線の点 {len(F.C)}", flush=True)
    (B / "measured/sea-lines.json").write_text(json.dumps([[round(float(v), 2) for v in p] for p in F.C], separators=(",", ":")))


def chain(L, vmax=7.5):
    """L = [(時刻, 候補)] → 人の速さでつながる1本"""
    best = []
    for t, c in L:
        cur = []
        for q in c:
            e = -(q[5] - 0.5) * 10 * min(1, q[4] / 150)
            if best: pt, pe, pc = best[-1]; m = min((z[0] + max(0, math.dist(q[1:3], p[1:3]) - vmax * (t - pt) - 3) * 0.35 + math.dist(q[1:3], p[1:3]) * 0.012, i) for i, (z, p) in enumerate(zip(pe, pc))); cur.append((m[0] + e, m[1]))
            else: cur.append((e, None))
        best.append((t, cur, c))
    o = []; i = int(np.argmin([q[0] for q in best[-1][1]]))
    for t, cur, c in reversed(best): o.append((t, c[i])); i = cur[i][1]
    return o[::-1]


def fit(B, a):
    out = B / "measured/sea.json"; F = Fit(json.load(open(B / "measured/sea-lines.json")))
    for k in a.id:
        s = time.time(); M = Man(B, k); C = {t: c for t in M.times(T(a.start) if a.start else 0, T(a.end) if a.end else 1e9) if (c := M.at(t)).std() >= 4}; ts = sorted(C); D = {t: M.hide(C[t], t)[1] for t in ts}; L = []
        for i, t in enumerate(ts):
            v = [D[u] for u in ts[max(0, i - 3):i + 4] if D[u]]; r = [q for q in F.frame(M.hide(C[t], t, int(np.median(v)) if len(v) >= 3 else 0)[0]) if q[5] > 0.55 and q[4] > 60]
            if r: L.append((t, r))
        P = chain(L) if L else []; R = json.load(open(out)) if out.exists() else {}; R[k] = {f"{t:g}": [round(q[1], 1), round(q[2], 1), round(q[3]), round(q[5], 2)] for t, q in P}; out.write_text(json.dumps(R, separators=(",", ":"))); print(f"{k} {len(ts)}コマのうち {len(P)}コマに候補。一致度0.8以上 {sum(q[5] >= 0.8 for _, q in P)}  {time.time() - s:.0f}秒", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="do", required=True)
    q = s.add_parser("lines"); q.add_argument("scene"); q.add_argument("ref"); q.add_argument("id", nargs="+")
    q = s.add_parser("fit"); q.add_argument("scene"); q.add_argument("id", nargs="+"); q.add_argument("--start"); q.add_argument("--end")
    a = p.parse_args(); {"lines": lines, "fit": fit}[a.do](Path(a.scene).resolve() / "build", a)
