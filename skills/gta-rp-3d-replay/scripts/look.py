# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""auto.py で切り出したコマと測った点を、時刻で引いて見る（spec.py と data.js を手で書くときの道具）。時刻はどれも本当の時刻 h:mm:ss

  uv run look.py pair   <場面> <開始> <終了> <id>… [--every 1] [--zoom 1]      何人かの画面を、同じ時刻でそろえて並べる（だれがだれを運んだか、同じ車か）
  uv run look.py crop   <場面> <開始> <終了> <id> --box 0.75 0.7 1 1 [--zoom 2] 1人の画面の一部だけを、時刻順に並べる（高度計の数字、札の名前。割合で x0 y0 x1 y1）
  uv run look.py points <場面> <開始> <終了> <id>…                             5秒ごとの測定点。F徒歩 C車 H空、「?」は一致度0.6未満、「!」は0.5未満（使われない）
  uv run look.py fix    <場面>                                                 spec.py に手で書いた fix・at が、測った点と25mより離れている所
  uv run look.py clock  <場面> [--also 乗った人 相手 開始 終了]…                 同乗・運搬の2人の点がいちばん重なる、時計のずれ（0.25秒刻み）

pair と crop の絵は build/cap/ に入る（配信の画面なので、公開する物に入れない）。--every 2 で10秒おき"""
import argparse, json, math
from pathlib import Path

T = lambda s: s if isinstance(s, (int, float)) else sum(float(v) * 60 ** i for i, v in enumerate(reversed(s.split(":"))))
hms = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
J = lambda f: json.load(open(f))


def spec(B): g = {"__file__": str(B / "spec.py")}; exec((B / "spec.py").read_text(), g); return g
def zero(B, c, k):  # 0コマ目の時刻。spec.py に T0 があれば、手で直した時計を使う
    if "T0" not in c: c["T0"] = spec(B).get("T0", {}) if (B / "spec.py").exists() else {}
    return c["T0"].get(k, c["people"][k].get("t0"))


def pts(B, g, k, ok):  # 測った点 [(時刻, x, y)]。時計の直し（spec.py の T0）を入れた後
    f = B / f"measured/{k}.json"
    return sorted((g["TIME"](k, int(n)), v[1], v[2]) for n, v in J(f)["P"].items() if v[0] >= ok) if f.exists() and k not in g.get("SEC", ()) else []


def frames(B, c, k):  # 時刻 → コマの絵
    import cv2
    f = B / f"cap/{k}-2.f"; w, h, cols, n = map(int, f.with_suffix(".f.meta").read_text().split(",")[:4]); I = cv2.imread(str(f.with_suffix(".f.webp"))); t0 = zero(B, c, k)
    def at(t, z, box=(0, 0, 1, 1)):
        i = min(n - 1, max(0, int((t - t0) / 5 + 0.5))); v = I[i // cols * h:i // cols * h + h, i % cols * w:i % cols * w + w][int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]
        return cv2.resize(v, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC), t0 + 5 * i
    return at


def sheet(B, c, a, box, name):
    import cv2, numpy as np
    ts = [T(a.start) + 5 * a.every * i for i in range(int((T(a.end) - T(a.start)) / (5 * a.every)) + 1)]; G = {k: frames(B, c, k) for k in a.id}; rows = []; W = None
    for k in a.id:
        L = []
        for t in ts:
            v, u = G[k](t, a.zoom, box); bar = np.zeros((14, v.shape[1], 3), np.uint8); cv2.putText(bar, f"{k} {hms(u)}"[-max(5, v.shape[1] // 8):], (2, 11), 0, 0.42, (0, 255, 255), 1); L.append(np.vstack([bar, v]))
        W = W or max(1, 1960 // L[0].shape[1]); L += [np.zeros_like(L[0])] * (-len(L) % W); rows.append([np.hstack(L[i:i + W]) for i in range(0, len(L), W)])
    w = max(r.shape[1] for R in rows for r in R); out = B / f"cap/{name}.jpg"  # 折り返しても、同じ時刻の人が上下に並ぶ順にする
    cv2.imwrite(str(out), np.vstack([np.pad(r, ((0, 0), (0, w - r.shape[1]), (0, 0))) for R in zip(*rows) for r in R]), [1, 85]); print(out)


def points(B, c, a):
    for k in a.id:
        f = B / f"measured/{k}.json"; f = f if f.exists() else B / f"auto/{k}.json"; d = J(f); t0 = zero(B, c, k); o = []
        for n, v in sorted(d["P"].items(), key=lambda z: int(z[0])):
            t = t0 + d.get("step", 5) * int(n)
            if T(a.start) <= t <= T(a.end): o.append(f"{hms(t)[2:]}{v[4]}({v[1]:.0f},{v[2]:.0f}){'' if v[0] >= 0.6 else '?' if v[0] >= 0.5 else '!'}")
        print(k, c["people"][k]["name"], "番地まで" if "postal" in d else "模様だけ", *o)


def fix(B, c, a):
    g = spec(B); bad = 0
    for k, s in g["S"].items():
        P = pts(B, g, k, 0.7)
        for p, q, m, *o in s.get("seg", []) if P else []:
            o = o[0] if o else {}
            W = [(z[0], z[1:3], [min(((abs(t - T(z[0])), (x, y)) for t, x, y in P), key=lambda r: r[0])]) for z in o.get("fix", ())] + ([(p, o["at"][:2], [(0, (x, y)) for t, x, y in P if T(p) - 6 <= t <= T(p) + 12])] if "at" in o else [])
            for t, xy, near in W:
                near = [r[1] for r in near if r[0] <= 3.5]; e = min((math.dist(xy, r) for r in near), default=0)
                if e > 25: bad += 1; print(f"{k} {c['people'].get(k, {}).get('name', '')} {t} 手書き ({xy[0]:.0f},{xy[1]:.0f}) 測定", *(f"({x:.0f},{y:.0f})" for x, y in near[:4]), f"離れ {e:.0f}m")
    print(f"{bad}か所。測定のほうが読み違いのこともあるので、絵で確かめてから直す")


def clock(B, c, a):
    g = spec(B); R = [(k, o[0]["with"], p, q) for k, s in g["S"].items() for p, q, m, *o in s.get("seg", []) if m == "ride"] + [tuple(x) for x in a.also]
    def at(L, t):
        for p, q in zip(L, L[1:]):
            if p[0] <= t <= q[0] and q[0] - p[0] <= 10.5: u = (t - p[0]) / (q[0] - p[0]); return p[1] + (q[1] - p[1]) * u, p[2] + (q[2] - p[2]) * u
    for k, w, p, q in R:
        A = [z for z in pts(B, g, k, 0.5) if T(p) <= z[0] <= T(q)]; L = pts(B, g, w, 0.5); res = {}
        for i in range(-24, 25):
            d = sorted(math.dist(z[1:], e) for z in A if (e := at(L, z[0] + i / 4)))
            if len(d) >= 5: res[i / 4] = d[len(d) // 2]
        if 0 not in res: print(f"{k} → {w} {p}〜{q}  比べられる点が少ない"); continue
        m = min(res, key=res.get); ok = [i for i in res if res[i] < res[m] + 4]
        print(f"{k} → {w} {p}〜{q}  いま {res[0]:.0f}m、{m:+.2f}秒で {res[m]:.0f}m（ほぼ同じ幅 {min(ok):+.2f}〜{max(ok):+.2f}）", "← 直す候補" if not min(ok) <= 0 <= max(ok) else "")


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="do", required=True)
for n in ("pair", "crop", "points", "fix", "clock"):
    q = s.add_parser(n); q.add_argument("scene")
    if n in ("pair", "crop", "points"): q.add_argument("start"); q.add_argument("end"); q.add_argument("id", nargs="+")
    if n in ("pair", "crop"): q.add_argument("--every", type=int, default=1); q.add_argument("--zoom", type=float, default=1)
    if n == "crop": q.add_argument("--box", type=float, nargs=4, required=True)
    if n == "clock": q.add_argument("--also", nargs=4, action="append", default=[])
a = p.parse_args(); B = Path(a.scene) / "build"; c = J(B / "auto.json")
{"pair": lambda: sheet(B, c, a, (0, 0, 1, 1), "pair"), "crop": lambda: sheet(B, c, a, a.box, "crop"), "points": lambda: points(B, c, a), "fix": lambda: fix(B, c, a), "clock": lambda: clock(B, c, a)}[a.do]()
