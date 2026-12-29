# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""車・ヘリで位置が抜けている間と、読みがあやしい点を、広い範囲で照合し直す（auto.py で作った場面用。build/cap/ の切り抜きと build/spec.py を使う）

  uv run rematch.py <場面フォルダ> [人のid …]            見つかった点と、いまの点からの離れを出すだけ
  uv run rematch.py <場面フォルダ> [人のid …] --write    measured/<id>.json に入れる（元の点は同じファイルの "before" に残る）
  uv run rematch.py <場面フォルダ> [人のid …] --weak     元の点のうち、一致度の低い物（0.65未満）も疑う。合っている点をこわさないように、差が 0.2 以上の物だけを採る

track_guided.py は粗い記録の近くだけを探すので、記録が無い所・ずれている所では、近くの似た模様を拾うか、抜けたままになる。
採用するのは、次の両方を満たす点だけ（1つだけ大きく寄り道する点は、差が2倍いる）。
  ・120m以上離れた、ほかのどの場所よりも一致度が 0.08 以上高い（一致度の高さそのものは当てにならない。間違った場所でも 0.6 はふつうに出る）
  ・前後の確かな点と、採用した点どうしから、車やヘリの速さで行ける。曲がれないほど急に向きを変えない"""
import argparse, json, math, multiprocessing as mp
from pathlib import Path
import cv2
from win import HOW
from minimap import World, cells, coarse, found, refine

T = lambda s: float(s) if isinstance(s, (int, float)) else sum(float(v) * 60 ** i for i, v in enumerate(reversed(s.split(":"))))
hms = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
FAR, MARGIN, SURE, LOW, BEND, FAST = 120, 0.08, 0.2, 0.4, 12, {"C": 72, "H": 75}  # 車は時速250kmまで出る。58（時速209km）にしていたら、トンネルを飛ばす車の正しい点を捨てていた
near = lambda p, q, dt, cam: math.dist(p, q) <= FAST[cam] * dt + 40
CS = {}


def bend(P, i):
    """前後の点との間で、どれだけ急に速さと向きを変えたことになるか (m/秒²)。P = {コマ: (x, y)}。正しい点は、時速250kmの車でも10くらいまで"""
    u, w = max((j for j in P if i - 5 < j < i), default=None), min((j for j in P if i < j < i + 5), default=None)
    if u is None or w is None: return 0
    a, b = ([(P[q][n] - P[p][n]) / (5 * (q - p)) for n in (0, 1)] for p, q in ((u, i), (i, w)))
    return math.dist(a, b) / (2.5 * (w - u))



def load(w):  # 子が最初に1回呼ぶ。fork なら同じ物をさし直すだけ、spawn（Windows）なら地図と画像を受け取る
    global W
    W = w; cv2.setNumThreads(1)


def look(a):
    f, meta, i, cams, box = a; o = []
    if f not in CS:
        w, h, cols, n = map(int, Path(meta).read_text().split(",")); CS.clear(); CS[f] = cells([f], cols, w, h, 99, n)
    c = CS[f][i] if i < len(CS[f]) else None
    for cam in cams if c is not None else "":
        u = []
        for r in coarse(W, c, cam, *box, 34, 12, 30, 240):
            if all(math.dist(r[1:3], s[1:3]) > 70 for s in u): u.append(r)
        for r in u[:6]: s, p = refine(W, c, cam, [r]); o.append([round(float(s), 3), *(round(float(v), 1) for v in p), cam])
    return sorted(o, reverse=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("scene"); ap.add_argument("ids", nargs="*"); ap.add_argument("--write", action="store_true"); ap.add_argument("--weak", action="store_true", help="一致度 0.65 未満の元の点も疑って探し直す（時間は3倍ほど）"); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
    global W
    B = Path(a.scene).resolve() / "build"; c = found(json.load(open(B / "auto.json"))); g = {"__file__": str(B / "spec.py")}; exec((B / "spec.py").read_text(), g); ar = c.get("area") or [-3300, 1900, -3650, 2800]; J, G = [], []
    for k, s in g["S"].items():
        f, m = B / f"cap/{k}-2.m.webp", B / f"measured/{k}.json"
        if a.ids and k not in a.ids or k in g.get("SEC", ()) or not f.exists() or not m.exists(): continue
        d = json.load(open(m)); P = {int(n): v for n, v in d["P"].items()}; q = B / f"auto/{k}.postal.json"; num = {int(n) for n in json.load(open(q)).get("postal", {})} if q.exists() else set(); tm = lambda i: g["TIME"](k, i)
        no = [(T(x), T(y)) for x, y in s.get("drop", ())] + [(T(x), T(y)) for x, y, w, *_ in s.get("seg", ()) if w in ("foot", "lying", "ride", "gap")]  # 目で見て決めた所は変えない
        sure = sorted(i for i, v in P.items() if v[0] >= (0.65 if a.weak else 0.6) or v[0] >= 0.5 and (v[4] == "F" or i in num))
        for x, y in zip(sure, sure[1:]):
            cams = "".join(sorted({P[i][4] for i in range(x, y + 1) if i in P} - {"F"}))
            if tm(y) < g["START"] or tm(x) > g["END"] or not cams: continue
            I = [i for i in range(x + 1, y) if not any(p <= tm(i) <= q for p, q in no)]
            if not I or y - x < 4 and all(i in P for i in I): continue
            r = min(1100, 30 * 5 * (y - x) / 2 + 200); X, Y = [P[x][1], P[y][1]], [P[x][2], P[y][2]]; box = [max(ar[0] + 100, min(X) - r), min(ar[1] - 100, max(X) + r), max(ar[2] + 100, min(Y) - r), min(ar[3] - 100, max(Y) + r)]
            G.append((k, x, y, P, I, len(J), m, d, tm)); J += [(str(f), str(f)[:-4] + "meta", i, cams, box) for i in I]
    W = World(c["atlas"], tuple(ar), c["patch"])
    with mp.get_context(HOW).Pool(a.workers, load, (W,)) as ex: R = ex.map(look, J, 6)
    print(f"{len(G)}か所 {len(J)}コマを探した"); done = {}; N = 0
    for k, x, y, P, I, n0, m, d, tm in G:
        ok = {x: P[x][1:3], y: P[y][1:3]}; A, gap = {}, {}
        for i, L in zip(I, R[n0:]):
            L = [q for q in L if near(q[1:3], ok[x], 5 * (i - x), q[4]) and near(q[1:3], ok[y], 5 * (y - i), q[4])]
            gap[i] = L[0][0] - max((q[0] for q in L if math.dist(q[1:3], L[0][1:3]) > FAR), default=LOW - MARGIN) if L else 0
            if gap[i] >= (SURE if a.weak else MARGIN) and L[0][0] >= LOW: A[i] = L[0]
        while True:  # つながらない点のうち、いちばん一致度の低い物から外す
            bad = {i for u, v in zip(sorted(A), sorted(A)[1:]) if not near(A[u][1:3], A[v][1:3], 5 * (v - u), A[v][4]) for i in (u, v)}
            if not bad: break
            A.pop(min(bad, key=lambda i: A[i][0]))
        for i in sorted(A, key=lambda i: A[i][0]):  # 1つだけ大きく寄り道する点は、差がはっきりしているときだけ残す
            u, v = max(j for j in (x, *A) if j < i), min(j for j in (y, *A) if j > i); at = lambda j: A[j][1:3] if j in A else ok[j]
            if (math.dist(at(u), A[i][1:3]) + math.dist(A[i][1:3], at(v))) / (5 * (v - u)) > 0.65 * FAST[A[i][4]] and gap[i] < 2 * MARGIN: A.pop(i)
        A = {i: v for i, v in A.items() if i not in P or P[i][0] < 0.5 or math.dist(v[1:3], P[i][1:3]) > 60}
        near_ok = {j: v[1:3] for j, v in P.items() if v[0] >= 0.5 and j not in A}
        while A and bend(Q := {**near_ok, **{i: v[1:3] for i, v in A.items()}}, i := max(A, key=lambda i: bend(Q, i))) > BEND: A.pop(i)  # その速さでは曲がれない点を、ひどい順に外す
        if not A: continue
        N += len(A); print(f"{k} {c['people'][k]['name']} {hms(tm(x))}→{hms(tm(y))}  {len(I)}コマ中{len(A)}"); print("   ", " ".join(f"{hms(tm(i))[2:]}({v[1]:.0f},{v[2]:.0f}){v[0]:.2f}差{gap[i]:.2f}" + (f"←{math.dist(v[1:3], P[i][1:3]):.0f}m" if i in P and math.dist(v[1:3], P[i][1:3]) > 40 else "") for i, v in A.items()))
        w = done.setdefault(k, (m, d))[1]
        for i, v in A.items():
            w.setdefault("before", {}).setdefault(str(i), w["P"].get(str(i))); w["P"][str(i)] = [max(0.5, v[0]), *v[1:]]
        for i in I:  # 採用した点から行けない、あやしい点は消す
            if i in P and i not in A and any(abs(j - i) <= 6 and not near(P[i][1:3], v[1:3], 5 * abs(j - i), "H" if P[i][4] == "H" else "C") for j, v in A.items()): w.setdefault("before", {}).setdefault(str(i), P[i]); w["P"].pop(str(i), None)
    print(f"計 {N}点" + ("" if a.write else "（見るだけ。入れるなら --write）"))
    for m, d in done.values() if a.write else ():
        d["P"] = dict(sorted(d["P"].items(), key=lambda q: int(q[0]))); json.dump(d, open(m, "w"))


if __name__ == "__main__":
    main()
