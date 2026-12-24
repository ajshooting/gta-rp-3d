# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "pyobjc-framework-Vision>=10", "pyobjc-framework-Quartz>=10"]
# ///
"""ミニマップに書かれた「番地」の数字を読んで、位置と向きを測る。模様の照合（track_*.py）とは別の手がかりなので、検算と、測れなかったコマの補いに使う。

例: uv run postal.py --postals postals.json --sheet cap/alice_big.webp --t0 600 --step 5 --atlas atlas.webp --check measured/alice.json --out out/alice.postal.json
シートは、枠の横を 320px 以上で切り出す（100px では、ほとんど読めない）。横に .meta（幅,高さ,列,コマ数）を置く。一部のコマだけのシートは --index で元の番号を渡す。
番地の表は DevBlocky/nearest-postal（MIT）の new-postals.json など。サーバーによって番地の付け方が違うので、先に1コマ見て、数字が表と合うかを確かめる。
番号は3つ以上そろったときだけ使う（2つだと、読み違いで何百mも外れることがある）。番地だけの精度は10m前後。--atlas を付けると、そこから近くだけを模様で合わせ直して数mにする。
文字の読み取りは macOS に入っている Vision を使う（macOS 専用。ダウンロードは無い）。--merge で、測れていないコマだけを埋めたファイルも書く。"""
import argparse, itertools, json, math, multiprocessing as mp, os, re, sys, time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from minimap import CAM, cells, hide

G = {}


def read_text(im, small=0.02, lang=("en-US",), box=False):
    """文字を読む → [(文字, 中心x, 中心y)]。box=True なら [(文字, 左, 上, 右, 下)]"""
    import Vision
    from Foundation import NSData
    b = cv2.imencode(".png", im)[1].tobytes(); r = Vision.VNRecognizeTextRequest.alloc().init(); r.setRecognitionLevel_(0); r.setUsesLanguageCorrection_(False); r.setRecognitionLanguages_(list(lang)); r.setMinimumTextHeight_(small)
    Vision.VNImageRequestHandler.alloc().initWithData_options_(NSData.dataWithBytes_length_(b, len(b)), None).performRequests_error_([r], None); H, W = im.shape[:2]
    if box: return [(q.topCandidates_(1)[0].string(), (b := q.boundingBox()).origin.x * W, (1 - b.origin.y - b.size.height) * H, (b.origin.x + b.size.width) * W, (1 - b.origin.y) * H) for q in r.results() or []]
    return [(q.topCandidates_(1)[0].string(), (q.boundingBox().origin.x + q.boundingBox().size.width / 2) * W, (1 - q.boundingBox().origin.y - q.boundingBox().size.height / 2) * H) for q in r.results() or []]


def flat(c, cam, hd, R=200, mpp=0.6):
    """コマを「北が上の平らな地図」に直す"""
    A, B, k, cx, cy = CAM[cam]; h, w = c.shape[:2]; n = int(2 * R / mpp); X, Y = np.meshgrid((np.arange(n) + 0.5) * mpp - R, R - (np.arange(n) + 0.5) * mpp); a = math.radians(hd)
    r, f = X * math.cos(a) - Y * math.sin(a), X * math.sin(a) + Y * math.cos(a); d = B + k * f; v = f / np.where(d > 1e-3, d, 1); ok = d > 1e-3
    return cv2.remap(c, np.where(ok, (cx + r * (1 - k * v) / A) * w - 0.5, -9).astype(np.float32), np.where(ok, cy * h - v * w - 0.5, -9).astype(np.float32), cv2.INTER_CUBIC, borderValue=(150, 150, 150))


HELI = (300, 0.6, 0.012)  # ヘリの見え方は広くて字が小さい：読む範囲(m)、1マスのm、読む字のいちばん小さい高さ


def codes(c, cam, hd, R=200, mpp=0.6):
    """平らに直した地図を読む → [(番地, 東へ何m, 北へ何m)]（自分の矢印から）"""
    if cam == "H": R, mpp, _ = HELI
    return [(q, x * mpp - R, R - y * mpp) for s, x, y in read_text(flat(c, cam, hd, R, mpp), HELI[2] if cam == "H" else 0.02) for q in re.findall(r"(?<!\d)\d{5}(?!\d)|\d{4}", s.replace(" ", ""))]


