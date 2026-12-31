"""車が測れなかった間を、道路に沿ってつなぐ共通部品（solve_tracks.py と、場面ごとの build.py から使う）"""
import base64, math, re, zlib
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

COST = np.array([60, 6, 5, 6, 1, 25, 1.4], float)  # 海・砂浜・地面・緑地・道路・建物・土の道
OFF = np.array([40, 4, 3, 4, 1, 15, 1.2], float)   # 道すじを選ぶとき（match）の、道の外を通る費用


class Roads:
    def __init__(self, mapmask, dx=0, dy=0):
        """mapmask: maps/flat/roads.js（島全体。細い道と土の道も入っている）か、maps/<街>/mapmask.js。dx, dy は、場面の map.js で地図をずらしているときの同じずれ"""
        s = open(mapmask).read(); W, H, C, X, Y = (float(re.search(rf"\b{k}: (-?[\d.]+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1")); self.W, self.H, self.C, self.X, self.Y = int(W), int(H), C, X + dx, Y + dy
        self.M = np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64: "([^"]+)"', s)[1]), -15), np.uint8).reshape(self.H, self.W); self.R = (self.M == 4) | (self.M == 6)

    def draw(self, pts, w=12):
        """地図に無い道（サーバーが足したトンネルなど）を、中心線 [[x, y, …], …] で描き足す"""
        self.M = self.M.copy()
        for a, b in zip(pts, pts[1:]):
            for u in np.linspace(0, 1, max(2, int(np.hypot(b[0] - a[0], b[1] - a[1]) / 2))):
                i, j = (a[0] + (b[0] - a[0]) * u - self.X) / self.C, (self.Y - a[1] - (b[1] - a[1]) * u) / self.C; r = w / 2 / self.C
                self.M[max(0, int(j - r)):int(j + r) + 1, max(0, int(i - r)):int(i + r) + 1] = 4
        self.R = (self.M == 4) | (self.M == 6); self.__dict__.pop("_edge", None)

    def near(self, x, y, r=2):
        """r マス（1マス6m）以内に道路があるか"""
        i, j = int((x - self.X) / self.C), int((self.Y - y) / self.C)
        return bool(self.R[max(0, j - r):j + r + 1, max(0, i - r):i + r + 1].any())

    def fill(self, u, v, detour=None):
        """u=(秒,x,y,…) から v までの、道路に沿った途中の点 [(秒, x, y, ばらつき)]。detour: 直線のこの倍より遠回りになるなら、つながない"""
        MW, MH, MC, MX, MY, MASK = self.W, self.H, self.C, self.X, self.Y, self.M
        x0, y0, x1, y1 = *u[1:3], *v[1:3]; L = math.hypot(x1 - x0, y1 - y0); pad = max(120, L * 0.45)
        if L < 40 or v[0] - u[0] > 100:
            return []
        c0, c1 = (int(max(0, min(MW - 1, (f - MX) / MC))) for f in (min(x0, x1) - pad, max(x0, x1) + pad)); r0, r1 = (int(max(0, min(MH - 1, (MY - f) / MC))) for f in (max(y0, y1) + pad, min(y0, y1) - pad))
        W, H = c1 - c0 + 1, r1 - r0 + 1; k = COST[MASK[r0:r1 + 1, c0:c1 + 1]]; at = lambda x, y: (min(max(int((MY - y) / MC) - r0, 0), H - 1), min(max(int((x - MX) / MC) - c0, 0), W - 1)); s, e = at(x0, y0), at(x1, y1)
        I = np.arange(W * H).reshape(H, W); A, B2, C2 = [], [], []
        for dy, dx, d in ((0, 1, 1), (1, 0, 1), (1, 1, 1.414), (1, -1, 1.414)):
            p, q = (slice(0, H - dy), slice(max(0, -dx), W - max(0, dx))), (slice(dy, H), slice(max(0, dx), W + min(0, dx))); A.append(I[p].ravel()); B2.append(I[q].ravel()); C2.append(((k[p] + k[q]) / 2 * d).ravel())
        _, pre = dijkstra(csr_matrix((np.concatenate(C2), (np.concatenate(A), np.concatenate(B2))), (W * H, W * H)), False, I[s], True); L2, n = [], I[e]
        while n >= 0:
            L2.append((MX + (n % W + c0 + 0.5) * MC, MY - (n // W + r0 + 0.5) * MC)); n = pre[n]
        X = np.array([(x0, y0)] + L2[::-1][1:-1] + [(x1, y1)]); K9 = np.pad(X, ((2, 2), (0, 0)), "edge"); X = sum(K9[i:i + len(X)] for i in range(5)) / 5  # 格子のぎざぎざをならす
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(X, axis=0).T))]
        if detour and d[-1] > L * detour:
            return []
        ts = np.arange(u[0] + 1.5, v[0] - 1, 1.5); f = (ts - u[0]) / (v[0] - u[0]) * d[-1]
        return [(float(t), float(a0), float(b0), 5) for t, a0, b0 in zip(ts, np.interp(f, d, X[:, 0]), np.interp(f, d, X[:, 1]))]


    def match(self, ob, hand=()):
        """車・バイクの測定点 [(秒, x, y, ばらつき)] を、道を通る1本の道すじに当てはめる → 同じ形の点（道の上に寄せ、間を約1秒おきに埋める）

        点ごとに「近くの道の上」と「測ったまま」の候補を持ち、前後を道でつないだときの遠回りがいちばん小さい組を選ぶ。
        点の間をまっすぐつなぐと曲がり角で区画を横切り、点ごとに近い道へ寄せると隣の道へ跳ぶ。続きで選ぶと、どちらも起きない。
        ゆっくりの所（駐車場・庭）と、道から遠い所は測ったまま。1点だけ寄り道になる点は、読み違いとして飛ばす（hand = 手で書いた点の時刻。これは飛ばさない）
        """
        from scipy.interpolate import PchipInterpolator
        ob = sorted({o[0]: o for o in sorted(ob, key=lambda o: -o[3])}.values()); n = len(ob)  # 同じ時刻に2つあれば、ばらつきの小さいほう
        if n < 2: return ob
        gap = lambda i, j: math.dist(ob[i][1:3], ob[j][1:3]); rate = [max(gap(i, j) / max(ob[max(i, j)][0] - ob[min(i, j)][0], 0.5) for j in (i - 1, i + 1) if 0 <= j < n) for i in range(n)]
        near = [min(gap(i, j) / max(abs(ob[j][0] - ob[i][0]), 0.5) for j in (i - 1, i + 1) if 0 <= j < n) for i in range(n)]
        C = [self._spots(o, rate[i], near[i]) for i, o in enumerate(ob)]
        best, back, way = [[c[2] for c in C[0]]], [[None] * len(C[0])], {}

        apart = lambda i, j: ob[j][0] - ob[i][0] > 400  # これより長く読めない間は、つながない

        def link(i, j, base):  # i 番目から j 番目へつなぐときの、(費用, 前の点, 前の候補) を候補ごとに
            dt = ob[j][0] - ob[i][0]; o = [(1e9, None, None)] * len(C[j])
            if apart(i, j): k = int(np.argmin(best[i])); return [(best[i][k] + base, i, k)] * len(C[j])
            for k, c in enumerate(C[i]):
                if dt > 100 and k != int(np.argmin(best[i])): continue  # 長い間は計算が重いので、いちばんよい候補からだけ
                L = [math.dist(c[:2], q[:2]) for q in C[j]]; W = self._ways(c, [q for q, d in zip(C[j], L) if d >= 18]) if max(L) >= 18 else None; it = iter(W or ())
                for m, d in enumerate(L):
                    r = next(it) if W is not None and d >= 18 else (d, None, d); way[i, k, j, m] = None if r[2] > (85 if dt <= 20 else 110) * dt else r[1]  # 道を通ると間に合わない所は、まっすぐ
                    v = best[i][k] + base + min(max(0.0, r[0] - d) / 12, 14) + (6 if r[2] / max(dt, 0.5) > 75 else 0)
                    if v < o[m][0]: o[m] = (v, i, k)
            return o
        for j in range(1, n):
            o = link(j - 1, j, 0)
            if 1 < j and ob[j - 1][3] > 2.6 and ob[j - 1][0] not in hand and ob[j][0] - ob[j - 2][0] <= 25 and gap(j - 2, j - 1) + gap(j - 1, j) > 1.6 * gap(j - 2, j) + 40:  # 行って戻る1点
                o = [min(p, q, key=lambda z: z[0]) for p, q in zip(o, link(j - 2, j, 3.5))]
            best.append([v[0] + c[2] for v, c in zip(o, C[j])]); back.append([v[1:] for v in o])
        j, m = n - 1, int(np.argmin(best[-1])); T = [(j, m)]
        while back[j][m]: j, m = back[j][m]; T.append((j, m))
        T.reverse(); out = []; run = [[T[0]]]
        for a, b in zip(T, T[1:]): run.append([b]) if apart(a[0], b[0]) else run[-1].append(b)
        for r in run:
            X = [np.array([C[i][k][:2]]) for i, k in r[:1]]; S = [0.0]
            for (i, k), (j, m) in zip(r, r[1:]):
                w = way.get((i, k, j, m)); w = np.array([C[i][k][:2], C[j][m][:2]]) if w is None else w; X.append(w[1:]); S.append(S[-1] + float(np.hypot(*np.diff(w, axis=0).T).sum()))
            X = np.concatenate(X); D = np.r_[0, np.cumsum(np.hypot(*np.diff(X, axis=0).T))]; tt = [ob[i][0] for i, _ in r]; f = PchipInterpolator(tt, S) if len(r) > 1 else None
            for (i, k), nx in zip(r, r[1:] + [None]):
                o = ob[i]; c = C[i][k]; out.append((o[0], c[0], c[1], 1.0 if o[3] <= 2.6 else o[3] if c[3] else min(o[3], 3.0)))
                if nx is None or math.dist(c[:2], C[nx[0]][nx[1]][:2]) < 12: continue
                u, v = o[0], ob[nx[0]][0]; m = int((v - u) / 1.0); ts = np.linspace(u, v, max(m, 1) + 1); q = f(ts); li = np.interp(ts, [u, v], f([u, v]))
                top, av = float((np.diff(q) / np.diff(ts)).max()), float(li[-1] - li[0]) / (v - u); lim = max(av, 62.0)
                if top > lim: w = (top - lim) / max(top - av, 1e-6); q = q * (1 - w) + li * w  # なめらかにしたせいで速すぎる所は、同じ速さに近づける
                ts, q = ts[1:-1], q[1:-1]
                out += [(float(t), float(x), float(y), 3.0 if way.get((i, k, *nx)) is not None else 6.0) for t, x, y in zip(ts, np.interp(q, D, X[:, 0]), np.interp(q, D, X[:, 1]))]
        return sorted(out)

    def _spots(self, o, rate, near):
        """1点の候補 [(x, y, 費用, 測ったままか)]"""
        t, x, y, e = o[:4]; raw = (x, y, 0.0, True)
        if e <= 2.6 or near < 3: return [raw]  # 乗り降りした場所、止まっている・ゆっくりの所
        from scipy.ndimage import label
        e = max(e, 5); r = min(3.2 * e, 26 if e < 20 else 84); k = int(r / self.C) + 1; i, j = int((x - self.X) / self.C), int((self.Y - y) / self.C)
        if not (k <= i < self.W - k and k <= j < self.H - k): return [raw]
        if self.R[j, i]: here = [(x, y, 0.0, False)]
        else: here = []
        w = self.R[j - k:j + k + 1, i - k:i + k + 1]; lb, n = label(w, np.ones((3, 3))); J, I = np.nonzero(w); X, Y = self.X + (I + i - k + 0.5) * self.C, self.Y - (J + j - k + 0.5) * self.C; d = np.hypot(X - x, Y - y); o = []; mine = lb[k, k]
        for c in range(1, n + 1):
            m = np.nonzero(lb[J, I] == c)[0]; b = m[int((d[m] + 3 * self.edge()[J[m] + j - k, I[m] + i - k]).argmin())]
            if c != mine and d[b] <= r: o.append((float(X[b]), float(Y[b]), float(d[b] ** 2 / (2 * e * e)), False))
        return here + o + ([] if here else [(x, y, 4.5 if min(rate, near * 3) > 8 else 2.0, True)])

    def edge(self):
        """道のマスのうち、縁にあるもの（道のまん中を通らせるため）"""
        if not hasattr(self, "_edge"): from scipy.ndimage import binary_erosion; self._edge = self.R & ~binary_erosion(self.R, np.ones((3, 3)))
        return self._edge

    def _ways(self, a, B):
        """a から B のそれぞれへ、道を通る道すじ [(費用m, 道すじ, 長さm)]。道の外は、通れるが高くつく"""
        pts = np.array([a[:2]] + [b[:2] for b in B]); pad = max(90, float(np.ptp(pts, 0).max()) * 0.4); at = lambda x, y: (min(max(int((self.Y - y) / self.C), 0), self.H - 1), min(max(int((x - self.X) / self.C), 0), self.W - 1))
        (r0, c0), (r1, c1) = at(pts[:, 0].min() - pad, pts[:, 1].max() + pad), at(pts[:, 0].max() + pad, pts[:, 1].min() - pad); H, W = r1 - r0 + 1, c1 - c0 + 1
        k = OFF[self.M[r0:r1 + 1, c0:c1 + 1]] + 0.2 * self.edge()[r0:r1 + 1, c0:c1 + 1]; I = np.arange(W * H).reshape(H, W); A, Q, V = [], [], []
        for dy, dx, d in ((0, 1, 1), (1, 0, 1), (1, 1, 1.414), (1, -1, 1.414)):
            p, q = (slice(0, H - dy), slice(max(0, -dx), W - max(0, dx))), (slice(dy, H), slice(max(0, dx), W + min(0, dx))); A.append(I[p].ravel()); Q.append(I[q].ravel()); V.append(((k[p] + k[q]) / 2 * d).ravel())
        cell = lambda p: (lambda r, c: I[r - r0, c - c0])(*at(*p[:2])); D, pre = dijkstra(csr_matrix((np.concatenate(V), (np.concatenate(A), np.concatenate(Q))), (W * H, W * H)), False, cell(a), True); o = []
        for b in B:
            n = cell(b); L = []; cost = float(D[n]) * self.C
            while n >= 0: L.append((self.X + (n % W + c0 + 0.5) * self.C, self.Y - (n // W + r0 + 0.5) * self.C)); n = pre[n]
            X = np.array([a[:2]] + L[::-1][1:-1] + [b[:2]]); K = np.pad(X, ((2, 2), (0, 0)), "edge"); Z = sum(K[i:i + len(X)] for i in range(5)) / 5; Z[0], Z[-1] = X[0], X[-1]
            o.append((cost * 0.95, Z, float(np.hypot(*np.diff(Z, axis=0).T).sum())))  # 0.95：マス目の斜めは、本当の長さより少し長く出る
        return o


def steady(P, C, sec=8, hold=None, bare=None):
    """車の高さの候補に、前後 sec 秒の床の高さを足す。P = [(t, x, y, …)]、C = [[(高さ, 重み), …], …]

    測定が数mずれたり、測れない間を直線でつないだりすると、車の真下に「建物の屋根」や「川底」しか無い瞬間がある。
    そのままだと、道から屋根へ跳び乗り、橋から水の中へ沈む。前後の道の高さも選べるようにして、続いているほうを採らせる
    hold: 点ごとに True なら、候補を足さず、よその候補にも使わない（地下にいる間や、高さを指定した所）
    bare: 点ごとに True なら、床のデータが無く地面しか分からない所（山など）。前と後の両方に近い高さの道があるときだけ足す（橋かトンネル）。片方だけだと、坂の先の低い道へ、地面の下をまっすぐ進んでしまう
    """
    o = []
    for n, (p, c) in enumerate(zip(P, C)):
        L = {}; side = {-1: [], 1: []}
        if hold and hold[n]:
            o.append(list(c)); continue
        for step in (-1, 1):
            j = n + step
            while 0 <= j < len(P) and abs(P[j][0] - p[0]) <= sec and not (hold and hold[j]):
                for z, k in C[j]:
                    if all(abs(z - q) > 1.3 for q, _ in c):
                        w = 1 + 0.2 * abs(P[j][0] - p[0]) + k; z = round(z * 2) / 2; L[z] = min(L.get(z, 99), w); side[step].append(z)
                j += step
        if bare and bare[n]: L = {z: w for z, w in L.items() if all(any(abs(z - q) < 5 for q in side[s]) for s in side)}
        o.append(list(c) + list(L.items()))
    return o


def even(z):
    """車の高さを、前後1点ずつでならす。坂の端で遅れないように、端は傾きのまま延ばす"""
    import numpy as np
    z = np.asarray(z, float); return np.convolve(np.pad(z, 1, "reflect", reflect_type="odd"), (0.25, 0.5, 0.25), "valid") if len(z) > 2 else z
