# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy"]
# ///
"""測定した点（<場面>/build/measured/*.json）と人ごとの指定（<場面>/build/spec.py）から、なめらかな経路 <場面>/tracks.js を作る（地上の街・屋上・店内用）

  uv run solve_tracks.py <場面フォルダ> [人のid …]      人を指定すると、その人だけ作り直す
  uv run solve_tracks.py <場面フォルダ> --compare       同乗（ride）と書いた2人を、それぞれ別に測った位置どうしで比べる（作り直さない）
  uv run solve_tracks.py <場面フォルダ> --z="x,y x,y"  その地点の 地面・屋根・歩ける床の段・建物の上面 の高さを出すだけ（屋上・船・タンクの上にいる人の z を決めるとき）

spec.py に書く物:
  START, END   場面の開始と終了（基準日の0時からの秒）
  TIME(id, n)  id さんの n コマ目の、本当の時刻（時計のずれを引いた秒）
  ROOM         店内がある場面だけ: room.js のパス（場面フォルダから）
  MAP_SHIFT    画面の小さい地図と本当の座標のずれ (a, b, c, d)。東へ a + b・x/1000 m、北へ c + d・y/1000 m。書かなければ VCR STORY 2026 の値。MAP_KEEP = [(x, y, 半径)] の中と店のまわりは動かさない
  DECK         橋や高架がある場面だけ: [{"pts": [[x, y, 路面の高さ], …], "w": 幅}, …]。海や道路の上に重なる床は、指定しないと車が下を走る
  S = { id: { … } }
    seg    [(開始, 終了, 動き, {…})]  動き = foot / car / bike / heli / lying / ride / gap / boat（海の上） / diver（泳ぐ・潜る。z = 海面からの深さ、マイナス）
           {fix: [(時刻, x, y[, z])], fixonly, note, z, alt, with（同乗の相手）, at（倒れた場所）, conf, c, jump, hard, offroad（車を道に寄せない。川岸・線路・空き地など、道でない所を走ったとき）, seen（look.py holes の食い違いを画面で確かめた、その理由）}
    drop   [(開始, 終了)]             使わない時間（ダウン後の観戦画面など）
    room   [(開始, 終了[, 階])]       店内にいる時間。その階の床に乗せ、壁と家具を通り抜けない。階は room.js の floors の id（1階だけの店なら省く）。階が変わる所は stairs を通る
    z      [(開始, 終了, 高さ)]       画面の景色で分かっている高さ（屋上など）
    deck   [(開始, 終了)]             橋・高架の上を走る（歩く）時間。高さを DECK の路面にする
    alt    [(時刻, 高さ)]             ヘリの高度
    min    一致度がこれより低い点は使わない（ふつうは 0.5）
    ground True なら、車の高さをいつも地面にする（粗い記録しか無く、位置が建物に重なる人）
    add    [(ほかの人のid, 開始, 終了, {shift, as, min})]  その人の測定点を借りる（同じ車に乗っている・同じ道を少し後から走っているとき）
           shift=ずらす秒  as='C' などで表示の種類を読みかえる  min=一致度の下限（0.5）
measured/<id>.rough.json = [[秒, x, y], …] があれば、測れなかった車やヘリの移動を埋めるのに使う（別の粗い記録など。確かさは「低」）
時刻は秒か 'h:mm:ss'。時刻の h を省くと BASE_H 時（'25:05' = 20:25:05）
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, base64, importlib.util, json, math, re, sys, zlib
from collections import Counter
from pathlib import Path
import numpy as np
from scipy.sparse.csgraph import dijkstra

from roads import Roads, even, steady

K = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("scene"); ap.add_argument("ids", nargs="*"); ap.add_argument("--map", help="地図のフォルダ。無ければ、場面の map.js が使っている TERRAIN と同じ所"); ap.add_argument("--compare", action="store_true"); ap.add_argument("--z", metavar="\"x,y x,y\""); a = ap.parse_args()
SC = Path(a.scene).resolve(); B = SC / "build"; CITY = K / "assets/maps/los-santos"; used = re.search(r"TERRAIN.*?maps/([\w-]+)/terrain\.js", (SC / "map.js").read_text()) if (SC / "map.js").exists() else None
MAP = lambda f: next((q for q in (Path(a.map) if a.map else CITY.parent / (used[1] if used else CITY.name), CITY) if (q / f).exists()), CITY) / f  # その地図に無い物は、街の物を使う
sp = importlib.util.spec_from_file_location("spec", B / "spec.py"); spec = importlib.util.module_from_spec(sp); sys.path.insert(0, str(B)); sp.loader.exec_module(spec)
START, END, S = spec.START, spec.END, spec.S
FIX = getattr(spec, "FIX", {"F": -2.1, "C": 4.5, "H": 0})  # 表示ごとの、カメラ前後方向の癖（references/measure.md）
SHIFT = getattr(spec, "MAP_SHIFT", (3.0, 2.2, -5.7, 0.8))  # 画面の小さい地図と、本当の座標のずれ。東へ a + b・x/1000、北へ c + d・y/1000。測った点と手で書いた位置に足す（references/measure.md「地図そのもののずれ」）
KD = {"F": "foot", "C": "car", "H": "heli"}


def T(s):
    if isinstance(s, (int, float)):
        return float(s)
    p = [float(v) for v in s.split(":")]
    return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else getattr(spec, "BASE_H", 0) * 3600 + p[0] * 60 + p[1]


def hms(t):
    return f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"


# ---- 地面・屋根・歩ける床
def grid(name):
    s = open(MAP(f"{name}.js")).read(); w, h, c, x0, y1 = (float(re.search(rf"\b{k}: (-?[\d.]+)", s)[1]) for k in ("W", "H", "C", "X0", "Y1"))
    v = np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64: "([^"]+)"', s)[1]), -15), "<i2").reshape(int(h), int(w)).astype(int)
    return np.cumsum(v, 1) / 2 - 20, c, x0, y1  # 行ごとに、左どなりとの差で入っている


TE, TC, TX, TY = grid("terrain"); RF, RC, RX, RY = grid("roofs")
g = np.load(MAP("navgrid.npz")); NX0, _, NY0, _, NC, NW = g["meta"]; NW = int(NW); NK, NF = g["k"], g["f"]


def ground(x, y):
    fi = min(max((x - TX) / TC, 0), TE.shape[1] - 1.001); fj = min(max((TY - y) / TC, 0), TE.shape[0] - 1.001); i, j = int(fi), int(fj); u, v = fi - i, fj - j
    q = TE[j : j + 2, i : i + 2]
    return float((q[0, 0] * (1 - u) + q[0, 1] * u) * (1 - v) + (q[1, 0] * (1 - u) + q[1, 1] * u) * v)


def roof(x, y):
    i, j = int((x - RX) / RC), int((RY - y) / RC); v = float(RF[j, i]) if 0 <= i < RF.shape[1] and 0 <= j < RF.shape[0] else -20
    return v if v > -19.4 else None  # -20=建物なし -19.5=高さ不明


def floors(x, y, r=1):
    """その地点の近くで歩ける床 [(高さ, 横の離れ)]"""
    o = {}
    if not (0 <= (x - NX0) / NC < NW and y >= NY0): return []  # 床のデータの外（北の山など）。地面の高さを使う
    for dj in range(-r, r + 1):
        for di in range(-r, r + 1):
            b = (int((y - NY0) / NC + dj) * NW + int((x - NX0) / NC + di)) * 1024; p, q = np.searchsorted(NK, (b, b + 1024))
            for k in NK[p:q]:
                z = float(k - b - 100) / 2 + 0.25; o[z] = min(o.get(z, 99), abs(di) + abs(dj))
    out = []
    for z in sorted(o):
        out[-1].append((o[z], z)) if out and z - out[-1][-1][1] < 1.3 else out.append([(o[z], z)])
    return [(min(c)[1], min(c)[0]) for c in out]


def load_blocks():
    """blocks.js（建物の形）→ [(上の面を出す関数, 輪郭)]。無い地図では空"""
    f = MAP("blocks.js"); out = []
    if not f.exists(): return out
    s = open(f).read(); X, Y = (int(re.search(rf"\b{k}: (-?\d+)", s)[1]) for k in ("X0", "Y1")); d = np.frombuffer(zlib.decompress(base64.b64decode(re.search(r'b64: "([^"]+)"', s)[1]), -15), "<i2").astype(int); p = 0
    while p < len(d):
        z, gx, gy, n = d[p + 1] / 10, d[p + 2] / 1000, d[p + 3] / 1000, d[p + 5]; p += 6
        for r in range(n):
            q = np.cumsum(d[p + 1 : p + 1 + 2 * d[p]].reshape(-1, 2), 0) / 10 + (X, Y); p += 1 + 2 * d[p]
            if not r: c = q.mean(0); out.append((q.min(0), q.max(0), (z, gx, gy, *c), q))
    return out


BLK = load_blocks()


def onto(x, y, z, far=6):
    """屋上にいると分かっている人が、測定の誤差で縁からはみ出したら、同じ高さの屋根の、いちばん近い所へ戻す（縁から0.6m内側）。屋根の下の階に床がある所なら動かさない"""
    best, inner = None, any(abs(f - z) < 1.6 for f, _ in floors(x, y, 0))
    for lo, hi, (h, gx, gy, cx, cy), q in BLK:
        if x < lo[0] - far or x > hi[0] + far or y < lo[1] - far or y > hi[1] + far or (top := h + gx * (x - cx) + gy * (y - cy)) < z - 1.6 or (top > z + 1.6 and not inner): continue
        n = np.roll(q, -1, 0); d = n - q; up = (q[:, 1] > y) != (n[:, 1] > y); e = np.where(up, d[:, 1], 1)
        if (up & (x < q[:, 0] + (y - q[:, 1]) * d[:, 0] / e)).sum() % 2: return x, y
        if top > z + 1.6: continue
        u = np.clip((((x, y) - q) * d).sum(1) / np.maximum((d**2).sum(1), 1e-9), 0, 1); p = q + d * u[:, None]; w = np.hypot(*(p - (x, y)).T); k = int(w.argmin())
        if w[k] < far and (best is None or w[k] < best[0]): best = (w[k], *(p[k] + (p[k] - (x, y)) / max(w[k], 1e-6) * 0.6))
    return (float(best[1]), float(best[2])) if best else (x, y)


DECK = [np.array(d["pts"], float) for d in getattr(spec, "DECK", ())]
TUNNEL = json.loads(f.read_text()) if (f := SC.parent / "tunnels.json").exists() else []  # サーバーが足した、地図に無いトンネル。同じサーバーの全部の場面で使う


def bore(L):
    """車の動き [(t, x, y, …)] のうち、トンネルを通っている間の [(t, t, 路面の高さ)]。上を横切るだけの道と間違えないよう、中心線に沿って300m以上進んだ所だけ"""
    out = []
    for d in TUNNEL:
        d = np.array(d["pts"], float); a, v = d[:-1], np.diff(d, axis=0); n = np.hypot(*v[:, :2].T); s = np.r_[0, np.cumsum(n)]; run = []
        for r in [*L, None]:
            if r is not None:
                u = np.clip((((r[1], r[2]) - a[:, :2]) * v[:, :2]).sum(1) / n**2, 0, 1); q = a + v * u[:, None]; w = np.hypot(q[:, 0] - r[1], q[:, 1] - r[2]); k = int(w.argmin())
                if w[k] < 25: run.append((r[0], s[k] + n[k] * u[k], float(q[k, 2]))); continue
            if run and np.ptp([z[1] for z in run]) > 300: out += [(t, t, z) for t, _, z in run]
            run = []
    return out


def deck(x, y, far=30):
    """いちばん近い橋の路面の高さ（中心線から far m 以内だけ）"""
    best = (far, None)
    for d in DECK:
        a, v = d[:-1], np.diff(d, axis=0); u = np.clip((((x, y) - a[:, :2]) * v[:, :2]).sum(1) / (v[:, :2] ** 2).sum(1), 0, 1); q = a + v * u[:, None]; w = np.hypot(q[:, 0] - x, q[:, 1] - y); k = int(w.argmin())
        if w[k] < best[0]: best = (w[k], float(q[k, 2]))
    return best[1]


def heights(P, hint, vehicle, flat=False):
    """[(t, x, y)] → 高さ。床の候補から、前後のつながりで選ぶ。flat なら建物の屋根を候補から外す（粗い記録しかない車が、屋根に乗らないように。橋の路面は残す）"""
    C, bare = [], []
    for t, x, y in P:
        G = ground(x, y); r = roof(x, y); f = [q for q in floors(x, y) if q[0] < (max(G + 3, r - 12) if flat and r is not None else 200)]; want = [z for s, e, z in hint if s <= t <= e]
        c = [(z, 0.5 * w + (0 if abs(z - G) < 3 else 0.6)) for z, w in f] or [(G, 3)]; bare.append(not f and not want)
        if flat and all(abs(z - G) > 1.3 for z, _ in c):
            c.append((G, 0.8))  # 段差のある所は、なめらかな地面も選べるようにする
        if want:
            if min(abs(z - want[0]) for z, _ in c) > 2.5:
                c.append((want[0], 1.0))  # 床のデータが無い屋上は、指定の高さをそのまま使う
            c = [(z, k + 2 * abs(z - want[0])) for z, k in c]
        elif vehicle:
            c = [(z, k + (6 if r is not None and z > G + 3 and z > r - 12 else 0)) for z, k in c]  # 建物の屋根には乗らない（橋の路面は残す）
        C.append(c)
    if vehicle and not flat:
        C = steady(P, C, bare=bare)
    cost, back = [np.array([k for _, k in C[0]])], []
    for n in range(1, len(P)):
        d = math.dist(P[n][1:3], P[n - 1][1:3]); u = np.array([z for z, _ in C[n - 1]]); v = np.array([z for z, _ in C[n]])
        w = np.maximum(0, abs(v[:, None] - u[None]) - (0.15 if vehicle else 0.22) * d - 0.6) * 1.5 + cost[-1][None]; back.append(w.argmin(1)); cost.append(w.min(1) + np.array([k for _, k in C[n]]))
    k = int(cost[-1].argmin()); o = [k]
    for b in back[::-1]:
        k = int(b[k]); o.append(k)
    return [C[n][q][0] for n, q in enumerate(o[::-1])]


if a.z:  # 高さを引くだけ
    for q in a.z.split():
        x, y = map(float, q.split(",")); top = []
        for lo, hi, (h, gx, gy, cx, cy), p in BLK:
            if lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1]:
                n = np.roll(p, -1, 0); d = n - p; up = (p[:, 1] > y) != (n[:, 1] > y)
                if (up & (x < p[:, 0] + (y - p[:, 1]) * d[:, 0] / np.where(up, d[:, 1], 1))).sum() % 2: top.append(round(float(h + gx * (x - cx) + gy * (y - cy)), 1))
        print(q, "地面", round(float(ground(x, y)), 1), "屋根", roof(x, y), "床", [float(z) for z, _ in floors(x, y)], "建物", top)
    raise SystemExit


# ---- 店内：壁と家具を避けて歩く
class Floor:
    """店内の1階ぶん"""
    N = 0.25

    def __init__(self, R):
        R = {**R, "areas": [q for q in R["areas"] if q.get("up", 0) < 0.5]}  # 床より高い所（階段の踊り場など）は見た目だけ
        self.R, self.z = R, R["z"]; t = math.radians(R["rot"]); self.c, self.s = math.cos(t), math.sin(t)
        P = np.array([p for q in R["areas"] for p in q["pts"]]); self.x0, self.y0 = P.min(0) - 0.5; w, h = ((P.max(0) + 0.5 - [self.x0, self.y0]) / self.N).astype(int) + 1
        X = self.x0 + np.arange(w) * self.N; Y = self.y0 + np.arange(h) * self.N; X, Y = np.meshgrid(X, Y); ok = np.zeros(X.shape, bool)
        for q in R["areas"]:
            p = q["pts"]; m = np.zeros(X.shape, bool)
            for (ax, ay), (bx, by) in zip(p, p[1:] + p[:1]):
                if ay != by:
                    m ^= ((ay > Y) != (by > Y)) & (X < (bx - ax) * (Y - ay) / (by - ay) + ax)
            ok |= m
        self.full = np.pad(ok, 12)  # 店の床ぜんぶ（外の人を押し出すのに使う）
        for ax, ay, bx, by, *_ in R["walls"]:
            L = math.hypot(bx - ax, by - ay); u = np.clip(((X - ax) * (bx - ax) + (Y - ay) * (by - ay)) / L**2, 0, 1); ok &= np.hypot(X - ax - u * (bx - ax), Y - ay - u * (by - ay)) > 0.3
        for x, y, iw, d, *_ in R["items"]:
            ok &= ~((abs(X - x) < iw / 2 + 0.2) & (abs(Y - y) < d / 2 + 0.2))
        self.ok, self.X, self.Y = ok, X, Y; self.free = np.argwhere(ok)
        from scipy.sparse import coo_matrix
        idx = -np.ones(ok.shape, int); idx[ok] = range(ok.sum()); I, J, W = [], [], []
        for dj, di in ((0, 1), (1, 0), (1, 1), (1, -1)):
            A = idx[: h - dj, max(0, -di) : w - max(0, di)]; Q = idx[dj:, max(0, di) : w - max(0, -di)]; m = (A >= 0) & (Q >= 0); I.append(A[m]); J.append(Q[m]); W.append(np.full(m.sum(), math.hypot(di, dj) * self.N))
        I, J, W = map(np.concatenate, (I, J, W)); n = int(ok.sum()); self.G = coo_matrix((np.r_[W, W], (np.r_[I, J], np.r_[J, I])), (n, n)).tocsr(); self.idx = idx
        from scipy.sparse.csgraph import connected_components
        lab = connected_components(self.G)[1]; big = np.bincount(lab).argmax(); self.main = self.free[lab == big]  # 囲まれた隙間には入れない

    def local(self, x, y):
        dx, dy = x - self.R["x"], y - self.R["y"]; return self.c * dx + self.s * dy, -self.s * dx + self.c * dy

    def world(self, x, y):
        return self.R["x"] + self.c * x - self.s * y, self.R["y"] + self.s * x + self.c * y

    def out(self, x, y, gap=0.8):
        """店の外にいる人が、測定のずれで床の上に入っていたら、いちばん近い外へ出す"""
        from scipy.ndimage import distance_transform_edt
        if not hasattr(self, "push"):
            near = distance_transform_edt(~self.full) * self.N < gap; self.push = near, distance_transform_edt(near, return_distances=False, return_indices=True)
        lx, ly = self.local(x, y); i, j = round((lx - self.x0) / self.N) + 12, round((ly - self.y0) / self.N) + 12; near, idx = self.push
        if not (0 <= j < near.shape[0] and 0 <= i < near.shape[1]) or not near[j, i]:
            return x, y
        return self.world(self.x0 + (int(idx[1][j, i]) - 12) * self.N, self.y0 + (int(idx[0][j, i]) - 12) * self.N)

    def cell(self, lx, ly):
        d = np.hypot(self.main[:, 1] * self.N + self.x0 - lx, self.main[:, 0] * self.N + self.y0 - ly); return tuple(self.main[int(d.argmin())])

    def clear(self, p, q):
        n = max(2, int(math.dist(p, q) / 0.12)); r = [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) for k in range(n + 1)]
        return all(self.ok[min(max(round((y - self.y0) / self.N), 0), self.ok.shape[0] - 1), min(max(round((x - self.x0) / self.N), 0), self.ok.shape[1] - 1)] for x, y in r)

    def path(self, p, q):
        i, j = int(self.idx[self.cell(*p)]), int(self.idx[self.cell(*q)]); D, P = dijkstra(self.G, indices=i, return_predecessors=True); o = [j]
        while o[-1] != i and P[o[-1]] >= 0:
            o.append(int(P[o[-1]]))
        L = [(self.free[k][1] * self.N + self.x0, self.free[k][0] * self.N + self.y0) for k in o[::-1]]; out, k = [L[0]], 0  # 曲がり角だけ残す
        while k < len(L) - 1:
            m = next(m for m in range(len(L) - 1, k, -1) if m == k + 1 or self.clear(L[k], L[m])); out.append(L[m]); k = m
        return out

    def walk(self, R):
        """[(t, x, y, c)] → 壁と家具を通らない [(t, 店の座標 x, y, z, c)]"""
        o = []
        for t, x, y, c in R:
            j, i = self.cell(*self.local(x, y)); lx, ly = self.local(x, y)
            p = (lx, ly) if self.ok[min(max(round((ly - self.y0) / self.N), 0), self.ok.shape[0] - 1), min(max(round((lx - self.x0) / self.N), 0), self.ok.shape[1] - 1)] else (i * self.N + self.x0, j * self.N + self.y0)
            if o and not self.clear(o[-1][1], p):
                r = self.path(o[-1][1], p); d = np.r_[0, np.cumsum([math.dist(u, v) for u, v in zip(r, r[1:])])]; t0 = o[-1][0]
                o += [(t0 + (t - t0) * float(d[k] / max(d[-1], 0.01)), r[k], c) for k in range(1, len(r) - 1)]
            o.append((t, p, c))
        return [(t, *p, self.z, c) for t, p, c in o]

    def far(self, p, q):
        r = self.path(p, q); return sum(math.dist(u, v) for u, v in zip(r, r[1:]))


class Room:
    """店内。階が1つなら room.js の areas などをそのまま、いくつもあれば floors（階ごとの id・z・areas・walls・items）と stairs（階どうしをつなぐ道）を使う"""

    def __init__(self, path):
        import subprocess
        R = json.loads(subprocess.check_output(["node", "--input-type=module", "-e", f"import({json.dumps(Path(path).as_uri())}).then(m=>console.log(JSON.stringify(m.ROOM)))"]))
        L = R.get("floors") or [R]; self.F = {f.get("id", ""): Floor({**{k: R[k] for k in ("x", "y", "rot")}, "walls": [], "items": [], **f, "z": R["z"] + (f["z"] if f is not R else 0)}) for f in L}; self.first = next(iter(self.F)); self.stairs = R.get("stairs", [])
        self.stairs = [dict(q, pts=[[x, y, R["z"] + z] for x, y, z in q["pts"]]) for q in self.stairs]; self.stairs += [dict(q, **{"from": q["to"], "to": q["from"], "pts": q["pts"][::-1]}) for q in self.stairs]; self.any = self.F[self.first]

    def out(self, x, y, z):
        """店の外にいる人が、測定のずれで床の上に入っていたら、いちばん近い外へ出す（同じ高さの階だけ）"""
        for f in self.F.values():
            if abs(z - f.z) < 3 and f.R.get("out", True): x, y = f.out(x, y)
        return x, y

    def clear(self, p, q):
        """2点の間に壁や家具が無いか。階段の途中は、そのまま通す"""
        f = [k for k, v in self.F.items() if abs(p[2] - v.z) < 0.05 and abs(q[2] - v.z) < 0.05]
        return self.F[f[0]].clear(self.any.local(*p[:2]), self.any.local(*q[:2])) if f else True

    def route(self, a, b, p, q):
        """階 a の p から階 b の q まで → [使う階段]（いちばん近い道。階段は乗りつぐこともある）"""
        best = (1e9, []); st_ = [(0, a, p, [])]
        while st_:
            d, f, u, L = st_.pop()
            if f == b: best = min(best, (d + self.F[f].far(u, q), L), key=lambda v: v[0]); continue
            for k in self.stairs:
                if k["from"] == f and k["to"] not in [a] + [w["to"] for w in L]: st_.append((d + self.F[f].far(u, k["pts"][0][:2]) + sum(math.dist(v, w) for v, w in zip(k["pts"], k["pts"][1:])), k["to"], k["pts"][-1][:2], L + [k]))
        if best[0] == 1e9: raise SystemExit(f"room.js の stairs に、{a} から {b} への道が無い")
        return best[1]

    def walk(self, R):
        """[(t, x, y, c, 階)] → 壁と家具を通らず、階が変わる所は階段を通る [(t, x, y, z, c)]"""
        G, o = [], []
        for t, x, y, c, f in R:
            if not G or G[-1][0] != f: G.append((f, []))
            G[-1][1].append((t, x, y, c))
        for n, (f, g) in enumerate(G):
            if n:  # 前の階の最後の点 → 階段 → この階の最初の点。時間は道のりで分ける
                a, (t0, x0, y0, c0), (t1, x1, y1, c1) = G[n - 1][0], G[n - 1][1][-1], g[0]; p, q = self.any.local(x0, y0), self.any.local(x1, y1); W = []; cur = a
                for k in self.route(a, f, p, q):
                    r = self.F[cur].path(p, k["pts"][0][:2]); W += [(*v, self.F[cur].z) for v in r[1:-1]] + [tuple(v) for v in k["pts"]]; p = k["pts"][-1][:2]; cur = k["to"]
                W += [(*v, self.F[f].z) for v in self.F[f].path(p, q)[1:-1]]; A = o[-1][1:4]; d = np.cumsum([math.dist(u, v) for u, v in zip([A] + W, W + [(*q, self.F[f].z)])])
                o += [(t0 + (t1 - t0) * float(d[k] / max(d[-1], 0.01)), *W[k], max(c0, c1)) for k in range(len(W))]
            o += self.F[f].walk(g)
        # 回り道で速くなりすぎた所は、前後の時間へならして、人の歩ける速さにおさめる
        ts = np.array([q[0] for q in o]); X = np.array([q[1:4] for q in o]); d = np.r_[0, np.cumsum(np.sqrt((np.diff(X, axis=0) ** 2).sum(1)))] if len(o) > 1 else np.zeros(1); f, b = d.copy(), d.copy()
        for i in range(1, len(d)):
            f[i] = min(d[i], f[i - 1] + 4.8 * (ts[i] - ts[i - 1]))
        for i in range(len(d) - 2, -1, -1):
            b[i] = max(d[i], b[i + 1] - 4.8 * (ts[i + 1] - ts[i]))
        m = (f + b) / 2; X = np.stack([np.interp(m, d, X[:, k]) for k in range(3)], 1)
        return [(q[0], *self.any.world(p[0], p[1]), p[2], q[4]) for q, p in zip(o, X.tolist())]


ROOM = Room(SC / spec.ROOM) if getattr(spec, "ROOM", None) else None
VEH = ("car", "bike", "heli", "boat")
AS = {"bike": "car", "lying": "foot", "boat": "car", "diver": "foot"}  # 画面の地図では、水上バイクは車、泳ぎは徒歩と同じ見え方
SG = {"foot": (3, 1.2), "car": (5, 4.5), "bike": (5, 5), "heli": (12, 7), "lying": (2, 0.05), "boat": (6, 4), "diver": (4, 0.8)}  # 動きごとの、点のばらつき(m)と加速の大きさ


def smooth(ob, t0, t1, acc, dt=1.0, still=0, only=False):
    """[(t, x, y, ばらつき)] → 行き過ぎない、なめらかな経路（外れた点は捨てる）。still = 点の間が空いたとき、平均がこの速さ（m/秒）より遅ければ直線でつなぐ。only = 外れた点を捨てた残りだけを返す"""
    ts = sorted({o[0] for o in ob} | set(np.round(np.arange(t0, t1 + 0.01, dt), 1).tolist())); O = {}
    for o in ob:
        O.setdefault(o[0], []).append(o)

    def run():
        n = len(ts); X = np.zeros((n, 4)); P = np.zeros((n, 4, 4)); Xp, Pp = X.copy(), P.copy(); f = next(O[t][0] for t in ts if O.get(t)); x = np.array([f[1], f[2], 0, 0.0]); C = np.diag([1e4, 1e4, 400, 400.0])
        for i, t in enumerate(ts):
            if i:
                h = t - ts[i - 1]; q = acc * acc; A = np.eye(4); A[0, 2] = A[1, 3] = h; Q = np.zeros((4, 4))
                for k in (0, 1):
                    Q[k, k], Q[k, k + 2], Q[k + 2, k], Q[k + 2, k + 2] = q * h**3 / 3, q * h * h / 2, q * h * h / 2, q * h
                x = A @ x; C = A @ C @ A.T + Q
            Xp[i], Pp[i] = x, C
            for o in O.get(t, []):
                V = C[:2, :2] + np.eye(2) * o[3] ** 2; G = C[:, :2] @ np.linalg.inv(V); x = x + G @ (np.array(o[1:3]) - x[:2]); C = C - G @ C[:2]
            X[i], P[i] = x, C
        for i in range(n - 2, -1, -1):
            A = np.eye(4); A[0, 2] = A[1, 3] = ts[i + 1] - ts[i]; G = P[i] @ A.T @ np.linalg.inv(Pp[i + 1]); X[i] = X[i] + G @ (X[i + 1] - Xp[i + 1]); P[i] = P[i] + G @ (P[i + 1] - Pp[i + 1]) @ G.T
        return X, P

    for _ in range(4):
        X, _P = run(); bad = [(t, o) for i, t in enumerate(ts) for o in O.get(t, []) if o[3] > 1 and math.hypot(o[1] - X[i, 0], o[2] - X[i, 1]) > 3 * o[3] + (4 if acc < 2 else 12)]
        if not bad or len(bad) > 0.4 * sum(map(len, O.values())):
            break
        for t, o in bad:
            O[t].remove(o)
    if only: return sorted(o for L in O.values() for o in L)
    used = [t for t in ts if O.get(t)]
    for u, v in zip(used, used[1:]):  # 点の間が長く空くと、直前の速さのまま行き過ぎて大きくふくらむ（止まっている人が、壁の向こうまで流れる）
        p, q = O[u][-1], O[v][0]
        if v - u >= 8 and math.dist(p[1:3], q[1:3]) < still * (v - u):
            for t in ts[ts.index(u) + 2 : ts.index(v) - 1 : 2]:
                f = (t - u) / (v - u); O[t] = [(t, p[1] + (q[1] - p[1]) * f, p[2] + (q[2] - p[2]) * f, min(6, max(p[3], q[3])))]
    X, P = run(); i0, i1 = ts.index(used[0]), ts.index(used[-1]); c = lambda i, t: i0 if t < used[0] else i1 if t > used[-1] else i
    return [(t, float(X[c(i, t), 0]), float(X[c(i, t), 1]), math.sqrt(P[c(i, t), 0, 0]), min(abs(u - t) for u in used)) for i, t in enumerate(ts)]


def simplify(R, e, ok=None):
    if len(R) < 3:
        return R
    keep, st = [0, len(R) - 1], [(0, len(R) - 1)]
    while st:
        i0, i1 = st.pop()
        if i1 - i0 < 2:
            continue
        p, q, best, bi = R[i0], R[i1], 0, None
        for i in range(i0 + 1, i1):
            u = (R[i][0] - p[0]) / max(q[0] - p[0], 1e-6); d = max(math.hypot(R[i][1] - p[1] - (q[1] - p[1]) * u, R[i][2] - p[2] - (q[2] - p[2]) * u), abs(R[i][3] - p[3] - (q[3] - p[3]) * u) * 0.8, 0.8 if R[i][4] != p[4] else 0)
            if d > best:
                best, bi = d, i
        if bi is not None and (best > e or ok and not ok(p, q)):
            keep.append(bi); st += [(i0, bi), (bi, i1)]
    return [R[i] for i in sorted(set(keep))]


WAYS = Path(__file__).resolve().parent.parent / "assets/maps/flat/roads.js"; ROADS = Roads(str(WAYS if WAYS.exists() else MAP("mapmask.js")))  # flat.py --roads で作る、島全体の道
for d in TUNNEL: ROADS.draw(d["pts"], d.get("w", 12))


KEEP = list(getattr(spec, "MAP_KEEP", ()))  # [(x, y, 半径)] この中は動かさない（測った点に合わせて、手で物を置いた所）
if ROOM: q = np.array([ROOM.any.world(*p) for f in ROOM.F.values() for r in f.R["areas"] for p in r["pts"]]); KEEP.append((*q.mean(0), float(np.hypot(*(q - q.mean(0)).T).max())))  # 店の間取りも、測った点に合わせて置いてある


def true_xy(x, y):
    """画面の地図の座標 → 本当の座標"""
    w = min([1.0] + [max(0, (math.dist((x, y), q[:2]) - q[2]) / 60) for q in KEEP]); return x + (SHIFT[0] + SHIFT[1] * x / 1000) * w, y + (SHIFT[2] + SHIFT[3] * y / 1000) * w
def points(k, lo):
    f = B / f"measured/{k}.json"
    return {round(spec.TIME(k, int(n)), 1): v for n, v in json.load(open(f))["P"].items() if v[0] >= lo} if f.exists() else {}


def place(D, k, t):
    """できた経路の、時刻 t の場所（同乗なら、乗せた人の場所）"""
    L = D[k]; n = next((i for i, q in enumerate(L) if q["t"] > t), len(L)); a, b = L[max(0, n - 1)], L[min(n, len(L) - 1)]
    if a["mode"] == "ride": return place(D, a["with"], t)
    if b["mode"] == "ride" or b["t"] <= a["t"]: return a["x"], a["y"]
    f = min(1, max(0, (t - a["t"]) / (b["t"] - a["t"]))); return a["x"] + (b["x"] - a["x"]) * f, a["y"] + (b["y"] - a["y"]) * f


def warp(d, t):
    """止まった所から止まった所まで、t 秒で d m。車の加速（9m/秒²、最高65m/秒）でも届かなければ、サーバーの機能で瞬間移動している"""
    t += 1.5; return d > 15 + (9 * t * t / 4 if t < 130 / 9 else 65 * t - 65 ** 2 / 9)


def person(k):
    s = S.get(k, {}); P = {} if s.get("nofile") else points(s.get("src", k), s.get("min", 0.5))
    drop = [(T(p), T(q)) for p, q in s.get("drop", ())]; P = {t: v for t, v in P.items() if START - 20 <= t <= END + 20 and not any(p <= t <= q for p, q in drop)}
    for w, p, q, *e in s.get("add", ()):
        e = e[0] if e else {}; sh = e.get("shift", 0); P.update({t + sh + 0.01: v[:4] + [e.get("as", v[4])] for t, v in points(w, e.get("min", 0.5)).items() if T(p) <= t + sh <= T(q)})
    P = {t: [v[0], *true_xy(*v[1:3]), *v[3:]] if v[0] else v for t, v in P.items()}  # 一致度 0 は、ほかの記録から写した点（もとから本当の座標）
    rough = B / f"measured/{k}.rough.json"; rough = json.load(open(rough)) if rough.exists() and not s.get("norough") else []; ts = sorted(P)
    for u, v in zip(ts, ts[1:]):  # 20秒より長く測れず、そのあいだに動いている所は、粗い記録で埋める
        if v - u > 20 and math.hypot(P[v][1] - P[u][1], P[v][2] - P[u][2]) > 60 and "F" not in (P[u][4] if P[u][4] == P[v][4] else ""):
            P.update({t: [0, x, y, 0, "H" if "H" in (P[u][4], P[v][4]) else "C"] for t, x, y in rough if u + 4 < t < v - 4 and not any(p <= t <= q for p, q in drop)})
    over = [(T(p), T(q), m, dict(o[0]) if o else {}) for p, q, m, *o in s.get("seg", ())]
    for *_, o in over:
        if "fix" in o: o["fix"] = [(f[0], *true_xy(*f[1:3]), *f[3:]) for f in o["fix"]]
        if "at" in o: o["at"] = (*true_xy(*o["at"][:2]), *o["at"][2:])
    lab = {}; auto = []
    for t in sorted(P):  # 表示の種類から、徒歩・乗り物・ヘリに分ける（前後の多数決）
        c = Counter()
        for q in P:
            if abs(q - t) <= 12:
                c[P[q][4]] += P[q][0] or 0.3
        l = KD[c.most_common(1)[0][0]]
        if auto and auto[-1][2] == l and t - auto[-1][1] <= 75:
            auto[-1][1] = t
        else:
            auto.append([t, t, l])
    w = []; long = lambda r: r[2] == "foot" and r[1] - r[0] >= 8
    for n, (p, q, m) in enumerate(auto):  # 徒歩にはさまれた数秒だけの車は、前後の徒歩にまとめる（徒歩のほうも数秒だけなら、読み違いのことが多いので、まとめない）
        if m == "car" and q - p < 8 and 0 < n < len(auto) - 1 and long(auto[n - 1]) and long(auto[n + 1]): continue
        if n > 1 and m == "foot" == auto[n - 2][2] and w[-1][1] == auto[n - 2][1] and w[-1][2] == "foot": w[-1][1] = q
        else: w.append([p, q, m, {}])
    auto, w = w, []
    for p, q, m, o in auto:  # 歩けない速さで離れた徒歩の点の間は、車にする（短い移動は、前後の多数決で徒歩に混ざってしまう）
        F = [t for t in sorted(P) if p <= t <= q and P[t][4] == "F"] if m == "foot" else []
        for u, v in zip(F, F[1:]):
            if (d := math.dist(P[u][1:3], P[v][1:3])) > 60 and 9 < d / (v - u) < 75 and v - u >= 8 and not any(c < v and e > u for c, e, *_ in over):
                w += [(p, u, m, o), (u, v, "car", dict(fix=[(t, *P[t][1:3]) for t in (u, v)]))]; p = v
        w.append((p, q, m, o))
    auto = w; seg = []
    for p, q, m, o in auto:
        cut = [(p, q)]
        for c, d, *_ in over:
            cut = [r for u, v in cut for r in ((u, min(v, c)), (max(u, d), v)) if r[1] - r[0] >= 0 and not (c <= r[0] and r[1] <= d)]
        seg += [(u, v, m, o) for u, v in cut if v - u >= 8 or m == "heli"]
    seg = sorted(seg + over, key=lambda q: q[0])
    for a, b, c in zip(seg, seg[1:], seg[2:]):  # 徒歩にはさまれた「車」のうち、車では無理な動きは、跳びにする
        f = b[3].get("fix", ())
        if a[2] == c[2] == "foot" and b[2] in ("car", "bike") and len(f) == 2 and b[0] - a[1] < 2 and c[0] - b[1] < 2 and warp(math.dist(f[0][1:3], f[1][1:3]), T(f[1][0]) - T(f[0][0])): b[3]["warp"] = c[3]["jump"] = True
    seg = [q for q in seg if not q[3].get("warp")]; hint = [(T(p), T(q), z) for p, q, z in s.get("z", ())]; inn = sorted((T(p), T(q), *(f or [ROOM.first])) for p, q, *f in s.get("room", ())); inn = [(p, n[0] - 0.01 if n and 0 < n[0] - q <= 1.5 else q, f) for (p, q, f), n in zip(inn, inn[1:] + [None])]; dk = [(T(p), T(q)) for p, q in s.get("deck", ())]; out = []; log = []
    for n, (p, q, m, o) in enumerate(seg):
        nt = seg[n + 1][0] if n + 1 < len(seg) else END; note = o.get("note")
        if m in ("ride", "gap"):
            out.append(dict(t=p, mode=m, note=note, conf=o.get("conf", "中"), **({"with": o["with"]} if m == "ride" else {"x": o["at"][0], "y": o["at"][1], "z": o["at"][2] if len(o["at"]) > 2 else None}))); continue
        ob = []
        if not o.get("fixonly"):
            for t, v in P.items():
                if p <= t <= q and KD[v[4]] == AS.get(m, m):
                    h = math.radians(v[3]); w = FIX[v[4]] * (v[0] > 0); ob.append((t, v[1] + w * math.sin(h), v[2] + w * math.cos(h), SG[m][0] * (1 if v[0] > 0.6 else 1.35 if v[0] > 0.5 else 1.8) if v[0] else 28))
        fz = [(T(r[0]), r[3]) for r in o.get("fix", ()) if len(r) > 3]; ob += [(T(r[0]), r[1], r[2], 0.9) for r in o.get("fix", ())]
        if "at" in o:
            ob = [(p, o["at"][0], o["at"][1], 0.9)]
        if not ob:
            same = m in (out[-1]["mode"] if out else None, seg[n + 1][2] if n + 1 < len(seg) else None); log.append(f"点なし {k} {hms(p)} {m}（前後と同じ動きなので、つながる）" if same else f"!! 区間が消えた {k} {hms(p)} {m}（測れた点が無い。画面から位置を決めて、fix か path で書く）"); continue
        hi = q
        if m != "lying" and n + 1 < len(seg) and seg[n + 1][2] == "lying" and not seg[n + 1][3].get("jump") and 0 <= nt - q < 15:  # 倒れた場所へつなぐ
            w = seg[n + 1][3]; w = w["at"] if "at" in w else w["fix"][0][1:3] if w.get("fix") else None; hi = max(q, nt - 0.4)
            if w:
                ob.append((hi, w[0], w[1], 0.9))
        # 乗り物と徒歩の境目：乗り物は、降りた所まで・乗った所から動かす（歩けない速さの跳びを防ぐ）
        if m in VEH:
            for w, side in ((seg[n - 1] if n else None, 0), (seg[n + 1] if n + 1 < len(seg) else None, 1)):
                if w and w[2] in ("foot", "lying") and (0 <= p - w[1] <= 40 if not side else 0 <= w[0] - q <= 40):
                    e = sorted([(t, *P[t][1:3]) for t in P if w[0] <= t <= w[1] and P[t][4] == "F" and P[t][0] and not w[3].get("fixonly")] + [(T(z[0]), z[1], z[2]) for z in w[3].get("fix", ())]) or ([(w[0], *w[3]["at"][:2])] if "at" in w[3] else [])  # 境目にいちばん近い点
                    if e:
                        e = e[0] if side else e[-1]; t = max(q, w[0] - 0.6) if side else min(p, w[1] + 0.6); ob.append((t, e[1], e[2], 2.5)); p, hi = min(p, t), max(hi, t)
        ob.sort(); known = {o[0] for o in ob}
        if m in ("car", "bike") and not o.get("offroad"):  # 道を通る1本の道すじに当てはめる。手で書いた位置も、動いている間は数mの誤差があるものとして道に寄せる
            hand = {T(r[0]) for r in o.get("fix", ()) if len(r) < 4}; low = [t for t, v in P.items() if not v[0]]  # 粗い記録から写した点は、数十mの誤差があるものとする
            ob = ROADS.match([(*r[:3], 28 if any(abs(t - r[0]) < 1.1 for t in low) else 5) if r[0] in hand and r[3] < 1 else r for r in smooth(ob, p, hi, SG[m][1] * o.get("acc", 1), only=True)], hand)
        R = smooth(ob, p, hi, SG[m][1] * o.get("acc", 1), 2.0 if m == "heli" else 1.0, 0 if m == "heli" else 99 if m == "lying" or m == "foot" and o.get("fixonly") else 3) if len(ob) > 1 or hi > p else [(p, ob[0][1], ob[0][2], 1, 0)]
        L1 = {"heli": 16, "car": 9, "bike": 9}.get(m, 4.5); cf = [max(o.get("c", 0), 0 if o.get("fixonly") or "at" in o or (r[3] < L1 and r[4] <= 6) else 1 if r[4] <= 20 else 2) for r in R]; real = [t for t, v in P.items() if v[0]] + ([] if o.get("c") else [T(z[0]) for z in o.get("fix", ())])
        if real and m in VEH:  # 道に沿って補った点は、読めた点から離れるほど確かさを下げる
            cf = [max(c, 2 if d > 20 else 1 if d > 7 else 0) for c, d in ((c, min(abs(t - r[0]) for t in real)) for c, r in zip(cf, R))]
        if m in ("boat", "diver"):  # 海面は 0。泳ぎの深さは z か fix の4つめで書く
            q2 = [(r[0], r[1], r[2], o.get("z", 0.3 if m == "boat" else -1.5), c) for r, c in zip(R, cf)]
        elif m == "heli":
            al = sorted([(T(t), z) for t, z in s.get("alt", ())] + fz); X, Z = [t for t, _ in al], [z for _, z in al]
            q2 = [(r[0], r[1], r[2], max(float(np.interp(r[0], X, Z)) if al else ground(r[1], r[2]) + 60, ground(r[1], r[2]) + 0.3), c) for r, c in zip(R, cf)]
        else:
            q2 = []; run = []

            def flush():
                if run:
                    z = heights([r[:3] for r in run], hint + ([(p, q, o["z"])] if "z" in o else []) + [(r[0], r[0], w) for r in run if any(u <= r[0] <= v for u, v in dk) and (w := deck(*r[1:3])) is not None] + (bore(run) if m in ("car", "bike") else []), m in ("car", "bike"), flat=s.get("ground") and m in ("car", "bike")); z = np.array(z)
                    if m in ("car", "bike"):
                        z = even(z)
                    elif len(z) > 4:
                        z = np.convolve(np.pad(z, 2, "edge"), np.ones(5) / 5, "valid")
                    def push(r, v):  # 店の外へ出す。出入りの前後3秒は、少しずつ（いきなり出すと、戸口で跳ぶ）
                        if not ROOM or m != "foot": return r[1:3]
                        k = min([1.0] + [max(u - r[0], r[0] - w) / 3 for u, w, _ in inn]); e = ROOM.out(r[1], r[2], v); return (r[1] + k * (e[0] - r[1]), r[2] + k * (e[1] - r[2])) if k > 0 else r[1:3]
                    q2.extend((r[0], *push(r, v), float(v), r[3]) for r, v in zip(run, z)); run.clear()

            if m in ("foot", "lying"):
                D = np.array([np.subtract(onto(r[1], r[2], w[0]), r[1:3]) if (w := [z for u, v, z in hint if u <= r[0] <= v]) else (0.0, 0.0) for r in R])
                if D.any():  # 屋根へ戻す動きが急にならないように、前後2秒でならす
                    D = np.stack([np.convolve(np.pad(D[:, c], 2, "edge"), np.ones(5) / 5, "valid") for c in (0, 1)], 1); R = [(r[0], r[1] + d[0], r[2] + d[1], *r[3:]) for r, d in zip(R, D)]
            rr = []
            for r, c in zip(R, cf):
                if fl := [f for u, v, f in inn if u <= r[0] <= v]:
                    flush(); rr.append((r[0], r[1], r[2], c, fl[0]))
                else:
                    if rr:
                        q2.extend(ROOM.walk(rr)); rr = []
                    run.append((r[0], r[1], r[2], c))
            flush()
            if rr:
                q2.extend(ROOM.walk(rr))
        q2 = [(t, x, y, float(np.interp(t, [u for u, _ in fz], [v for _, v in fz])) if fz and m != "heli" and fz[0][0] <= t <= fz[-1][0] else z, c) for t, x, y, z, c in q2]
        ok = (lambda u, v: not (any(a0 <= u[0] and v[0] <= b0 for a0, b0, _ in inn)) or ROOM.clear(u[1:4], v[1:4])) if ROOM and inn else None
        for r in simplify(q2, 0.35 if ok else {"foot": 0.7, "lying": 0.7, "heli": 2.0}.get(m, 1.4), ok):
            tight = any(u <= r[0] <= v for u, v, _ in inn)
            out.append(dict(t=r[0], x=r[1], y=r[2], z=r[3], mode=m, conf="高中低"[r[4]], note=note, jump=bool(o.get("jump") and r is q2[0]), hard=bool(o.get("hard") and r is q2[0]), tight=bool(tight)))
    for p, q, x in s.get("notes", ()):  # 区間を分けずに、説明だけを付ける
        for r in out:
            if T(p) <= r["t"] <= T(q) and not r.get("note"):
                r["note"] = x
    out.sort(key=lambda q: q["t"]); o = []
    for u, v in zip(out, out[1:] + [None]):  # 区間の切れ目で、車のまま離れた所へ飛んでいたら、間も道に沿わせる
        o.append(u)
        if v and u["mode"] == v["mode"] in ("car", "bike") and "x" in u and "x" in v and not v["jump"] and 4 < v["t"] - u["t"] <= 100 and math.dist((u["x"], u["y"]), (v["x"], v["y"])) > 40:
            w = ROADS.match([(q["t"], q["x"], q["y"], 1) for q in (u, v)])[1:-1]; z = heights([(u["t"], u["x"], u["y"]), *[q[:3] for q in w], (v["t"], v["x"], v["y"])], hint, True)[1:-1] if w else []
            o += [dict(u, t=q[0], x=q[1], y=q[2], z=float(h), conf=max(u["conf"], v["conf"], "中" if v["t"] - u["t"] <= 20 else "低", key="高中低".index), jump=False, hard=False) for q, h in zip(w, z)]
    out = o; o = []; lim = {"heli": 95, "car": 75, "bike": 75, "ride": 75, "boat": 45}
    for e, side in ((START, 0), (END, 1)):  # 場面の外の点は捨て、境目の1点だけを残す
        i = next((i for i in (range(len(out)) if not side else range(len(out) - 1, -1, -1)) if (out[i]["t"] > e if not side else out[i]["t"] < e)), None)
        if i is None:
            continue
        j = i - 1 if not side else i + 1
        if 0 <= j < len(out):
            u, v = out[i], out[j]
            if "x" in u and "x" in v and u["mode"] == v["mode"] != "gap" and abs(u["t"] - v["t"]) < 30:
                f = (e - u["t"]) / (v["t"] - u["t"]); v = dict(v, t=e, **{c: u[c] + (v[c] - u[c]) * f for c in "xyz"})
            else:
                v = dict(u if side and u["mode"] != "gap" else v, t=e, jump=False)
            out = [v] + out[i:] if not side else out[:i + 1] + [v]
    if out and out[0]["t"] > START + 25 and "x" in out[0] and out[0]["mode"] != "gap":  # 最初に測れた時刻より前は出さない
        out[0]["jump"] = True; out.insert(0, dict(out[0], t=START, mode="gap", note="この間は画面から位置を読めていません", conf="低", jump=False))
    for q in out:
        q["t"] = round(q["t"], 1)
        if o and q["t"] < o[-1]["t"] + 0.1:
            if q["mode"] == o[-1]["mode"] and "x" in q and "x" in o[-1]:
                continue
            q["t"] = round(o[-1]["t"] + 0.1, 1)
        if o and "x" in q and "x" in o[-1] and o[-1]["mode"] != "gap" and not q.get("jump"):
            d = math.hypot(q["x"] - o[-1]["x"], q["y"] - o[-1]["y"]); dt = q["t"] - o[-1]["t"]
            if dt > 45 and d > 60 and not s.get("nogap"):  # 測れない間に遠くへ動いていたら、つながず「不明」にする
                o.append(dict(o[-1], t=o[-1]["t"] + 1, mode="gap", note="この間は画面から位置を読めていません", conf="低")); q["jump"] = True; log.append(f"空き {k} {hms(o[-1]['t'])}→{hms(q['t'])} {d:.0f}m")
            elif d / max(dt, 0.1) > lim.get(q["mode"], 13) * (1.4 if q["mode"] == o[-1]["mode"] in ("car", "bike", "heli", "boat") else 1) and d > 4:  # 乗り物の少しの速すぎは、読みの誤差。「跳び」にすると、止まっては跳ぶ動きになる
                q["jump"] = True; log.append(f"跳び {k} {hms(o[-1]['t'])} {o[-1]['mode']}→{q['mode']} {d:.0f}m/{dt:.1f}秒")
        o.append(q)
    return o, log


def compare(old):
    """大きく違えば、時計のずれ・同乗の思い込み・片方の読み違いのどれか。秒をずらして近づくなら時計"""
    al = []; name = lambda k: getattr(spec, "NAME", {}).get(k, k)
    for k, L in old.items():
        i = 0
        while i < len(L):
            w = L[i].get("with"); j = i + 1
            while w and j < len(L) and L[j].get("with") == w:
                j += 1
            if w:
                u, v = L[i]["t"], L[j]["t"] if j < len(L) else END; Q, R = points(k, 0.5), points(w, 0.5); ts = sorted(R)

                def gap(sh):
                    d = []
                    for t in sorted(Q):
                        n = np.searchsorted(ts, t + sh)
                        if u <= t <= v and 0 < n < len(ts) and ts[n] - ts[n - 1] <= 6:
                            f = (t + sh - ts[n - 1]) / (ts[n] - ts[n - 1]); d.append(math.dist(Q[t][1:3], [R[ts[n - 1]][c] * (1 - f) + R[ts[n]][c] * f for c in (1, 2)]))
                    return sorted(d)
                d = gap(0); lent = w in getattr(spec, "BORROW", ()); al += [] if lent else d  # BORROW：乗せた人の点から位置を作った人。検算にならないので、全部の数に入れない
                if d:
                    m, sh = min((float(np.median(g)), abs(x), x) for x in np.arange(-5, 5.1, 0.5) if len(g := gap(x)) >= len(d) * 0.8)[::2]
                    print(f"{name(k)} → {name(w)} {hms(u)}〜{hms(v)}  {'（借りた位置。検算に数えない）' if lent else ''}{len(d)}コマ 中央値 {np.median(d):.0f}m 9割 {d[int(len(d) * 0.9)]:.0f}m" + (f"  ← {sh:+.1f}秒ずらすと {m:.0f}m。時計を疑う" if len(d) >= 5 and np.median(d) > 10 and m < min(20, np.median(d) * 0.6) else ""))
                else:
                    print(f"{name(k)} → {name(w)} {hms(u)}〜{hms(v)}  比べられるコマなし")
            i = j
    al.sort(); print(f"全部 {len(al)}コマ 中央値 {np.median(al):.1f}m 9割 {al[int(len(al) * 0.9)]:.0f}m（中央値 10m 以下なら合格）" if al else "比べられる同乗がない")


if __name__ == "__main__":
    cache = B / "tracks.json"
    if a.compare:
        compare(json.load(open(cache))); sys.exit()
    old = json.load(open(cache)) if a.ids and cache.exists() else {}
    for k in a.ids or list(S):
        old[k], log = person(k)
        for l in log:
            print(" ", l)
    old = {k: old[k] for k in S if k in old}; json.dump(old, open(cache, "w"), ensure_ascii=False)
    M = ["foot", "car", "bike", "heli", "lying", "ride", "gap", "boat", "diver"]; M = M[: 1 + max([6] + [M.index(q["mode"]) for L in old.values() for q in L])]; NT = []; out = []
    for k, L in old.items():
        rows = []
        for q in L:
            n = q.get("note")
            if n and n not in NT:
                NT.append(n)
            r = [round(q["t"], 1), M.index(q["mode"]), "高中低".index(q["conf"]), NT.index(n) if n else -1, bool(q.get("jump")) + 2 * bool(q.get("hard")) + 4 * bool(q.get("tight"))]
            rows.append(r + ([q["with"]] if q["mode"] == "ride" else [round(q["x"], 1), round(q["y"], 1), None if q["z"] is None else round(q["z"], 1)]))
        out.append(f" {k}:" + json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
    (SC / "tracks.js").write_text("// 測定した経路: [秒, 動き, 確かさ, 説明, 印, x, y, z] か [秒, …, 同乗の相手]\nexport const MODES=" + json.dumps(M) + ";\nexport const NOTES=" + json.dumps(NT, ensure_ascii=False) + ";\nexport const TRACKS={\n" + ",\n".join(out) + "\n};\n// 位置を読めたコマの数（[経路と60m以内で合った数, 見たコマの数]）\nexport const MEASURED=" + json.dumps({k: [sum(START <= t <= END and math.dist(v[1:3], place(old, k, t)) < 60 for t, v in points(k, 0.5).items()), int((END - START) // getattr(spec, 'STEP', 5)) + 1] for k in old if (B / f"measured/{k}.json").exists()}) + ";\n")
    print(len(old), "人", sum(map(len, old.values())), "点", (SC / "tracks.js").stat().st_size // 1024, "KB")