def fit(q):
    """読めた番地 → いちばん多くの番地が合う (位置, 向きの直し, 使った番地, ずれm)。縮尺や向きが合わない組は、読み違いとして捨てる"""
    P = G["post"]; q = [z for z in {z[0]: z for z in q}.values() if z[0] in P]; best = None
    for a, b in itertools.combinations(q, 2):
        A, B, p, r = np.array(P[a[0]]), np.array(P[b[0]]), np.array(a[1:]), np.array(b[1:]); L, l = np.linalg.norm(B - A), np.linalg.norm(r - p)
        if l < 25 or abs(L - l) > max(18, 0.15 * l): continue
        d = math.atan2(*(B - A)[::-1]) - math.atan2(*(r - p)[::-1]); d = (d + math.pi) % (2 * math.pi) - math.pi
        if abs(d) > 0.6: continue
        M = np.array([[math.cos(d), -math.sin(d)], [math.sin(d), math.cos(d)]]); t = (A + B) / 2 - M @ ((p + r) / 2); e = {z[0]: float(np.linalg.norm(M @ np.array(z[1:]) + t - P[z[0]])) for z in q}; e = {k: v for k, v in e.items() if v < 20}; s = float(np.median(list(e.values()))) if e else 99
        if best is None or (len(e), -s) > (len(best[2]), -best[3]): best = (t, math.degrees(d), sorted(e), s)
    return best


def start(a):
    G["post"] = {str(p["code"]): (p["x"], p["y"]) for p in json.load(open(a.postals))}; w, h, cols, n = map(int, open(os.path.splitext(a.sheet)[0] + ".meta").read().split(",")); G["CS"] = cells([a.sheet], cols, w, h, 9999, n); hide(G["CS"], a.hide); G["cams"], G["last"] = a.cams, None
    Q = json.load(open(a.check))["P"] if a.check else {}; G["hint"] = {k: Q[str(i)] for k, i in enumerate(index(a, n)) if str(i) in Q}


def index(a, n):
    return [int(v) for v in a.index.split(",")] if a.index else list(range(n))


def one(n):
    c = G["CS"][n]
    if c is None: return n, None
    c = np.clip(cv2.resize(c, (640, round(640 * c.shape[0] / c.shape[1])), interpolation=cv2.INTER_CUBIC), 0, 255).astype(np.uint8); best = None; J = [(h, m) for h in sorted(range(0, 360, 30), key=lambda h: h % 90) for m in G["cams"]]; seen = 0
    if q := G["hint"].get(n):  # 検算するコマは、模様で測った向きで先に読む。番地3つ以上が同じ所を指せば、そこで終わる（速い）
        f = fit(codes(c, q[4], q[3]))
        if f and len(f[2]) >= 3 and math.dist(f[0], q[1:3]) < 40: return n, dict(xy=[round(float(v), 1) for v in f[0]], hd=round((q[3] - f[1]) % 360, 1), codes=f[2], err=round(f[3], 1), cam=q[4])
    cams = sorted(G["cams"], key=lambda m: bool(G["last"]) and m != G["last"][1]); J = [(h, m) for g in (0, 30, 60) for m in cams for h in range(g, 360, 90)]
    if G["last"]: J = [G["last"]] + J  # 前のコマの向きから試す。枠の種類（車・徒歩・ヘリ）も、前のコマと同じ物から
    for j, (h, m) in enumerate(J):
        if j == 4 * len(cams) + bool(G["last"]) and not seen: break  # 4つの向きで1つも読めないコマは、あきらめる（山や海の上には番地が無い）
        f = codes(c, m, h); seen += sum(z[0] in G["post"] for z in f); f = fit(f)
        if f and (best is None or (len(f[2]), -f[3]) > (len(best[2]), -best[3])): best = (f[0], (h - f[1]) % 360, f[2], f[3], m)
        if best and (len(best[2]) >= 4 or len(best[2]) == 3 and best[3] < 6): break  # 3つがきれいにそろえば、残りの向きは読まない
    if not best or len(best[2]) < 3: return n, None
    G["last"] = (round(best[1]), best[4]); return n, dict(xy=[round(float(v), 1) for v in best[0]], hd=round(best[1], 1), codes=best[2], err=round(best[3], 1), cam=best[4])


