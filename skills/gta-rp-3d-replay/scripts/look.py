# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "scipy>=1.11", "opencv-python-headless>=4.9"]
# ///
"""auto.py で切り出したコマと測った点を、時刻で引いて見る（spec.py と data.js を手で書くときの道具）。時刻はどれも本当の時刻 h:mm:ss

  uv run look.py line   <場面> <id>… [--every 2 --cols 13 --width 196]          1人の最初から最後までを、10秒おきの1枚の絵にする。測る前に全員ぶん読むと、だれがいつどこで何をしていたかが分かる
  uv run look.py pair   <場面> <開始> <終了> <id>… [--every 1] [--zoom 1]      何人かの画面を、同じ時刻でそろえて並べる（だれがだれを運んだか、同じ車か）
  uv run look.py crop   <場面> <開始> <終了> <id> --box 0.75 0.7 1 1 [--zoom 2] 1人の画面の一部だけを、時刻順に並べる（高度計の数字、札の名前。割合で x0 y0 x1 y1）
  uv run look.py points <場面> <開始> <終了> <id>…                             5秒ごとの測定点。F徒歩 C車 H空、「?」は一致度0.6未満、「!」は0.5未満（使われない）
  uv run look.py fix    <場面>                                                 spec.py に手で書いた fix・at が、測った点と25mより離れている所
  uv run look.py clock  <場面> [--also 乗った人 相手 開始 終了]…                 同乗・運搬の2人の点がいちばん重なる、時計のずれ（0.25秒刻み）。何組も足すときは、1組ごとに --also を書く
  uv run look.py mates  <場面> [<開始> <終了>] [--near 45]                      同じ道を同じ時に動き続けている組を探す（同乗の書きもらし。spec.py の同乗と見比べる）。時計を直した後に見る
  uv run look.py redo   <場面> <開始> <終了> <id> --box x0 x1 y0 y1 [--cams C] [--vmax 9]   別の場所に合ってしまった区間を、いるはずの範囲だけで測り直して差しかえる（泳ぎ・徒歩は --cams F --vmax 9）。番地の段の前にやると、番地が正しい所を見る
  uv run look.py redone <場面>                                                 測り直した区間を、もう一度入れる（go で位置を測り直した後）
  uv run look.py holes  <場面>                                                 仕上げの前に、全員ぶん見る。乗り物で測れていない長い区間、動き方と地図の縮尺の食い違い、速すぎる点
  uv run look.py stray  <場面>                                                 経路を作った後に見る。車とバイクが道から外れている割合、道の外を通る長い直線、走っている途中の跳び（auto.json は要らない）
  uv run look.py gauge  <場面>                                                 holes の後に、全員ぶん見る（10秒ほど）。画面に速度計・ヘリの計器が出ているかで、乗り降りの時刻の書きまちがいを探す。--rides <id>… で、その人がヘリに乗っていた時間の一覧（何度も乗り降りする救急隊に）
  uv run look.py bells  <場面>                                                 警察の全員に同時に出る赤い知らせで、時計がずれている人を探す（1分ほど）
  uv run look.py see    <場面> <開始> <終了> <id>… [--cam C]                    画面の地図と、今の経路（tracks.js）の位置で描いた地図を、上下に並べる。照合が読めない間の道順を、目で確かめる
  uv run look.py trace  <場面> [<開始> <終了> <id>…] [--box x0 x1 y0 y1 | --near 350] [--cam H] [--hide x0 y0 x1 y1] [--dry] [-v]   車とヘリの位置を、もっと正確に測り直す（山の中・顔で一部が隠れた地図でもよい）。経路が1度できた後に、時刻と id を書かずに走らせると、全員ぶん
  uv run look.py pace   <場面> <id> --pts='x,y x,y …' --kmh 0:33:30=0 0:33:35=108 … [--at 0:33:48=-1242,-589 …]   走った道の折れ線と、画面の速度計の数字から、spec.py に書く fix を出し、see と同じ絵も作る。--at は画面で場所が分かった時刻
  uv run look.py ammo   <場面> <開始> <終了> <id>=x0,y0,x1,y1 …                  だれが倒したか、の1つ目。downs.mjs --cap で切り出したコマから、弾の残りの数字だけを1秒ごとに並べる（場所は割合で、人ごとに書く）。数字が減っている人が撃っていた人
  uv run look.py down   <場面> <倒れた時刻> <id>… [--before 6 --after 1 --width 480]   その2つ目。倒れた前後の画面を、人ごとに段を分けて並べる。撃っていた人が何を狙っていたか（人か、ヘリか、船か）を見る

pair と crop と down の絵は build/cap/ に入る（配信の画面なので、公開する物に入れない）。--every 2 で10秒おき"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json, math
from pathlib import Path

T = lambda s: s if isinstance(s, (int, float)) else sum(float(v) * 60 ** i for i, v in enumerate(reversed(s.split(":"))))
hms = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
J = lambda f: json.load(open(f))


def spec(B): g = {"__file__": str(B / "spec.py")}; exec((B / "spec.py").read_text(), g); return g
def secs(g): return lambda t: t if not isinstance(t, str) else T(t) + (g["BASE_H"] * 3600 if t.count(":") == 1 else 0)  # spec.py の時刻 → 秒（「分:秒」だけなら BASE_H を足す）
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


def line(B, c, a):
    import cv2, numpy as np
    for k in a.id:
        at = frames(B, c, k); L = []
        for t in np.arange(c["start"], c["end"] + 1, 5 * a.every):
            v, u = at(t, 1); v = cv2.resize(v, (a.width, v.shape[0] * a.width // v.shape[1]), interpolation=cv2.INTER_AREA); cv2.rectangle(v, (0, 0), (36, 11), (0, 0, 0), -1); cv2.putText(v, hms(u)[-5:], (1, 9), 0, 0.33, (255, 255, 255), 1, cv2.LINE_AA); L.append(v)
        L += [np.zeros_like(L[0])] * (-len(L) % a.cols); out = B / f"cap/line-{k}.jpg"; cv2.imwrite(str(out), np.vstack([np.hstack(L[i:i + a.cols]) for i in range(0, len(L), a.cols)]), [1, 82]); print(out)


def shots(B, k):  # downs.mjs --cap のコマ → 時刻（秒）を渡すと1コマを返す関数
    import cv2
    f = B / f"cap/{k}-k.f"; w, h, cols, n = map(int, f.with_suffix(".f.meta").read_text().split(",")[:4]); I = cv2.imread(str(f.with_suffix(".f.webp"))); N = {t: i for i, t in enumerate(J(B / "cap/k_times.json")[k])}
    return lambda t: I[N[t] // cols * h:N[t] // cols * h + h, N[t] % cols * w:N[t] % cols * w + w] if t in N else None


def stack(B, R, cols, name):  # 人ごとの絵の並び → 折り返して1枚に
    import cv2, numpy as np
    o = [np.hstack(L[i:i + cols]) for L in ([*L, *[np.zeros_like(L[0])] * (-len(L) % cols)] for L in R) for i in range(0, len(L), cols)]; w = max(r.shape[1] for r in o); out = B / f"cap/{name}.jpg"
    cv2.imwrite(str(out), np.vstack([np.pad(r, ((0, 0), (0, w - r.shape[1]), (0, 0))) for r in o]), [1, 88]); print(out)


def ammo(B, c, a):
    import cv2, numpy as np
    R = []
    for q in a.id:
        k, b = q.split("="); x0, y0, x1, y1 = map(float, b.split(",")); at = shots(B, k); L = []
        for t in range(int(T(a.start)), int(T(a.end)) + 1):
            if (v := at(t)) is None: continue
            h, w = v.shape[:2]; v = v[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]; v = cv2.resize(v, (150, 150 * v.shape[0] // v.shape[1]), interpolation=cv2.INTER_CUBIC); bar = np.zeros((20, 150, 3), np.uint8); cv2.putText(bar, f"{k} {hms(t)[2:]}", (3, 15), 0, 0.48, (0, 255, 255), 1); L.append(np.vstack([bar, v]))
        if L: R.append(L)
        else: print(k, "その時刻のコマが無い")
    stack(B, R, 12, "ammo")


def down(B, c, a):
    import cv2, numpy as np
    t0 = int(T(a.at)); R = []
    for k in a.id:
        at = shots(B, k); L = []; F = [at(t0 + d) for d in range(-a.before, a.after + 1)]; none = np.zeros(next((v.shape for v in F if v is not None), (360, 640, 3)), np.uint8)
        for d, v in zip(range(-a.before, a.after + 1), F):
            v = (none if v is None else v).copy(); [cv2.putText(v, f"{k} {d:+d}", (8, v.shape[0] - 10), 0, 1.1, col, th) for col, th in (((0, 0, 0), 6), ((0, 255, 255), 2))]; L.append(cv2.resize(v, (a.width, a.width * v.shape[0] // v.shape[1]), interpolation=cv2.INTER_AREA))
        R.append(L)
    stack(B, R, max(1, 1960 // a.width), "down")


def points(B, c, a):
    for k in a.id:
        f = B / f"measured/{k}.json"; f = f if f.exists() else B / f"auto/{k}.json"; d = J(f); t0 = zero(B, c, k); o = []
        for n, v in sorted(d["P"].items(), key=lambda z: int(z[0])):
            t = t0 + d.get("step", 5) * int(n)
            if T(a.start) <= t <= T(a.end): o.append(f"{hms(t)[2:]}{v[4]}({v[1]:.0f},{v[2]:.0f}){'' if v[0] >= 0.6 else '?' if v[0] >= 0.5 else '!'}")
        print(k, c["people"][k]["name"], "番地まで" if "postal" in d else "模様だけ", *o)


def fix(B, c, a):
    g = spec(B); bad = 0; sec = secs(g)
    for k, s in g["S"].items():
        P = pts(B, g, k, 0.7)
        for p, q, m, *o in s.get("seg", []) if P else []:
            o = o[0] if o else {}
            W = [(z[0], z[1:3], [min(((abs(t - sec(z[0])), (x, y)) for t, x, y in P), key=lambda r: r[0])]) for z in o.get("fix", ())] + ([(p, o["at"][:2], [(0, (x, y)) for t, x, y in P if sec(p) - 6 <= t <= sec(p) + 12])] if "at" in o else [])
            for t, xy, near in W:
                near = [r[1] for r in near if r[0] <= 3.5]; e = min((math.dist(xy, r) for r in near), default=0)
                if e > 25: bad += 1; print(f"{k} {c['people'].get(k, {}).get('name', '')} {t} 手書き ({xy[0]:.0f},{xy[1]:.0f}) 測定", *(f"({x:.0f},{y:.0f})" for x, y in near[:4]), f"離れ {e:.0f}m")
    print(f"{bad}か所。測定のほうが読み違いのこともあるので、絵で確かめてから直す")


def clock(B, c, a):
    g = spec(B); sec = secs(g); R = [(k, o[0]["with"], p, q) for k, s in g["S"].items() for p, q, m, *o in s.get("seg", []) if m == "ride"] + [tuple(x) for x in a.also]
    def at(L, t):
        for p, q in zip(L, L[1:]):
            if p[0] <= t <= q[0] and q[0] - p[0] <= 10.5: u = (t - p[0]) / (q[0] - p[0]); return p[1] + (q[1] - p[1]) * u, p[2] + (q[2] - p[2]) * u
    for k, w, p, q in R:
        A = [z for z in pts(B, g, k, 0.5) if sec(p) <= z[0] <= sec(q)]; L = pts(B, g, w, 0.5); res = {}
        for i in range(-24, 25):
            d = sorted(math.dist(z[1:], e) for z in A if (e := at(L, z[0] + i / 4)))
            if len(d) >= 5: res[i / 4] = d[len(d) // 2]
        if 0 not in res: print(f"{k} → {w} {p}〜{q}  比べられる点が少ない"); continue
        m = min(res, key=res.get); ok = [i for i in res if res[i] < res[m] + 4]
        print(f"{k} → {w} {p}〜{q}  いま {res[0]:.0f}m、{m:+.2f}秒で {res[m]:.0f}m（ほぼ同じ幅 {min(ok):+.2f}〜{max(ok):+.2f}）", "← 直す候補" if not min(ok) <= 0 <= max(ok) else "")


def mates(B, c, a):
    import statistics
    g = spec(B); sec = secs(g); lo, hi = (T(a.start), T(a.end)) if a.start else (g["START"], g["END"]); R = {}
    for k in g["S"]:
        f = B / f"measured/{k}.json"
        if f.exists() and k not in g.get("SEC", ()): R[k] = sorted((g["TIME"](k, int(n)), v[1], v[2], v[4]) for n, v in J(f)["P"].items() if v and v[0] >= 0.5 and lo <= g["TIME"](k, int(n)) <= hi)
    out = []; I = list(R)
    def host(k, t, n=0):  # その時刻に乗せている人（自分で動いていれば本人）
        for x, y, _, *o in g["S"].get(k, {}).get("seg", []):
            if o and o[0].get("with") and sec(x) <= t <= sec(y) and n < 4: return host(o[0]["with"], t, n + 1)
        return k
    for i, k in enumerate(I):
        for w in I[i + 1:]:
            run = []
            for t, x, y, cam in R[k]:
                if cam == "F": continue  # 乗り物の縮尺で読めたコマだけ
                p = max((q for q in R[w] if t - 6 <= q[0] <= t), default=None); n = min((q for q in R[w] if t <= q[0] <= t + 6), default=None)
                if not p or not n: continue
                u = (t - p[0]) / max(n[0] - p[0], 0.1); d = math.dist((x, y), (p[1] + (n[1] - p[1]) * u, p[2] + (n[2] - p[2]) * u))
                if d > a.near: continue
                if run and t - run[-1][-1][0] <= 15: run[-1].append((t, d, x, y))
                else: run.append([(t, d, x, y)])
            for q in run:
                far = math.dist(q[0][2:], q[-1][2:])
                if len(q) >= 4 and far > 150: out.append((q[0][0], k, w, q[-1][0], len(q), statistics.median(z[1] for z in q), far))
    for t, k, w, e, n, d, far in sorted(out):
        ok = any(host(k, t + (e - t) * u) == host(w, t + (e - t) * u) for u in (0.25, 0.5, 0.75))
        print(f"{hms(t)}〜{hms(e)}  {k} {c['people'][k]['name']} と {w} {c['people'][w]['name']}  {n}コマ 差の中央値 {d:.0f}m、{far:.0f}m移動", "" if ok else "← spec.py に同乗が無い")
    print("前後に並んで走る2台も出る。同じ車かは、look.py pair で2人の画面を並べて決める")


def swap(B, k):  # 測り直した区間（auto/<id>.redo.json）を、auto/ と measured/ の点と差しかえる
    R = J(B / f"auto/{k}.redo.json"); o = []
    for f in (B / f"auto/{k}.json", B / f"measured/{k}.json"):
        if not f.exists(): continue
        M = J(f); M["P"] = dict(sorted(({i: v for i, v in M["P"].items() if not any(a <= int(i) < b for a, b in R["R"])} | R["P"]).items(), key=lambda z: int(z[0]))); f.write_text(json.dumps(M)); o.append(f.parent.name)
    return "差しかえた: " + "・".join(o)


def redo(B, c, a):
    import subprocess, sys, tempfile
    from minimap import found
    c = found(c)
    for k in a.id:
        g = B / f"auto/{k}.redo.json"; R = J(g) if g.exists() else {"R": [], "P": {}}; t0 = c["people"][k]["t0"]; w, h, cols, n = (B / f"cap/{k}-2.m.meta").read_text().split(",")[:4]
        i0, i1 = max(0, math.ceil((T(a.start) - t0) / 5)), min(int(n), int((T(a.end) - t0) / 5) + 1); x0, x1, y0, y1 = a.box; old = J(B / f"auto/{k}.json")["P"] if (B / f"auto/{k}.json").exists() else {}
        with tempfile.TemporaryDirectory() as d:
            q = subprocess.run([sys.executable, str(Path(__file__).with_name("track_minimap.py")), "--atlas", c["atlas"], "--sheet", str(B / f"cap/{k}-2.m.webp"), "--cell", f"{w}x{h}", "--cols", cols, "--rows", "999", "--n", n, "--t0", str(t0), "--cams", a.cams, "--patch", c["patch"], "--dense", "--workers", "2",
                "--area", *map(str, (x0 - 900, x1 + 900, y0 - 900, y1 + 900)), "--box", *map(str, a.box), "--range", str(i0), str(i1), *(["--vmax", str(a.vmax)] if a.vmax else []), *(["--hide", *map(str, a.hide)] if a.hide else []), "--out", d + "/o.json"], capture_output=True, text=True)
            if q.returncode: sys.exit(q.stderr[-800:])
            P = {i: v for i, v in J(d + "/o.json")["P"].items() if v[0] >= a.min}
        m = lambda P: sorted(v[0] for i, v in P.items() if i0 <= int(i) < i1); u, v = m(old), m(P); med = lambda L: f"{len(L)}/{i1 - i0}コマ 一致度{L[len(L) // 2]:.2f}" if L else "0コマ"
        print(k, c["people"][k]["name"], f"前 {med(u)} → 今 {med(v)}", *(f"{hms(t0 + 5 * int(i))[2:]}{v[4]}({v[1]:.0f},{v[2]:.0f})" + ("" if v[0] >= 0.7 else "?") for i, v in P.items()))
        R["P"] = {i: v for i, v in R["P"].items() if not i0 <= int(i) < i1} | P; R["R"] = [r for r in R["R"] if not (i0 <= r[0] and r[1] <= i1)] + [[i0, i1]]; g.write_text(json.dumps(R)); print("  ", swap(B, k))


def holes(B, c, a):
    """道に沿わせた線は、測れていなくても、もっともらしく見える。線だけ見ても気づけない所を、測った点から探す"""
    g = spec(B); V = ("car", "bike", "heli", "boat"); f = lambda t: hms(t); sec = secs(g); L1, L2, L3, L4, seen = [], [], [], [], 0
    def host(k, t, n=0):  # 乗せている人の、その時の動き（乗せている人も同乗なら、その先）
        for x, y, m, *o in g["S"].get(k, {}).get("seg", []):
            if sec(x) <= t <= sec(y): return host(o[0]["with"], t, n + 1) if m == "ride" and n < 4 else m
    for k, s in g["S"].items():
        if k in g.get("SEC", ()) or not (B / f"measured/{k}.json").exists(): continue
        name = c["people"][k]["name"]; D = [tuple(map(sec, d)) for d in s.get("drop", [])]
        P = sorted((g["TIME"](k, int(i)), v) for i, v in J(B / f"measured/{k}.json")["P"].items() if v and v[0] >= 0.5); P = [z for z in P if not any(x <= z[0] <= y for x, y in D)]; A = []
        for w, x, y, *e in s.get("add", []):  # spec.py で、ほかの人の点を借りている間は「測れていない」に数えない
            h = (e[0] if e else {}).get("shift", 0); A += [(g["TIME"](w, int(i)) + h, v) for i, v in J(B / f"measured/{w}.json")["P"].items() if v and v[0] >= 0.5 and sec(x) <= g["TIME"](w, int(i)) + h <= sec(y)]
        back = [u[0] for u, w in zip(P, P[1:]) if w[0] - u[0] < 6 and u[1][4] == w[1][4] == "C" and math.dist(u[1][1:3], w[1][1:3]) > 40 and not any(m != "car" and m != "bike" and sec(x) - 3 <= u[0] <= sec(y) + 3 for x, y, m, *_ in s.get("seg", []))
                and all((w[1][1] - u[1][1]) * math.sin(math.radians(z[1][3])) + (w[1][2] - u[1][2]) * math.cos(math.radians(z[1][3])) < -0.6 * math.dist(u[1][1:3], w[1][1:3]) for z in (u, w))]
        if any(q - p < 60 for p, q in zip(back, back[1:])): L4.append(f"{name} {k} " + " ".join(map(f, back)))
        for x, y, mode, *o in s.get("seg", []):
            o = o[0] if o else {}; x, y = sec(x), min(sec(y), g["END"])
            if o.get("seen"): seen += 1; continue  # 画面で確かめた所（spec.py の区間に seen: '理由'）
            if mode == "ride":
                bad = [z for z in P if x + 3 <= z[0] <= y - 3 and z[1][0] > 0.6 and z[1][4] == "F" and host(o["with"], z[0]) in V]
                if len(bad) > 1: L2.append(f"{name} {k} {f(x)}〜{f(y)} 同乗なのに徒歩の縮尺 {len(bad)}コマ: " + " ".join(f(z[0]) for z in bad[:6]))
            if mode in ("ride", "lying", "gap") or o.get("fixonly"): continue
            Q = [z for z in P if x <= z[0] <= y]; fix = [(sec(q[0]), [0, *q[1:3]]) for q in o.get("fix", []) if len(q) > 2]
            if mode in V:
                Z = sorted([z for z in P + A if x - 6 <= z[0] <= y + 6] + fix, key=lambda z: z[0])
                for u, w in zip(Z, Z[1:]):
                    d = math.dist(u[1][1:3], w[1][1:3])
                    if w[0] - u[0] >= a.gap and d > 100: L1.append((w[0] - u[0], f"{name} {k} {f(u[0])}〜{f(w[0])} {mode} {w[0] - u[0]:.0f}秒 {d:.0f}m"))
                if len(Z) < 2 and y - x >= a.gap: L1.append((y - x, f"{name} {k} {f(x)}〜{f(y)} {mode} {y - x:.0f}秒 点がほとんど無い"))
                for u, w in zip(Q, Q[1:]):
                    v = math.dist(u[1][1:3], w[1][1:3]) / (w[0] - u[0])
                    if v > (90 if mode == "heli" else 72): L3.append(f"{name} {k} {f(u[0])}〜{f(w[0])} {mode} 秒速{v:.0f}m（時速{v * 3.6:.0f}km）")
            bad = [z for z in Q if x + 3 <= z[0] <= y - 3 and z[1][0] > 0.6 and (z[1][4] == "F") == (mode in V)] if mode in V + ("foot", "diver") else []
            if len(bad) > 1: L2.append(f"{name} {k} {f(x)}〜{f(y)} {mode} なのに{'徒歩' if mode in V else '乗り物'}の縮尺 {len(bad)}/{len(Q)}コマ: " + " ".join(f(z[0]) for z in bad[:6]))
    print("== 乗り物で、測れていない長い区間（線は道に沿わせた想像。画面を見て、redo で範囲を絞って測る）", *([q for _, q in sorted(L1, reverse=True)] or ["なし"]), sep="\n  ")
    print("== 動き方と、地図の縮尺が合わない（車を降りた・海へ入った・乗った時刻が違うかもしれない）", *(L2 or ["なし"]), sep="\n  "); print("== 速すぎる点（画面の速度計と比べる。片方の点が先へ行きすぎている）", *(L3 or ["なし"]), sep="\n  ")
    print("== 車の向きと逆へ、続けて進んでいる（切り出したコマの時刻がずれている疑い。配信をその時刻で止めて、速度計が同じか比べる）", *(L4 or ["なし"]), sep="\n  ")
    if seen: print(f"（画面で確かめて seen と書いた {seen} 区間は、出していない）")


def stray(B, a):
    """できた経路（tracks.js）の車とバイクが、道（assets/maps/flat/roads.js）からどれだけ外れているか。上から見ただけでは、直線で飛んでいる所に気づきにくい"""
    import re, numpy as np
    from roads import Roads
    M = Roads(str(Path(__file__).resolve().parent.parent / "assets/maps/flat/roads.js")); f = B.parent.resolve().parent / "tunnels.json"
    for d in J(f) if f.exists() else []: M.draw(d["pts"], d.get("w", 12))
    s = (B.parent / "tracks.js").read_text(); N = json.loads(re.search(r"MODES\s*=\s*(\[.*?\])", s, re.S)[1].replace("'", '"')); W, L, skip, n = {}, [], [], [0, 0]
    for k, v in re.findall(r'^\s*"?([\w-]+)"?\s*:\s*(\[\[.*?\]\])', s, re.M | re.S):
        q = json.loads(v)
        for u, w in zip(q, q[1:]):
            if len(u) < 7 or len(w) < 7 or N[u[1]] not in ("car", "bike") or N[w[1]] != N[u[1]]: continue
            d = math.dist(u[5:7], w[5:7]); m = max(1, round(d / 5)); f = f"{k} {hms(u[0])}〜{hms(w[0])} {d:.0f}m ({u[5]:.0f},{u[6]:.0f})→({w[5]:.0f},{w[6]:.0f}) 確かさ{'高中低'[w[2]]}"
            if w[4] & 1: skip += [(d, f)] if d > 40 else []; continue
            o = sum(not M.near(u[5] + (w[5] - u[5]) * i / m, u[6] + (w[6] - u[6]) * i / m, 1) for i in range(m)); n[0] += m; n[1] += o; W.setdefault(k, []).append((o, m))
            if d > 100 and o > 0.35 * m: L.append((d, f + f" 道の外{100 * o // m}%"))
    print(f"== 車とバイクの道のり {n[0] * 5 / 1000:.0f}km のうち、道から6m以上外 {100 * n[1] / max(1, n[0]):.1f}%（駐車場・空き地・砂浜も数える。今までの場面は 2〜12%）")
    T = sorted(((sum(o for o, _ in v) * 5, 100 * sum(o for o, _ in v) / sum(m for _, m in v), k) for k, v in W.items()), reverse=True); print("  多い人: " + " / ".join(f"{k} {d}m（{p:.0f}%）" for d, p, k in T[:8]))
    for t, X in (("== 道の外を通る、100mを超える直線（測れていないか、別の場所に合っている。画面で確かめる）", L), ("== 走っている途中の、40mを超える跳び", skip)): print(f"{t} {len(X)}", *([f for _, f in sorted(X, reverse=True)[:a.top]] or ["なし"]), sep="\n  ")


def gauge(B, c, a):
    from concurrent.futures import ProcessPoolExecutor; import signs; g = spec(B)
    if a.rides:
        with ProcessPoolExecutor(2) as ex: print(*ex.map(signs.rides, [(B, c, k) for k in a.rides]), sep="\n")
        return
    with ProcessPoolExecutor(2) as ex: print(*filter(None, ex.map(signs.gauge1, [(B, c, k) for k in g["S"] if k not in g.get("SEC", ())])), sep="\n")
    print("2コマ（5〜10秒）だけの所は、大きな地図・持ち物・設定の画面を開いていることが多い。計器が配信の飾りで隠れる人もいる。長い所から、pair で絵を見て直す")


def bells(B, c, a):
    from concurrent.futures import ProcessPoolExecutor; import signs; g = spec(B)
    with ProcessPoolExecutor(2) as ex: E, R = signs.bells(dict(ex.map(signs.red, [(B, c, k) for k in g["S"] if k not in g.get("SEC", ())])), g["START"] - 60, g["END"] + 60)
    print("知らせ", *(f"{hms(s)}（{d:.0f}秒間）" for s, d in E))
    for k, (n, m, x, y) in R.items(): print(f"{k} {c['people'][k]['name']}  合わないコマ {n} → {m}  直す秒 {x:+.2f}〜{y:+.2f}", "← 時計を疑う" if min(abs(x), abs(y)) > 1.1 and x * y > 0 and n > m + 1 else "")
    print("コマは5秒おきなので、1秒より細かくは分からない。疑う人は、同じ知らせが出る瞬間を、配信を止めて0.5秒刻みで見る（measure.md「知らせで時計を合わせる」）")


def seemap(B, c, k, Q, cam, out):
    """画面の地図（上）と、Q [(時刻, x, y)] の位置・進む向きで描いた地図（下）を並べる。照合が読めないコマでも、高速道路や曲がり角の重なりは目で分かる"""
    import cv2, numpy as np
    from minimap import AX, BX, AY, BY, CAM, found
    A = cv2.imread(found(c)["atlas"]); w, h, cols, n = map(int, (B / f"cap/{k}-2.map.meta").read_text().split(",")[:4]); I = cv2.imread(str(B / f"cap/{k}-2.map.webp")); Q = np.array(Q, float); t0 = zero(B, c, k); R = []
    a, b, p, cx, cy = CAM[cam]; X, Y = np.meshgrid((np.arange(w) + 0.5) / w - cx, cy * h / w - (np.arange(h) + 0.5) / w); d = np.maximum(1 - p * Y, 0.05); r, u = a * X / d, b * Y / d; at = lambda t: [np.interp(t, Q[:, 0], Q[:, j]) for j in (1, 2)]; head = 0
    for i in range(max(0, math.ceil((Q[0, 0] - t0) / 5)), min(n, int((Q[-1, 0] - t0) / 5) + 1)):
        t = t0 + 5 * i; (x, y), (x2, y2) = at(t - 0.5), at(t + 1.5); x0, y0 = at(t); head = math.atan2(x2 - x, y2 - y) if math.dist((x, y), (x2, y2)) > 1 else head; gx, gy = x0 + r * math.cos(head) + u * math.sin(head), y0 - r * math.sin(head) + u * math.cos(head)
        q = I[i // cols * h:i // cols * h + h, i % cols * w:i % cols * w + w].copy(); m = cv2.remap(A, (AX * gx + BX - 0.5).astype(np.float32), (AY * gy + BY - 0.5).astype(np.float32), cv2.INTER_LINEAR); cv2.circle(m, (int(cx * w), int(cy * h)), 4, (0, 0, 255), -1)
        for z, l in ((q, hms(t)), (m, f"{x0:.0f},{y0:.0f} {math.degrees(head) % 360:.0f}")): cv2.putText(z, l, (4, 16), 0, 0.5, (0, 0, 255), 2)
        R.append(np.vstack([q, m]))
    if not R: raise SystemExit("この間のコマがありません")
    R += [np.zeros_like(R[0])] * (-len(R) % 6); f = B / f"cap/{out}.jpg"; cv2.imwrite(str(f), np.vstack([np.hstack(R[j:j + 6]) for j in range(0, len(R), 6)])); print(f)


def rows(B):  # tracks.js → {id: [[時刻, 動き, x, y] か [時刻, 動き, 相手の id]…]}
    import re
    X = (B.parent / "tracks.js").read_text(); N = json.loads(re.search(r"MODES\s*=\s*(\[.*?\])", X, re.S)[1].replace("'", '"'))
    return {k: [[q[0], N[q[1]], *q[5:7]] for q in json.loads(v)] for k, v in re.findall(r'^\s*"?(\w+)"?\s*:\s*(\[\[.*?\]\])', X, re.M | re.S)}


def where(D, k, t, n=0):  # 今の経路で、その時刻にいる所 (動き, x, y)。同乗なら、乗せている人の所
    L = D.get(k) or []; i = max((j for j, q in enumerate(L) if q[0] <= t), default=0); q = L[i] if L else None
    if not q or q[1] == "gap": return None
    if isinstance(q[2], str): return where(D, q[2], t, n + 1) if n < 4 else None
    r = L[i + 1] if i + 1 < len(L) and not isinstance(L[i + 1][2], str) and L[i + 1][1] == q[1] else q; f = min(1, max(0, (t - q[0]) / ((r[0] - q[0]) or 1))); return q[1], q[2] + (r[2] - q[2]) * f, q[3] + (r[3] - q[3]) * f


def track(q):
    """trace の1人ぶん"""
    import cv2, trace as tr
    from minimap import found
    B, c, D, k, a, s0, s1 = q; f = B / f"cap/{k}-2.map.meta"
    if not f.exists(): return k, None, ""
    M, z0 = tr.world(found(c)["atlas"], c.get("patch", "none")), zero(B, c, k); w, h, cols, n = map(int, f.read_text().split(",")[:4]); I = cv2.imread(str(f.with_suffix(".webp"))); G = J(B / f"measured/{k}.json")["P"]; S = []
    for i in range(max(0, math.ceil((s0 - z0) / 5)), min(n, int((s1 - z0) / 5) + 1)):
        v = where(D, k, z0 + 5 * i); cam = a.cam or ({"car": "C", "bike": "C", "boat": "C", "heli": "H"}.get(v[0]) if v else None)
        if cam and (v or a.box): S.append((i, cam, a.box or (v[1] - a.near, v[1] + a.near, v[2] - a.near, v[2] + a.near)))
    C = [tr.cand(M, I[i // cols * h:i // cols * h + h, i % cols * w:i % cols * w + w], cam, box, a.hide or c["people"][k].get("cover")) for i, cam, box in S]; t = [z0 + 5 * i for i, *_ in S]; R = tr.path(t, C, 75); Y = tr.sures(R, C, t, a.min); P, o, mv = {}, [], []
    for j, (i, cam, _) in enumerate(S):
        b = R.get(j); ok = j in Y; old = G.get(str(i)); d = math.dist(old[1:3], b[1:3]) if ok and old and old[0] >= 0.5 else None
        if ok: P[str(i)] = [round(b[0], 3), round(b[1], 1), round(b[2], 1), b[3], cam]
        if d is not None: mv.append(d)
        if a.v or d and d > 60: o.append(f"  {hms(t[j])} {'採る  ' if ok else '捨てる'} " + (f"{b[0]:.2f} ({b[1]:.0f},{b[2]:.0f}) {b[3]}°" if b else "—") + (f"  前の点 {old[4]}({old[1]:.0f},{old[2]:.0f}){old[0]:.2f} から {d:.0f}m" if d is not None else "") + ("  候補 " + " ".join(f"{x[0]:.2f}({x[1]:.0f},{x[2]:.0f})" for x in C[j][:3]) if a.v else ""))
    mv.sort(); return k, P, f"{k} {c['people'][k]['name']} {len(P)}/{len(S)}コマ" + (f"（新しく測れた {len(P) - len(mv)}、前の点とのずれ 中央値{mv[len(mv) // 2]:.0f}m 9割{mv[int(len(mv) * .9)]:.0f}m）" if mv else "") + "".join("\n" + x for x in o)


def trace(B, c, a):
    """車・ヘリの位置を測り直す。1コマごとに候補を出し、つながりで1本を選ぶ。--box が無ければ、今の経路のまわりだけを探す"""
    from concurrent.futures import ProcessPoolExecutor
    D, g = rows(B) if (B.parent / "tracks.js").exists() else {}, spec(B); zero(B, c, next(iter(c["people"]))); s0, s1 = (T(a.start), T(a.end)) if a.id else (g["START"], g["END"]); L = a.id or [k for k in D if (B / f"measured/{k}.json").exists() and k not in g.get("SEC", ())]
    with ProcessPoolExecutor(a.workers) as ex:
        for k, P, s in ex.map(track, [(B, c, D, k, a, s0, s1) for k in L]):
            if s: print(s, flush=True)
            if a.dry or not P: continue
            f = B / f"auto/{k}.redo.json"; R = J(f) if f.exists() else {"R": [], "P": {}}; R["P"].update({i: [max(0.5, v[0]), *v[1:]] for i, v in P.items()}); R["R"] += [[int(i), int(i) + 1] for i in P if [int(i), int(i) + 1] not in R["R"]]; f.write_text(json.dumps(R)); swap(B, k)


def see(B, c, a):
    import re
    X = (B.parent / "tracks.js").read_text()
    for k in a.id:  # 1人が1行（ id:[[…]], ）。同乗の行は位置が無いので飛ばす
        D = json.loads(re.search(rf'^\s*"?{re.escape(k)}"?\s*:\s*(\[\[.*?\]\])', X, re.M | re.S)[1]); seemap(B, c, k, [(q[0], q[5], q[6]) for q in D if len(q) > 6 and T(a.start) - 6 <= q[0] <= T(a.end) + 6], a.cam, f"see-{k}")


def pace(B, c, a):
    """地図が読めない車を、走った道（折れ線）の上で、画面の速度計どおりに進める"""
    import numpy as np
    L = np.array([list(map(float, q.split(","))) for q in a.pts.split()]); d = np.r_[0, np.cumsum(np.hypot(*np.diff(L, axis=0).T))]; V = sorted((T(t), float(v) / 3.6) for t, v in (q.split("=") for q in a.kmh)); t = np.arange(V[0][0], V[-1][0] + 0.01, 0.5); v = np.interp(t, *zip(*V)); D = np.r_[0, np.cumsum((v[1:] + v[:-1]) / 4)]
    print(f"道 {d[-1]:.0f}m ／ 速度計 {D[-1]:.0f}m（1割より違えば、道が違うか、止まっていた時間がある）"); K = [(D[0], 0.0)]
    for q in a.at or []:  # 画面で場所が分かった時刻。折れ線でいちばん近い所に合わせ、その間の速さをならす
        s, xy = q.split("="); x = np.array(list(map(float, xy.split(",")))); m = np.linspace(0, d[-1], int(d[-1]) + 1); P = np.c_[np.interp(m, d, L[:, 0]), np.interp(m, d, L[:, 1])]; j = np.hypot(*(P - x).T).argmin(); K.append((float(np.interp(T(s), t, D)), float(m[j])))
    K = sorted(K + [(D[-1], d[-1])]); E = np.interp(D, *zip(*K)); print("区間ごとの倍率", *(f"{(y2 - y1) / max(x2 - x1, 1e-6):.2f}" for (x1, y1), (x2, y2) in zip(K, K[1:])))
    Q = [(float(a), float(np.interp(e, d, L[:, 0])), float(np.interp(e, d, L[:, 1]))) for a, e in zip(t, E)]; n = max(1, round(a.step * 2)); print("fix=[" + ", ".join(f"('{hms(q[0])}{'.5' if q[0] % 1 else ''}', {q[1]:.0f}, {q[2]:.0f})" for q in Q[::n] + ([Q[-1]] if (len(Q) - 1) % n else [])) + "]"); seemap(B, c, a.id, Q, a.cam, f"see-{a.id}")


if __name__ == "__main__":  # trace の子プロセスが、ここを動かさないように
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="do", required=True)
    for n in ("line", "pair", "crop", "points", "fix", "clock", "redo", "redone", "mates", "holes", "stray", "gauge", "bells", "see", "pace", "trace", "ammo", "down"):
        q = s.add_parser(n); q.add_argument("scene")
        if n in ("pair", "crop", "points", "redo", "see", "ammo"): q.add_argument("start"); q.add_argument("end"); q.add_argument("id", nargs="+")
        if n == "line": q.add_argument("id", nargs="+"); q.add_argument("--every", type=int, default=2); q.add_argument("--cols", type=int, default=13); q.add_argument("--width", type=int, default=196)
        if n in ("pair", "crop"): q.add_argument("--every", type=int, default=1); q.add_argument("--zoom", type=float, default=1)
        if n == "crop": q.add_argument("--box", type=float, nargs=4, required=True)
        if n == "redo": q.add_argument("--box", type=float, nargs=4, required=True); q.add_argument("--cams", default="FHC"); q.add_argument("--vmax", type=float); q.add_argument("--hide", type=float, nargs="+"); q.add_argument("--min", type=float, default=0.55)
        if n == "trace":
            q.add_argument("start", nargs="?"); q.add_argument("end", nargs="?"); q.add_argument("id", nargs="*"); q.add_argument("--box", type=float, nargs=4); q.add_argument("--near", type=float, default=350); q.add_argument("--cam", choices="FHC"); q.add_argument("--hide", type=float, nargs="+")
            q.add_argument("--min", type=float, default=0.42); q.add_argument("--dry", action="store_true"); q.add_argument("-v", action="store_true"); q.add_argument("--workers", type=int, default=2)
        if n in ("see", "pace"): q.add_argument("--cam", default="C", choices="FHC")
        if n == "pace": q.add_argument("id"); q.add_argument("--pts", required=True); q.add_argument("--kmh", nargs="+", required=True); q.add_argument("--at", nargs="+"); q.add_argument("--step", type=float, default=2.5)
        if n == "down": q.add_argument("at"); q.add_argument("id", nargs="+"); q.add_argument("--before", type=int, default=6); q.add_argument("--after", type=int, default=1); q.add_argument("--width", type=int, default=480)
        if n == "gauge": q.add_argument("--rides", nargs="+", metavar="ID", help="この人たちがヘリに乗っていた時間を、計器の絵から出す")
        if n == "holes": q.add_argument("--gap", type=float, default=20)
        if n == "stray": q.add_argument("--top", type=int, default=15)
        if n == "mates": q.add_argument("start", nargs="?"); q.add_argument("end", nargs="?"); q.add_argument("--near", type=float, default=45)
        if n == "clock": q.add_argument("--also", nargs=4, action="append", default=[])
    a = p.parse_args(); B = Path(a.scene) / "build"
    if a.do == "stray": stray(B, a); raise SystemExit
    c = J(B / "auto.json")
    {"line": lambda: line(B, c, a), "pair": lambda: sheet(B, c, a, (0, 0, 1, 1), "pair"), "crop": lambda: sheet(B, c, a, a.box, "crop"), "points": lambda: points(B, c, a), "fix": lambda: fix(B, c, a), "clock": lambda: clock(B, c, a), "mates": lambda: mates(B, c, a), "redo": lambda: redo(B, c, a), "holes": lambda: holes(B, c, a), "gauge": lambda: gauge(B, c, a), "bells": lambda: bells(B, c, a), "see": lambda: see(B, c, a), "trace": lambda: trace(B, c, a), "pace": lambda: pace(B, c, a), "ammo": lambda: ammo(B, c, a), "down": lambda: down(B, c, a), "redone": lambda: [print(f.name[:-10], swap(B, f.name[:-10])) for f in sorted((B / "auto").glob("*.redo.json"))]}[a.do]()
