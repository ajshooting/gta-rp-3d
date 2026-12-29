# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11"]
# ///
"""測定した点 → 外れ値を除いてなめらかにした経路 tracks.js（等速モデルの前後平滑化 RTS）。

例: uv run build_tracks.py tracks.json --out ../viewer/tracks.js
    uv run build_tracks.py tracks.json --compare alice bob      同じ乗り物にいた2人の差（精度の目安）

tracks.json:
{ "segments": [
  { "id": "alice", "src": "out/alice.json", "alt": "out/alice.alt.json", "kind": "heli",
    "from": "0:17:14", "to": "0:27:30",
    "shift": 3,                          時計のずれ。測定した時刻に足す秒数
    "qmin": 0.55, "cams": "H",           使う一致度の下限と、表示の種類
    "drop": [["0:22:30", "0:23:54"]],    使わない区間（死亡後の観戦画面など）
    "fix": [["0:27:30", -101, -460]],    確実に分かっている位置（着陸地点など）
    "alt_fix": [["0:27:30", 42]] } ] }   確実に分かっている高さ
"alt" の代わりに "z": 数値 か null（地面）を書ける。1人を複数の区間に分けてよい（着陸・乗り換えごとに切る）。

地下や、道が上下に重なる場所は、floor.py build で作った床を使う:
{ "floor": "floor.npz", "segments": [ { …, "z": "floor", "under": true, "z_hint": [["0:28:15", "0:28:50", 17]] } ] }
"z": "floor"   = 床の高さから選ぶ。"under": true なら地下の床だけから選ぶ
"z_hint"       = 画面の景色で分かった高さ。階が重なる所は、これがないと取り違える
"floor" を書くと、壁を抜ける所を通路に沿ってつなぎ直し、直せなかった所を「要確認」と出す。

出力の1点 = [秒, x, y, 高さ(null=地面), 確からしさ 0=高 1=中 2=低, (地下の通路に沿わせた点なら 1)]
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json, math, os

import numpy as np

ACC = {"heli": 7.0, "boat": 2.5, "car": 3.5, "foot": 1.0, "swim": 0.4}  # 動きの急さの目安 m/s^2


def sec(v):
    if isinstance(v, (int, float)):
        return float(v)
    p = [float(q) for q in v.split(":")]
    return sum(q * 60**i for i, q in enumerate(reversed(p)))


def sigma(q):
    """一致度 → 位置の誤差の見積もり m"""
    for lo, s in ((0.88, 11), (0.82, 15), (0.75, 21), (0.67, 32), (0.58, 48)):
        if q >= lo:
            return s
    return 85


def smooth(obs, t0, t1, acc, dt):
    ts = sorted({o[0] for o in obs} | set(np.arange(t0, t1 + 0.1, dt).tolist()))
    O = {}
    for o in obs:
        O.setdefault(o[0], []).append(o)

    def run():
        n = len(ts)
        X, P = np.zeros((n, 4)), np.zeros((n, 4, 4))
        Xp, Pp = X.copy(), P.copy()
        f = O[next(t for t in ts if t in O)][0]
        x, C = np.array([f[1], f[2], 0, 0.0]), np.diag([1e5, 1e5, 900, 900.0])
        for i, t in enumerate(ts):
            if i:
                h, q = t - ts[i - 1], acc * acc
                F, Q = np.eye(4), np.zeros((4, 4))
                F[0, 2] = F[1, 3] = h
                for a in (0, 1):
                    Q[a, a], Q[a, a + 2], Q[a + 2, a], Q[a + 2, a + 2] = q * h**3 / 3, q * h * h / 2, q * h * h / 2, q * h
                x, C = F @ x, F @ C @ F.T + Q
            Xp[i], Pp[i] = x, C
            for o in O.get(t, []):
                H = np.eye(2, 4)
                K = C @ H.T @ np.linalg.inv(H @ C @ H.T + np.eye(2) * o[3] ** 2)
                x, C = x + K @ (np.array(o[1:3]) - H @ x), (np.eye(4) - K @ H) @ C
            X[i], P[i] = x, C
        for i in range(n - 2, -1, -1):
            F = np.eye(4)
            F[0, 2] = F[1, 3] = ts[i + 1] - ts[i]
            G = P[i] @ F.T @ np.linalg.inv(Pp[i + 1])
            X[i] = X[i] + G @ (X[i + 1] - Xp[i + 1])
            P[i] = P[i] + G @ (P[i + 1] - Pp[i + 1]) @ G.T
        return X, P

    for _ in range(3):  # 外れ値を落としてやり直す
        X, P = run()
        bad = [(t, o) for i, t in enumerate(ts) for o in O.get(t, []) if o[3] > 4 and math.hypot(o[1] - X[i, 0], o[2] - X[i, 1]) > 3.2 * o[3] + 12]
        if not bad or len(bad) == sum(map(len, O.values())):
            break
        for t, o in bad:
            O[t].remove(o)
            if not O[t]:
                del O[t]
    X, P = run()
    return {t: (X[i], math.sqrt(P[i, 0, 0])) for i, t in enumerate(ts)}, sorted(O)


def load(base, f, key):
    d = json.load(open(os.path.join(base, f)))
    return [(d["t0"] + d["step"] * int(i), v) for i, v in d[key].items()]


def pick_heights(s, rows, F):
    """床の高さから選ぶ。景色で分かっている高さ(z_hint)が変わる所で区切って解く"""
    H = [(sec(a), sec(b), z) for a, b, z in s.get("z_hint", [])]
    hint = lambda t: next((z for a, b, z in H if a <= t <= b), None)
    i = 0
    while i < len(rows):
        j, h = i, hint(rows[i][0])
        while j < len(rows) and hint(rows[j][0]) == h:
            j += 1
        for r, z in zip(rows[i:j], F.heights([r[:3] for r in rows[i:j]], s.get("under", False), h)):
            r[3] = round(z, 1)
        i = j


def follow_floor(rows, obs, F, name):
    """[(行, 動き)] を通路に沿わせる"""
    L = [dict(t=r[0], x=r[1], y=r[2], z=r[3], mode=m, c=r[4]) for r, m in rows]
    for p, q in zip(L, L[1:]):
        dt = max(q["t"] - p["t"], 0.1)
        q["jump"] = dt > 45 or math.hypot(q["x"] - p["x"], q["y"] - p["y"]) / dt > 70
    L, log = F.reroute(L, sorted(obs))
    for t, why, x, y, z in log:
        print(f"  要確認 {name} {int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d} {why} ({x:.0f}, {y:.0f}, {z:.0f})")
    return [[round(q["t"], 1), round(q["x"], 1), round(q["y"], 1), None if q["z"] is None else round(q["z"], 1), q["c"]] + ([1] if q.get("tight") else []) for q in L]


def segment(s, base, every, F=None):
    t0, t1, sh, drop = sec(s["from"]), sec(s["to"]), s.get("shift", 0), [(sec(a), sec(b)) for a, b in s.get("drop", [])]
    ob = []
    for f in ([s["src"]] if isinstance(s.get("src"), str) else s.get("src", [])):
        for t, r in load(base, f, "P"):
            t += sh
            if t0 <= t <= t1 and r[0] >= s.get("qmin", 0.55) and r[4] in s.get("cams", "FHC") and not any(a < t < b for a, b in drop):
                ob.append((t, r[1], r[2], sigma(r[0])))
    ob += [(sec(t), x, y, 3.0) for t, x, y in s.get("fix", [])]
    if len(ob) < 2:
        raise SystemExit(f"{s['id']} {s['from']}〜{s['to']}: 使える点が {len(ob)} 個しかありません")
    X, used = smooth(sorted(ob), t0, t1, s.get("acc", ACC[s["kind"]]), every)
    al = sorted([(t + sh, v) for t, v in load(base, s["alt"], "alt")] if s.get("alt") else []) + [(sec(t), v) for t, v in s.get("alt_fix", [])]
    al.sort()
    rows = []
    for t in np.arange(t0, t1 + 0.01, every):
        v, sd = X[float(t)]
        near = min((abs(q - t) for q in used), default=99)
        z = max(0.0, float(np.interp(t, [a[0] for a in al], [a[1] for a in al]))) if al else None if s.get("z") == "floor" else s.get("z")
        n = 1 if F else None
        rows.append([round(float(t), 1), round(float(v[0]), n), round(float(v[1]), n), None if z is None else round(z, 1), 0 if sd < 13 and near <= 6 else 1 if sd < 30 and near <= 13 else 2])
    if s.get("z") == "floor":
        if F is None:
            raise SystemExit(f'{s["id"]}: "z": "floor" には、全体の "floor" が要ります')
        pick_heights(s, rows, F)
    return rows, [(t, x, y) for t, x, y, _ in ob if t in set(used)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("--out")
    ap.add_argument("--every", type=float, default=2)
    ap.add_argument("--compare", nargs=2)
    a = ap.parse_args()
    spec, base, T, OB = json.load(open(a.spec)), os.path.dirname(os.path.abspath(a.spec)), {}, {}
    F = None
    if spec.get("floor"):
        from floor import Floor

        F = Floor(os.path.join(base, spec["floor"]))
    for s in spec["segments"]:
        rows, ob = segment(s, base, a.every, F)
        T.setdefault(s["id"], []).extend((r, s["kind"]) for r in rows)
        OB.setdefault(s["id"], []).extend(ob)
    for n, R in T.items():
        R.sort(key=lambda r: r[0][0])
        R = [r for i, r in enumerate(R) if i == 0 or r[0][0] > R[i - 1][0][0]]
        T[n] = follow_floor(R, OB[n], F, n) if F else [r for r, _ in R]
    for n, R in T.items():
        c = [sum(q[4] == j for q in R) for j in range(3)]
        v = max((math.hypot(q[1] - p[1], q[2] - p[2]) / (q[0] - p[0]) for p, q in zip(R, R[1:]) if 0 < q[0] - p[0] <= a.every + 0.1), default=0)
        print(f"{n}: {len(R)}点 高{c[0]} 中{c[1]} 低{c[2]} 最高 {v:.0f} m/s")
    if a.compare:
        p, q = ({r[0]: r for r in T[n] if r[4] == 0} for n in a.compare)
        d = [math.hypot(p[t][1] - q[t][1], p[t][2] - q[t][2]) for t in p if t in q]
        print(f"{a.compare[0]} と {a.compare[1]}: {len(d)}点 差の中央値 {np.median(d):.1f}m 90%点 {np.percentile(d, 90):.0f}m")
    if a.out:
        with open(a.out, "w") as f:
            f.write("// 自動生成（build_tracks.py）。手で直さない。[秒, x, y, 高さ(null=地面), 確からしさ 0=高 1=中 2=低, 地下=1]\nexport const TRACKS = " + json.dumps(T, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main()