def refine(a, R):
    """番地の近くだけを模様で合わせ直す。位置も向きも番地と合うときだけ使う。地図は1つだけ読んで、全員で使い回す（メモリを食わない）"""
    import track_guided as tg
    from minimap import World
    start(a); tg.G["W"] = World(a.atlas, tuple(a.area), a.patch); tg.G["CS"] = [None if c is None else cv2.resize(c, (100, round(100 * c.shape[0] / c.shape[1])), interpolation=cv2.INTER_AREA) for c in G["CS"]]; G["CS"] = None
    with mp.get_context("fork").Pool(a.workers) as ex:
        for n, L in ex.imap_unordered(tg.look, [(n, a.cams, *o["xy"], 60, 1) for n, o in R.items()], 4):
            o = R[n]; near = [q for q in L if math.dist(q[1:3], o["xy"]) < 25 and abs((q[3] - o["hd"] + 180) % 360 - 180) < 8]
            if near: o["fine"] = max(near)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("postals", "sheet", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--t0", type=float, default=0); ap.add_argument("--step", type=float, default=5); ap.add_argument("--index", help="シートの各コマの元の番号（カンマ区切り）"); ap.add_argument("--cams", default="CF"); ap.add_argument("--hide", type=float, nargs="+", help="隠れている所 x0 y0 x1 y1（枠に対する割合）")
    ap.add_argument("--atlas"); ap.add_argument("--area", type=float, nargs=4, default=(-2700, 1700, -3000, 1000)); ap.add_argument("--patch", default="none"); ap.add_argument("--check", help="track_*.py の結果と比べる"); ap.add_argument("--merge", help="--check のファイルの、測れていないコマだけを埋めた物を書く"); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
    n = int(open(os.path.splitext(a.sheet)[0] + ".meta").read().split(",")[3]); I = index(a, n); t = time.time()
    with mp.get_context("spawn").Pool(a.workers, start, (a,)) as ex: R = {k: o for k, o in ex.imap_unordered(one, range(n), 4) if o}
    if a.atlas: refine(a, R)
    R = {I[k]: o for k, o in R.items()}
    P = {str(i): (o.get("fine") and [max(0.5, o["fine"][0]), *o["fine"][1:]]) or [0.5, *o["xy"], o["hd"], o["cam"]] for i, o in sorted(R.items())}; json.dump(dict(t0=a.t0, step=a.step, P=P, postal={str(k): v for k, v in sorted(R.items())}), open(a.out, "w"), ensure_ascii=False)
    print(f"番地で測れた {len(R)}/{n} コマ、模様でも同じ所になった {sum('fine' in o for o in R.values())}  {time.time() - t:.0f}秒")
    if not a.check: return
    D = json.load(open(a.check)); Q = D["P"]; both = [i for i in I if str(i) in Q and i in R]; d = {i: math.dist(Q[str(i)][1:3], P[str(i)][1:3]) for i in both}; good = [v for v in d.values() if v < 40]; none = [i for i in I if str(i) not in Q]
    print(f"もう測れていた {sum(str(i) in Q for i in I)} コマ中 {len(both)} を検算: 40m以内 {len(good)}（中央値 {np.median(good) if good else 0:.1f}m） / 測れていなかった {len(none)} コマ中 {sum(i in R for i in none)} が測れた")
    for i in both:
        if d[i] >= 40: print("  食い違い: コマ", i, "模様", Q[str(i)], "番地", R[i]["xy"], R[i]["hd"], R[i]["codes"])
    if a.merge: Q.update({str(i): P[str(i)] for i in none if i in R}); D["P"] = {k: Q[k] for k in sorted(Q, key=int)}; json.dump(D, open(a.merge, "w"))


if __name__ == "__main__":
    main()
