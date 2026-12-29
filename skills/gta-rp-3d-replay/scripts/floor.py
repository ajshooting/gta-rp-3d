# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11", "msgpack>=1.0", "lz4>=4.3"]
# ///
"""歩ける床（NavMesh）から地下の形を作り、動きを通路に沿わせ、壁抜けを数える。

  7zz x -so navigationmeshes.7z navigationMeshes.msgpack | uv run floor.py extract --box -450 450 -1200 -150 --out polys.json.gz
  uv run floor.py build polys.json.gz --box -190 300 -870 -440 --top 29.3 --also -73 -33 -582 -533 15 32.6 --zones zones.json --npz floor.npz --js viewer/undermesh.js
  uv run floor.py levels floor.npz -60 -525                     その地点にある床の高さを全部出す
  uv run floor.py check floor.npz tmp/bake.bin tmp/bake.json    3Dに出る動きが床から外れる時間（先に bake.mjs）

動きを沿わせるのは build_tracks.py から使う（tracks.json の "floor" と、区間の "under": true）。
考え方：測った点はたいてい通路の中にある。外れるのは、点と点の間をなめらかにつないだ線。
だから外れた区間だけ、測った点を残して、その間を「床の上の道のり」で結び直す。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, bisect, collections, gzip, heapq, io, json, math, sys, zlib

import numpy as np

SPEED = {"foot": 8.5, "lying": 8.5, "car": 45, "bike": 45}  # これより速い道のりは、階の取り違えを疑う m/s


# ---------------------------------------------------------------- 床の網
class Floor:
    def __init__(self, path):
        z = np.load(path)
        self.P = z["P"].astype(float)
        self.n0 = int(z["n0"])  # 先頭の n0 個が地下の床。残りはまわりの地表
        self.below = float(z["below"])  # これより低い所は、床がなくても地下とみなす
        self.box = [float(v) for c in (0, 1) for v in (self.P[:, c].min() + 12, self.P[:, c].max() - 12)]  # 端は床が欠けているので使わない
        self.top = float(self.P[: self.n0, 2].max()) + 1  # これより高ければ地下ではない
        self.L = self.P.tolist()
        self.cell = collections.defaultdict(list)
        for i, (x, y, _) in enumerate(self.L):
            self.cell[round(x), round(y)].append(i)
        self.near_under = {(round(x) // 4, round(y) // 4, int(h) // 4) for x, y, h in self.L[: self.n0]}
        from scipy.spatial import cKDTree

        N, adj = len(self.L), [[] for _ in self.L]
        for a, b in cKDTree(self.P * [1, 1, 0.5]).query_pairs(1.75, output_type="ndarray").tolist():
            p, q = self.L[a], self.L[b]
            if abs(p[0] - q[0]) < 1.5 and abs(p[1] - q[1]) < 1.5 and abs(p[2] - q[2]) < (1.3 if a < self.n0 and b < self.n0 else 1.7):
                w = math.dist(p, q)
                adj[a].append((b, w))
                adj[b].append((a, w))
        self.adj = adj
        self.join(4.2)
        # 壁までの距離。道を選ぶとき、壁ぎわを少し避ける
        clear = [0.0 if len({(round(self.L[n][0]), round(self.L[n][1])) for n, _ in a}) < 8 else 9.0 for a in adj]
        q = [(0.0, i) for i, c in enumerate(clear) if c == 0]
        while q:
            d, u = heapq.heappop(q)
            if d > clear[u] or d > 4:
                continue
            for v, w in adj[u]:
                if d + w < clear[v]:
                    clear[v] = d + w
                    heapq.heappush(q, (d + w, v))
        self.clear = clear
        from scipy.sparse import csr_matrix

        ptr, idx = np.r_[0, np.cumsum([len(a) for a in adj])], [v for a in adj for v, _ in a]
        self.G = csr_matrix(([w for a in adj for _, w in a], idx, ptr), shape=(N, N))
        self.GW = csr_matrix(([w * (1 + 1.1 * max(0, 1.8 - min(clear[u], clear[v]))) for u, a in enumerate(adj) for v, w in a], idx, ptr), shape=(N, N))

    def join(self, r):
        """段差や、場面の中で壊された壁で切れている所をつなぐ（地下の大きな島どうしだけ）"""
        c, n = np.full(len(self.L), -1), 0
        for s in range(len(self.L)):
            if c[s] < 0:
                st = [s]
                c[s] = n
                while st:
                    for v, _ in self.adj[st.pop()]:
                        if c[v] < 0:
                            c[v] = n
                            st.append(v)
                n += 1
        size = np.bincount(c[: self.n0])
        big = [k for k in size.argsort()[::-1] if size[k] >= 60]
        for b in big[1:]:
            B = np.nonzero(c[: self.n0] == b)[0]
            A = np.nonzero(c[: self.n0] != b)[0]
            for a in B:
                d = np.hypot(self.P[A, 0] - self.P[a, 0], self.P[A, 1] - self.P[a, 1]) + abs(self.P[A, 2] - self.P[a, 2])
                for m in A[d < r]:
                    w = math.dist(self.L[a], self.L[m])
                    self.adj[a].append((int(m), w))
                    self.adj[m].append((int(a), w))

    def node(self, x, y, z, dz=2.6):
        b, bd = None, dz
        for n in self.cell.get((round(x), round(y)), ()):
            d = abs(self.L[n][2] - z)
            if d < bd:
                bd, b = d, n
        return b

    def near(self, x, y, z, R, same=9, other=4):
        """近くの床の候補。同じ階から same 個、ほかの階から other 個まで（真上の街だけで候補が埋まらないように）"""
        P = self.P
        h = np.hypot(P[:, 0] - x, P[:, 1] - y)
        dz = abs(P[:, 2] - z)
        level = dz <= 5
        m = (h < R) & (dz < 16)
        if not (m & level).any() and ((h < 2.5 * R) & level).any():
            m = (h < 2.5 * R) & level  # 岩の奥まで外れた点は、同じ階だけを広めに探す（真上の街へ飛ばさない）
        m = np.nonzero(m)[0]
        if not len(m):
            return []
        cl = np.minimum(np.array([self.clear[i] for i in m]), 1.5)
        m = m[np.argsort(h[m] + 0.15 * abs(P[m, 2] - z) - 0.25 * cl)]
        o, seen, c = [], set(), [0, 0]
        for n in m:
            v, q = (int(P[n, 0] // 2.5), int(P[n, 1] // 2.5), int(P[n, 2] // 3)), int(abs(P[n, 2] - z) > 5)
            if v in seen or c[q] >= (same, other)[q]:
                continue
            seen.add(v)
            c[q] += 1
            o.append(int(n))
        return o

    def walk(self, src, dst, limit):
        from scipy.sparse.csgraph import dijkstra

        return dijkstra(self.G, indices=src, limit=limit)[:, dst]

    def dist(self, a, b):
        """2点の道のり（400mまで。つながっていなければ inf）。近くから順に探す"""
        for limit in (1.6 * math.dist(self.L[a], self.L[b]) + 30, 400):
            d = float(self.walk([a], [b], limit)[0][0])
            if math.isfinite(d):
                break
        return d

    def path(self, a, b):
        from scipy.sparse.csgraph import dijkstra

        d = self.dist(a, b)
        if not math.isfinite(d):
            return None
        _, R = dijkstra(self.GW, indices=a, limit=3 * d + 1, return_predecessors=True)
        o = [b]
        while o[-1] != a:
            o.append(int(R[o[-1]]))
        return o[::-1]

    def levels(self, x, y, under=False):
        """その地点にある床の高さ [(高さ, 横の離れ)]。低い順"""
        P = self.P[: self.n0] if under else self.P
        d = np.hypot(P[:, 0] - x, P[:, 1] - y)
        m = d < max(3.5, float(d.min()) + 2.5)
        o = []
        for z, q in sorted(zip(P[m, 2].tolist(), d[m].tolist())):
            if o and z - o[-1][-1][0] < 1.3:
                o[-1].append((z, q))
            else:
                o.append([(z, q)])
        return [min(c, key=lambda q: q[1]) for c in o]

    def heights(self, pts, under=False, hint=None):
        """[(t, x, y)] → 高さ。床の候補から、前後のつながりで選ぶ。hint は画面の景色で分かっている高さ"""
        C = [[(z, 0.12 * min(w, 30) + (2 * abs(z - hint) if hint is not None else 0)) for z, w in self.levels(x, y, under)] for _, x, y in pts]
        cost, back = [np.array([k for _, k in C[0]])], []
        for i in range(1, len(pts)):
            d = math.dist(pts[i][1:3], pts[i - 1][1:3])
            a, b = np.array([z for z, _ in C[i - 1]]), np.array([z for z, _ in C[i]])
            w = np.maximum(0, abs(b[:, None] - a[None]) - 0.22 * d - 0.6) * 1.5 + cost[-1][None]
            back.append(w.argmin(1))
            cost.append(w.min(1) + np.array([k for _, k in C[i]]))
        k = int(cost[-1].argmin())
        o = [k]
        for b in back[::-1]:
            k = int(b[k])
            o.append(k)
        return [C[i][q][0] for i, q in enumerate(o[::-1])]

    # ------------------------------------------------------------ 動きを通路に沿わせる
    def inside(self, q):
        """床データの範囲の中で、地面の上を動いているか"""
        return q["mode"] in SPEED and q.get("z") is not None and self.box[0] < q["x"] < self.box[1] and self.box[2] < q["y"] < self.box[3]

    def is_under(self, q):
        if not self.inside(q) or q["z"] > self.top:
            return False
        if q["z"] < self.below:
            return True
        a, b, c = round(q["x"]) // 4, round(q["y"]) // 4, int(q["z"]) // 4
        return any((a + i, b + j, c + k) in self.near_under for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1))

    def seen(self, a, b):
        """2点の間がずっと床の上か"""
        n = max(1, int(math.dist((a["x"], a["y"]), (b["x"], b["y"])) / 0.5))
        return all(self.node(*(a[c] + (b[c] - a[c]) * i / n for c in "xyz"), 2.4) is not None for i in range(1, n))

    def cont(self, a, b):
        return self.inside(a) and self.inside(b) and not b.get("jump")

    def link(self, a, b):
        return self.cont(a, b) and (self.is_under(a) or self.is_under(b))

    def on(self, q):
        return self.node(q["x"], q["y"], q["z"])

    def zones(self, L):
        """直す必要のある区間 [i, j]。両端は床の上の点にする"""
        n, bad = len(L), set()
        for i, q in enumerate(L):
            if self.is_under(q) and self.on(q) is None:
                bad.add(i)
        for i in range(n - 1):
            if self.link(L[i], L[i + 1]) and (i in bad or i + 1 in bad or not self.seen(L[i], L[i + 1])):
                bad |= {i, i + 1}
        Z, o = [], []
        for i in sorted(bad):
            if Z and i - Z[-1][1] <= 4 and all(self.link(L[k], L[k + 1]) for k in range(Z[-1][1], i)):
                Z[-1][1] = i
            else:
                Z.append([i, i])
        for a, b in Z:
            for _ in range(2):
                if a > 0 and self.link(L[a - 1], L[a]):
                    a -= 1
                if b < n - 1 and self.link(L[b], L[b + 1]):
                    b += 1
            if o and a <= o[-1][1]:
                o[-1][1] = max(b, o[-1][1])
            else:
                o.append([a, b])
        return o

    def solve(self, L, a, b, obs, log):
        Q, car = L[a : b + 1], ("car", "bike")
        ts = [q["t"] for q in Q]
        if len(Q) > 2 and obs:  # 間の補間点は捨て、測った点だけを残す
            # 動きや説明の変わり目は、時刻を残すために消さない（位置はゆるく扱う）
            what = lambda q: (q["mode"], q.get("note"))
            I = [{**q, "free": True} for p, q in zip(Q, Q[1:-1]) if what(p) != what(q) or q.get("hard")]
            keep = [q["t"] for q in I]
            for t, x, y in obs:
                if not ts[0] + 0.3 < t < ts[-1] - 0.3 or any(abs(t - k) < 0.3 for k in keep):
                    continue
                i = min(max(bisect.bisect(ts, t) - 1, 0), len(Q) - 2)
                p, q = Q[i], Q[i + 1]
                u = min(max((t - p["t"]) / max(q["t"] - p["t"], 0.01), 0), 1)
                X, Y, Z = (p[c] + (q[c] - p[c]) * u for c in "xyz")
                off, c = math.hypot(x - X, y - Y), p["mode"] in car
                if off < (10 if c else 6) and self.node(X, Y, Z) is not None:
                    x, y = X, Y  # ならした位置が床の上なら、そちらを使う（立ち止まり中に揺れない）
                if off < (18 if c else 12):
                    I.append({**p, "t": t, "x": x, "y": y, "z": Z, "jump": False})
            Q = [Q[0]] + sorted(I, key=lambda q: q["t"]) + [Q[-1]]
        R = lambda q: 22 if q["mode"] in car else 16
        Q = [q for i, q in enumerate(Q) if i in (0, len(Q) - 1) or self.on(q) is not None or self.near(q["x"], q["y"], q["z"], R(q))]
        C = []
        for i, q in enumerate(Q):
            n0 = self.on(q)
            c = [] if n0 is None else [(n0, 0.0)]
            if n0 is None or not ((i == 0 and a > 0 and self.cont(L[a - 1], L[a])) or (i == len(Q) - 1 and b < len(L) - 1 and self.cont(L[b], L[b + 1]))):
                for n in self.near(q["x"], q["y"], q["z"], R(q)):
                    if n != n0:
                        d = math.hypot(self.L[n][0] - q["x"], self.L[n][1] - q["y"])
                        c.append((n, (d / (9 if q.get("free") else 4)) ** 2 + 0.3 + 0.06 * max(0, abs(self.L[n][2] - q["z"]) - 1.5)))
            if not c:
                log.append((q["t"], "近くに床がない", q["x"], q["y"], q["z"]))
                return None
            C.append(c)
        top = lambda p, q: max(SPEED[p["mode"]], SPEED[q["mode"]])
        cost, back = [[k for _, k in C[0]]], []
        for i in range(1, len(Q)):  # 床の候補を、道のりがいちばん自然になるように選ぶ
            p, q = Q[i - 1], Q[i]
            ds, dt = math.dist((p["x"], p["y"]), (q["x"], q["y"])), max(q["t"] - p["t"], 0.1)
            D = self.walk([m for m, _ in C[i - 1]], [n for n, _ in C[i]], max(ds * 1.6 + 45, 30))
            w = np.where(np.isfinite(D), np.maximum(0, D - ds - 1) * 0.35 + np.maximum(0, D / dt - top(p, q)) * 3, 2000 + ds) + np.array(cost[-1])[:, None]
            back.append(w.argmin(0))
            cost.append((w.min(0) + np.array([k for _, k in C[i]])).tolist())
        k = int(np.argmin(cost[-1]))
        o = [k]
        for bk in back[::-1]:
            k = int(bk[k])
            o.append(k)
        o = o[::-1]
        N = [C[i][j][0] for i, j in enumerate(o)]
        # 徒歩で速すぎる所は、近くの点を1つ捨てて時間に余裕を持たせる
        dd = lambda u, v: self.dist(N[u], N[v])
        E = [dd(i, i + 1) for i in range(len(Q) - 1)]
        sp = lambda i: E[i] / max(Q[i + 1]["t"] - Q[i]["t"], 0.1)
        for _ in range(12):
            w = [i for i in range(len(E)) if Q[i]["mode"] == "foot" and sp(i) > 7.5]
            if not w:
                break
            i = max(w, key=sp)
            c = [(e / max(Q[r + 1]["t"] - Q[r - 1]["t"], 0.1), r, e) for r in (i, i + 1) if 0 < r < len(Q) - 1 and not Q[r].get("free") for e in [dd(r - 1, r + 1)]]
            if not c or min(c)[0] >= sp(i):
                break
            _, r, e = min(c)
            for z in (Q, C, o, N):
                z.pop(r)
            E[r - 1 : r + 1] = [e]
        out = []
        for i, (q, n) in enumerate(zip(Q, N)):
            q = {k: v for k, v in q.items() if k != "free"}
            if o[i] or self.on(Q[i]) is None:
                q["x"], q["y"] = self.L[n][:2]
            q["z"] = self.L[n][2]
            if i and self.link(Q[i - 1], Q[i]) and o[i] == 0 and o[i - 1] == 0 and self.seen(out[-1], q):
                z0, m = out[-1], int(math.dist((out[-1]["x"], out[-1]["y"]), (q["x"], q["y"])) / 12)
                for j in range(1, m):  # 見通せる直線にも間の点を置く（離れた2点だけだと、なめらかな補間が角の外へふくらむ）
                    u = j / m
                    x, y, z, t = (z0[c] + (q[c] - z0[c]) * u for c in ("x", "y", "z", "t"))
                    k = self.node(x, y, z, 2.4)
                    if k is not None and t - out[-1]["t"] >= 0.1 and q["t"] - t >= 0.1:
                        out.append({**z0, "t": t, "x": x, "y": y, "z": self.L[k][2], "jump": False, "hard": False})
            elif i and self.link(Q[i - 1], Q[i]):
                pp = self.path(N[i - 1], n)
                if pp is None:
                    log.append((q["t"], "床がつながっていない", q["x"], q["y"], q["z"]))
                else:
                    z0 = out[-1]
                    pts = self.relax([(z0["x"], z0["y"], z0["z"])] + [tuple(self.L[k]) for k in pp[1:-1]] + [(q["x"], q["y"], q["z"])])
                    s = np.r_[0, np.cumsum([math.dist(u, v) for u, v in zip(pts, pts[1:])])]
                    dt = q["t"] - z0["t"]
                    if s[-1] / max(dt, 0.1) > top(z0, q) * 1.25:
                        log.append((q["t"], f"道のり {s[-1]:.0f}m を {dt:.0f}秒（階か測定の間違い）", q["x"], q["y"], q["z"]))
                        if z0["mode"] in car and math.dist((z0["x"], z0["y"]), (q["x"], q["y"])) / max(dt, 0.1) <= top(z0, q):  # 地上を走り抜けた車を、通路へ遠回りさせない
                            out.append(q)
                            continue
                    g = 0.4 if z0["mode"] == "foot" else 0.1
                    for u in self.pull(pts):
                        t = z0["t"] + dt * s[u] / max(s[-1], 0.01)
                        if t - out[-1]["t"] >= g and q["t"] - t >= g:
                            out.append({**z0, "t": t, "x": pts[u][0], "y": pts[u][1], "z": pts[u][2], "jump": False, "hard": False})
            out.append(q)
        return out

    def relax(self, p, n=12):
        """角を丸める（床の外へ出ない範囲で）"""
        p = [list(q) for q in p]
        for _ in range(n):
            for i in range(1, len(p) - 1):
                x, y, z = ((p[i - 1][c] + p[i + 1][c]) / 2 for c in range(3))
                m = self.node(x, y, z, 2)
                if m is not None and (self.clear[m] >= 0.9 or self.clear[m] >= self.clear[self.node(*p[i], 3) or m]):
                    p[i] = [x, y, self.L[m][2]]
        return [tuple(q) for q in p]

    @staticmethod
    def pull(p, longest=6):
        """まっすぐな所は間引き、曲がり角には点を残す"""
        o, i = [], 0
        while i < len(p) - 1:
            j = i + 1
            while j + 1 < len(p) and math.dist(p[i][:2], p[j + 1][:2]) < longest and all(
                math.dist(p[k][:2], [p[i][c] + (p[j + 1][c] - p[i][c]) * (k - i) / (j + 1 - i) for c in (0, 1)]) < 0.35 for k in range(i + 1, j + 1)
            ):
                j += 1
            if j < len(p) - 1:
                o.append(j)
            i = j
        return o

    def reroute(self, L, obs=()):
        """L = [{t,x,y,z,mode,…}] を通路に沿わせる。戻り値は (新しい L, 人が見るべき所の一覧)。
        床の外を通る区間だけを直す。直した所と地下の点には tight を付ける（ビューアが角を丸めすぎないように）"""
        L, log, end = [dict(q) for q in L], [], len(L) - 1
        for a, b in reversed(self.zones(L)):
            b = min(b, end)  # 直し終えた区間より先は触らない
            if b - a < 1:
                continue
            last, g = None, []
            for w in (0, 5, 14, 40):  # おかしいときは、前後の階の取り違えを疑って広げて解き直す
                c, d = a, b
                for _ in range(w):
                    if c > 0 and self.link(L[c - 1], L[c]):
                        c -= 1
                    if d < end and self.link(L[d], L[d + 1]):
                        d += 1
                if (c, d) == last:
                    break
                g = []
                r, last = self.solve(L, c, d, obs, g), (c, d)
                if r is not None and not g:
                    break
            log += g
            if r:
                L[c : d + 1] = r
                end = c
        o = []
        for q in L:
            if self.is_under(q):
                q["tight"] = True
            if o and round(q["t"], 1) <= round(o[-1]["t"], 1):  # 0.1秒に丸めると重なる点は、1つにする
                if (q["mode"], q.get("note")) == (o[-1]["mode"], o[-1].get("note")) or q is not L[-1] and not q.get("jump"):
                    continue
                o.pop()
            o.append(q)
        return o, log


# ---------------------------------------------------------------- 取り出し
def extract(a):
    """msgpack(LZ4ブロック配列) を流し読みして、範囲の中の床だけを保存する。全体は展開すると約1GBあるのでメモリに載せない"""
    import lz4.block, msgpack

    X0, X1, Y0, Y1 = a.box
    o = msgpack.Unpacker(sys.stdin.buffer, read_size=1 << 22, max_buffer_size=0, raw=False, strict_map_key=False)
    o.read_array_header()
    u = msgpack.Unpacker(max_buffer_size=0)
    u.feed(o.unpack().data)
    sizes = list(u)

    class Blocks(io.RawIOBase):
        i, buf = 0, b""

        def read(s, k=-1):
            if not s.buf:
                if s.i >= len(sizes):
                    return b""
                s.buf = lz4.block.decompress(o.unpack(), uncompressed_size=sizes[s.i])
                s.i += 1
            d, s.buf = s.buf[:k], s.buf[k:]
            return d

    r, keep, box = msgpack.Unpacker(Blocks(), read_size=1 << 16, max_buffer_size=0), [], [1e9, -1e9, 1e9, -1e9]
    for _ in range(r.read_array_header()):
        r.read_array_header()
        for _ in range(3):
            r.unpack()
        k = r.read_array_header()
        if not k:
            continue
        f = r.unpack()
        p = f[26]
        box = [min(box[0], p[0]), max(box[1], p[0]), min(box[2], p[1]), max(box[3], p[1])]
        if not (X0 - 150 < p[0] < X1 + 150 and Y0 - 150 < p[1] < Y1 + 150):
            for _ in range(k - 1):
                r.skip()
            continue
        for i in range(k):
            f = f if i == 0 else r.unpack()
            if X0 <= f[26][0] <= X1 and Y0 <= f[26][1] <= Y1:
                keep.append([bool(f[7]), bool(f[5]), f[26], f[27]])  # 地下の印, 除く印, 中心, 頂点
    print("データ全体の範囲", [round(b) for b in box], "（GTA V なら x −4000〜4500, y −4000〜8000 くらい）", "取り出した床", len(keep))
    with gzip.open(a.out, "wt", compresslevel=3) as g:
        json.dump(keep, g)


# ---------------------------------------------------------------- 形づくり
def raster(polys):
    """多角形 → 1m間隔の点。近い高さはまとめる"""
    N = collections.defaultdict(list)
    for v in polys:
        i0, i1 = math.ceil(v[:, 0].min() - 0.35), math.floor(v[:, 0].max() + 0.35)
        j0, j1 = math.ceil(v[:, 1].min() - 0.35), math.floor(v[:, 1].max() + 0.35)
        if i1 < i0 or j1 < j0:
            continue
        c = v.mean(0)
        ab = np.linalg.lstsq(v[:, :2] - c[:2], v[:, 2] - c[2], rcond=None)[0]
        if np.abs(ab).max() > 3:
            ab = np.zeros(2)
        w = np.roll(v, -1, 0)
        s = np.sign((v[:, 0] * w[:, 1] - w[:, 0] * v[:, 1]).sum()) or 1
        ln = np.hypot(*(w - v)[:, :2].T)
        I, J = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
        ok = np.ones(I.shape, bool)
        for p, q, l in zip(v, w, ln):
            if l > 1e-6:
                ok &= s * ((q[0] - p[0]) * (J - p[1]) - (q[1] - p[1]) * (I - p[0])) / l >= -0.35
        for i, j in zip(I[ok].tolist(), J[ok].tolist()):
            N[i, j].append(float(c[2] + ab @ (np.array([i, j]) - c[:2])))
    out = []
    for (i, j), zs in N.items():
        zs.sort()
        g = [[zs[0]]]
        for z in zs[1:]:
            if z - g[-1][-1] < 1.4:
                g[-1].append(z)
            else:
                g.append([z])
        out += [[i, j, sum(q) / len(q)] for q in g]
    return out


def mesh(nodes):
    """地下の点 → 穴埋め・ならし → 三角形と壁の線"""
    at = collections.defaultdict(list)
    for n, (i, j, _) in enumerate(nodes):
        at[i, j].append(n)
    nb = lambda i, j, z, t=1.5: min((n for n in at.get((i, j), ()) if abs(nodes[n][2] - z) < t), key=lambda n: abs(nodes[n][2] - z), default=None)
    for _ in range(2):  # 置いてある物でできた小さな穴をうめる
        cand = collections.defaultdict(list)
        for i, j, z in nodes:
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    if (di or dj) and nb(i + di, j + dj, z) is None:
                        cand[i + di, j + dj].append(z)
        for (i, j), zs in cand.items():
            m = sorted(zs)[len(zs) // 2]
            q = [z for z in zs if abs(z - m) < 1.5]
            if len(q) >= 5:
                at[i, j].append(len(nodes))
                nodes.append([i, j, sum(q) / len(q)])
    for _ in range(2):
        z2 = []
        for i, j, z in nodes:
            q = [z] + [nodes[n][2] for n in (nb(i + a, j + b, z, 1.0) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))) if n is not None]
            z2.append(sum(q) / len(q))
        for n, z in zip(nodes, z2):
            n[2] = z
    tri = []
    for n, (i, j, z) in enumerate(nodes):
        a, b, c = nb(i + 1, j, z), nb(i + 1, j + 1, z), nb(i, j + 1, z)
        if None not in (a, b, c):
            tri += [(n, a, b), (n, b, c)]
        elif [a, b, c].count(None) == 1:
            tri.append((n, *[q for q in (a, b, c) if q is not None]))
        if nb(i - 1, j - 1, z) is None:
            a, b = nb(i - 1, j, z), nb(i, j - 1, z)
            if a is not None and b is not None:
                tri.append((n, a, b))
    par = list(range(len(nodes)))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    for a, b, c in tri:
        par[find(a)] = find(b)
        par[find(b)] = find(c)
    size = collections.Counter(find(t[0]) for t in tri)
    tri = [t for t in tri if size[find(t[0])] >= 60]  # 小さい島は捨てる
    use = sorted({q for t in tri for q in t})
    m = {o: k for k, o in enumerate(use)}
    nodes, tri = [nodes[o] for o in use], [tuple(m[q] for q in t) for t in tri]
    print("地下の点", len(nodes), "面", len(tri), "島", [c for _, c in size.most_common(8)])
    ec = collections.Counter((min(p, q), max(p, q)) for a, b, c in tri for p, q in ((a, b), (b, c), (c, a)))
    nx = collections.defaultdict(list)
    for (p, q), c in ec.items():
        if c == 1:
            nx[p].append(q)
            nx[q].append(p)
    used, walls = set(), []
    for s in sorted(nx, key=lambda k: len(nx[k]) != 1):
        for q in list(nx[s]):
            if (min(s, q), max(s, q)) in used:
                continue
            L = [s, q]
            used.add((min(s, q), max(s, q)))
            while L[-1] != L[0]:
                r = [w for w in nx[L[-1]] if (min(L[-1], w), max(L[-1], w)) not in used]
                if not r:
                    break
                used.add((min(L[-1], r[0]), max(L[-1], r[0])))
                L.append(r[0])
            if len(L) < 9:
                continue
            p, closed = np.array([nodes[k] for k in L], float), L[0] == L[-1]
            for _ in range(3):
                if closed:
                    r = p[:-1]
                    r = (np.roll(r, 1, 0) + 2 * r + np.roll(r, -1, 0)) / 4
                    p = np.vstack([r, r[:1]])
                else:
                    r = p.copy()
                    r[1:-1] = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
                    p = r
            h = len(p) // 2
            walls.append(np.array(thin(p[: h + 1])[:-1] + thin(p[h:]) if closed else thin(p)))
    return np.array(nodes, float), np.array(tri), walls


def thin(p, e=0.28):
    if len(p) < 3:
        return list(p)
    a, b = p[0], p[-1]
    ab = b - a
    l = np.linalg.norm(ab[:2]) or 1e-9
    d = [abs(ab[0] * (q[1] - a[1]) - ab[1] * (q[0] - a[0])) / l + 0.5 * abs(q[2] - (a[2] + (b[2] - a[2]) * min(1, np.linalg.norm(q[:2] - a[:2]) / l))) for q in p[1:-1]]
    k = int(np.argmax(d))
    return [a, b] if d[k] < e else thin(p[: k + 2], e)[:-1] + thin(p[k + 1 :], e)


def write_js(path, P, T, W, zone, zones):
    Y = round(float(P[:, 1].mean()))
    pack = lambda a: base64.b64encode((lambda c: c.compress(a.tobytes()) + c.flush())(zlib.compressobj(9, zlib.DEFLATED, -15))).decode()
    q = lambda a: np.round((a - [0, Y, 0]) * 64).astype("<i2")
    delta = lambda a: np.diff(a, axis=0, prepend=np.zeros((1, 3), a.dtype)).astype("<i2").T.copy()
    td = np.diff(T.reshape(-1), prepend=0)
    if np.abs(P[:, 0]).max() > 510 or np.abs(P[:, 1] - Y).max() > 510 or abs(td).max() > 32767:
        raise SystemExit("範囲が広すぎます。地下の範囲を、x −510〜510・南北1km以内に絞ってください")
    w = np.concatenate(W)
    with open(path, "w") as f:
        f.write(
            "// 自動生成（floor.py）。GTA V の床の高さの数値を参考に、1m間隔で作り直した地下の形\n"
            f"export const UNDER = {{\n  y0: {Y}, n: {len(P)}, t: {len(T)}, wn: {len(w)}, wl: {json.dumps([len(q) for q in W])},\n"
            f"  zones: {json.dumps(zones, ensure_ascii=False)},\n  nodes: \"{pack(delta(q(P)))}\",\n  zone: \"{pack(zone.astype(np.uint8))}\",\n"
            f"  tri: \"{pack(td.astype('<i2'))}\",\n  walls: \"{pack(delta(q(w)))}\",\n}};\n"
        )


def build(a):
    X0, X1, Y0, Y1 = a.box
    A, B = [], []
    for flag, skip, (x, y, z), v in json.load(gzip.open(a.polys)):
        if not (X0 < x < X1 and Y0 < y < Y1):
            continue
        u = not skip and ((flag and a.bottom < z < a.top) or any(p < x < q and r < y < s and lo < z < hi for p, q, r, s, lo, hi in a.also))
        (A if u else B).append(np.array(v, float)) if u or a.bottom < z < a.top + 12 else None
    P, T, W = mesh(raster(A))
    have = collections.defaultdict(list)
    for x, y, z in P.tolist():
        have[round(x), round(y)].append(z)
    S = [q for q in raster(B) if not any(abs(z - q[2]) < 2.2 for z in have.get((q[0], q[1]), ()))]
    below = a.below if a.below is not None else float(np.percentile([q[2] for q in S], 1)) - 0.5 if S else a.top
    zones = json.load(open(a.zones)) if a.zones else [{"name": "地下", "color": "#8c8a6a", "wall": 6, "boxes": []}]
    zone = np.zeros(len(P), int)
    for k, z in enumerate(zones):  # 後に書いた区画が優先
        for b in z.get("boxes", []):
            lo, hi = (b[4], b[5]) if len(b) > 4 else (-1e9, 1e9)
            zone[(P[:, 0] > b[0]) & (P[:, 0] < b[1]) & (P[:, 1] > b[2]) & (P[:, 1] < b[3]) & (P[:, 2] >= lo) & (P[:, 2] <= hi)] = k
    np.savez_compressed(a.npz, P=np.vstack([P, np.array(S).reshape(-1, 3)]).astype(np.float32).round(2), n0=len(P), below=below)
    print("まわりの地表", len(S), "これより低ければ地下", round(below, 1), "区画", {z["name"]: int((zone == k).sum()) for k, z in enumerate(zones)})
    if a.js:
        write_js(a.js, P, T, W, zone, [{k: z[k] for k in ("name", "color", "wall") if k in z} for z in zones])


# ---------------------------------------------------------------- 点検
def check(a):
    F, M = Floor(a.floor), json.load(open(a.json))
    A = np.fromfile(a.bin, np.float32).reshape(len(M["ids"]), M["n"], 3)
    hms = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
    U = B = E = 0
    look = []
    for n, k in enumerate(M["ids"]):
        ev, u = [], 0
        for i in range(M["n"]):
            mode = M["modes"][M["mode"][n][i]]
            x, y, z = map(float, A[n, i])
            if not F.is_under({"x": x, "y": y, "z": z, "mode": mode}):
                continue
            u += 1
            if any(F.node(x + p, y + q, z) is not None for p, q in ((0, 0), (0.6, 0), (-0.6, 0), (0, 0.6), (0, -0.6))):
                continue
            t, m = M["t0"] + i * M["dt"], abs(F.P[:, 2] - z) < 4
            far = float(np.hypot(F.P[m, 0] - x, F.P[m, 1] - y).min()) if m.any() else 99
            if ev and t - ev[-1][1] < 1:
                ev[-1][1:3] = [t, ev[-1][2] + 1]
                ev[-1][7] = max(ev[-1][7], far)
            else:
                ev.append([t, t, 1, mode, round(x), round(y), round(z), far])
        U, B, E = U + u, B + sum(e[2] for e in ev), E + len(ev)
        look += [(k, e) for e in ev if e[7] >= 3 and e[2] * M["dt"] >= 0.6]
        if ev:
            print(f"{k}: 地下 {u * M['dt']:.0f}秒 のうち床の外 {sum(e[2] for e in ev) * M['dt']:.1f}秒 {len(ev)}回  " + " / ".join(f"{hms(e[0])} {e[3]} ({e[4]},{e[5]},{e[6]}) {e[2] * M['dt']:.1f}秒 {e[7]:.0f}m" for e in sorted(ev, key=lambda e: -e[2])[:3]))
    r = B / max(U, 1)
    print(f"合計: 地下 {U * M['dt']:.0f}秒 のうち床の外 {B * M['dt']:.1f}秒 {E}回（{r:.2%}）")
    # 床の範囲の端では、続きの床が無いので合わなくて当然。3Dで見せる範囲（HOLE）が端から40m以上内側にあればよい
    edge = lambda e: min(e[4] - F.box[0], F.box[1] - e[4], e[5] - F.box[2], F.box[3] - e[5]) < 40
    for k, e in sorted(look, key=lambda q: -q[1][7]):
        print(f"  {'データの端' if edge(e) else '見直す'}: {k} {hms(e[0])} {e[3]} ({e[4]}, {e[5]}, {e[6]}) 床から {e[7]:.0f}m・{e[2] * M['dt']:.1f}秒")
    ok = r < 0.005 and all(edge(e) for _, e in look)
    print("問題なし（残りは床のふちの小さなはみ出し）" if ok else "要修正：測定の外れ・階の取り違え・入口を通った時刻を、画面の景色で確かめる")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("extract")
    p.add_argument("--box", type=float, nargs=4, required=True, metavar=("x0", "x1", "y0", "y1"))
    p.add_argument("--out", required=True)
    p = s.add_parser("build")
    p.add_argument("polys")
    p.add_argument("--box", type=float, nargs=4, required=True, metavar=("x0", "x1", "y0", "y1"))
    p.add_argument("--top", type=float, required=True, help="地下とみなす高さの上限")
    p.add_argument("--bottom", type=float, default=-60)
    p.add_argument("--also", type=float, nargs=6, action="append", default=[], metavar=("x0", "x1", "y0", "y1", "z0", "z1"), help="地下の印が無くても足す箱（地上へ出るスロープなど）")
    p.add_argument("--below", type=float, help="床がなくても地下とみなす高さ。省くと、まわりの地表の低い所から決める")
    p.add_argument("--zones", help='色分け [{"name","color","wall":壁の高さm,"boxes":[[x0,x1,y0,y1(,z0,z1)]]}]')
    p.add_argument("--npz", required=True)
    p.add_argument("--js")
    p = s.add_parser("levels")
    p.add_argument("floor")
    p.add_argument("x", type=float)
    p.add_argument("y", type=float)
    p = s.add_parser("check")
    p.add_argument("floor")
    p.add_argument("bin")
    p.add_argument("json")
    a = ap.parse_args()
    if a.cmd == "levels":
        print([(round(z, 1), round(w, 1)) for z, w in Floor(a.floor).levels(a.x, a.y)])
    else:
        {"extract": extract, "build": build, "check": check}[a.cmd](a)


if __name__ == "__main__":
    main()
