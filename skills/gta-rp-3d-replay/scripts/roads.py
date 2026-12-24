"""車が測れなかった間を、道路に沿ってつなぐ共通部品（solve_tracks.py と、場面ごとの build.py から使う）"""
import base64, math, re, zlib
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

COST = np.array([60, 6, 5, 6, 1, 25], float)  # 海・砂浜・地面・緑地・道路・建物


class Roads:
    def __init__(self, mapmask, dx=0, dy=0):
        """mapmask: maps/<街>/mapmask.js。dx, dy は、場面の map.js で地図をずらしているときの同じずれ"""
        s = open(mapmask).read(); W, H, C, X, Y = (float(re.search(rf"\b{k}: (-?[\d.]+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1")); self.W, self.H, self.C, self.X, self.Y = int(W), int(H), C, X + dx, Y + dy
        self.M = np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64: "([^"]+)"', s)[1]), -15), np.uint8).reshape(self.H, self.W)

    def near(self, x, y, r=2):
        """r マス（1マス6m）以内に道路があるか"""
        i, j = int((x - self.X) / self.C), int((self.Y - y) / self.C)
        return bool((self.M[max(0, j - r):j + r + 1, max(0, i - r):i + r + 1] == 4).any())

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


def steady(P, C, sec=8, hold=None):
    """車の高さの候補に、前後 sec 秒の床の高さを足す。P = [(t, x, y, …)]、C = [[(高さ, 重み), …], …]

    測定が数mずれたり、測れない間を直線でつないだりすると、車の真下に「建物の屋根」や「川底」しか無い瞬間がある。
    そのままだと、道から屋根へ跳び乗り、橋から水の中へ沈む。前後の道の高さも選べるようにして、続いているほうを採らせる
    hold: 点ごとに True なら、候補を足さず、よその候補にも使わない（地下にいる間や、高さを指定した所）
    """
    o = []
    for n, (p, c) in enumerate(zip(P, C)):
        L = {}
        if hold and hold[n]:
            o.append(list(c)); continue
        for step in (-1, 1):
            j = n + step
            while 0 <= j < len(P) and abs(P[j][0] - p[0]) <= sec and not (hold and hold[j]):
                for z, k in C[j]:
                    if all(abs(z - q) > 1.3 for q, _ in c):
                        w = 1 + 0.2 * abs(P[j][0] - p[0]) + k; z = round(z * 2) / 2; L[z] = min(L.get(z, 99), w)
                j += step
        o.append(list(c) + list(L.items()))
    return o


def even(z):
    """車の高さを、前後1点ずつでならす。坂の端で遅れないように、端は傾きのまま延ばす"""
    import numpy as np
    z = np.asarray(z, float); return np.convolve(np.pad(z, 1, "reflect", reflect_type="odd"), (0.25, 0.5, 0.25), "valid") if len(z) > 2 else z
