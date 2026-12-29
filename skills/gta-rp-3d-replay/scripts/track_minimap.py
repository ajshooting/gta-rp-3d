# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9"]
# ///
"""ミニマップのシート画像 → 座標の列（JSON）。

例: uv run track_minimap.py --atlas atlas.webp --sheet a1.png a2.png --cell 100x72 --cols 12 --rows 12 \
      --n 277 --t0 1020 --step 5 --cams FH --out out/alice.json
怪しい区間だけ範囲を絞って測り直す: --range 168 228 --box -2620 -2050 -1150 -600 --vmax 8 --dense
"""
import argparse, json, math, multiprocessing as mp, os, time

for _k in ("OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_k, "1")  # 並列にするとき、これが無いとMacが重くなる
import numpy as np  # noqa: E402
import minimap  # noqa: E402
from win import HOW  # noqa: E402

from minimap import AREA, PATCHES, RADIUS, VMAX, World, cells, coarse, hide, refine, viterbi  # noqa: E402

G = {}


def load(g, style):  # 子が最初に1回呼ぶ。fork なら同じ物をさし直すだけ、spawn（Windows）なら地図と画像を受け取る
    G.update(g); minimap.STYLE = style


def one(c, cam, cd):
    s, p = refine(G["W"], c, cam, cd, it=12)
    return [round(float(s), 3)] + [round(float(v), 1) for v in p] + [cam]


def peaks(cd, low, gap, k):
    pk = []
    for q in cd:
        if q[0] < low:
            break
        if all(math.hypot(q[1] - p[1], q[2] - p[2]) > gap for p in pk):
            pk.append(q)
    return pk[:k]


def anchor(a):
    """とびとびのコマで全域を探し、見つかった所から前後のコマへ伸ばす"""
    cam, g = a
    CS, ST, out = G["CS"], G["ST"], []
    if CS[g] is None:
        return out
    for q in peaks(coarse(G["W"], CS[g], cam, *G["box"], 48, 15, 14, 170), 0.5, 130, 3):
        r = one(CS[g], cam, [q])
        if r[0] < 0.5:
            continue
        out.append((g, r))
        if r[0] < 0.62:
            continue
        for sg in (1, -1):
            p = r
            for j in range(1, ST):
                i = g + sg * j
                if not G["i0"] <= i < G["i1"] or CS[i] is None:
                    break
                rd = RADIUS[cam] * max(1, G["step"] / 5)
                e = coarse(G["W"], CS[i], cam, p[1] - rd, p[1] + rd, p[2] - rd, p[2] + rd, 40 if cam != "F" else 22, 15, 4, 150)
                if not e or e[0][0] < 0.4:
                    break
                p = one(CS[i], cam, e[:2])
                if p[0] < 0.5:
                    break
                out.append((i, p))
    return out


def dense(a):
    """全コマを、絞った範囲で1つずつ探す"""
    cam, i = a
    c, b = G["CS"][i], G["box"]
    if c is None:
        return []
    out = [one(c, cam, [q]) for q in peaks(coarse(G["W"], c, cam, *b, 30, 10, 10, 320), 0.3, 70, 4)]
    return [(i, r) for r in out if b[0] - 60 < r[1] < b[1] + 60 and b[2] - 60 < r[2] < b[3] + 60]


def warn_jumps(P, step, t0, vmax):
    """あり得ない速さの移動＝どちらか片側が、似た形の別の場所に合っている"""
    I = list(P)
    for i, j in zip(I, I[1:]):
        p, q = P[i], P[j]
        d, lim = math.hypot(p[1] - q[1], p[2] - q[2]), (vmax or max(VMAX[p[4]], VMAX[q[4]])) * step * (j - i)
        if d > lim * 1.5 + 60:
            s = t0 + step * i
            print(f"  !! コマ{i}→{j}（{int(s // 3600)}:{int(s % 3600 // 60):02d}:{int(s % 60):02d}〜）で {d:.0f}m 移動。瞬間移動でなければ、どちらかが別の場所。--range と --box で測り直す")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--sheet", nargs="+", required=True)
    ap.add_argument("--cell", default="100x72", help="1コマの幅x高さ（小数も可）")
    ap.add_argument("--cols", type=int, default=12)
    ap.add_argument("--rows", type=int, default=12, help="シート1枚の行数")
    ap.add_argument("--n", type=int, required=True, help="コマ数")
    ap.add_argument("--skip", type=int, default=0, help="シートの先頭のコマの番号")
    ap.add_argument("--sub", type=float, nargs=4, help="コマの中の切り直し x y w h")
    ap.add_argument("--hide", type=float, nargs="+", help="アバターなどで隠れている所 x0 y0 x1 y1（枠に対する割合。2か所以上は続けて書く）")
    ap.add_argument("--t0", type=float, required=True, help="コマ0の時刻（秒）")
    ap.add_argument("--step", type=float, default=5)
    ap.add_argument("--cams", default="FHC", help="F=徒歩 H=ヘリ C=車・ボート")
    ap.add_argument("--area", type=float, nargs=4, default=AREA, help="地図の範囲 x0 x1 y0 y1")
    ap.add_argument("--box", type=float, nargs=4, help="探す範囲 x0 x1 y0 y1（既定は area の内側400m）")
    ap.add_argument("--patch", default="none", choices=PATCHES)
    ap.add_argument("--range", type=int, nargs=2)
    ap.add_argument("--dense", action="store_true")
    ap.add_argument("--vmax", type=float)
    ap.add_argument("--style", default="auto", choices=("auto", "city", "color"), help="auto=徒歩は濃淡・乗り物は色で合わせる（ふつうはこれ）")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    minimap.STYLE = a.style
    w, h = (float(v) for v in a.cell.split("x"))
    i0, i1 = a.range or (0, a.n)
    x0, x1, y0, y1 = a.area
    G.update(W=World(a.atlas, a.area, a.patch), CS=cells(a.sheet, a.cols, w, h, a.rows, a.n, a.skip, a.sub), ST=5, i0=i0, i1=i1, step=a.step,
             box=a.box or (x0 + 400, x1 - 400, y0 + 400, y1 - 400))
    hide(G["CS"], a.hide)
    t, C = time.time(), {}
    jobs = [(c, i) for i in range(i0, i1) for c in a.cams] if a.dense else [(c, i) for i in range(i0 + min(2, i1 - i0 - 1), i1, 5) for c in a.cams]
    with mp.get_context(HOW).Pool(a.workers, load, (G, a.style)) as ex:
        for o in ex.imap_unordered(dense if a.dense else anchor, jobs):
            for i, r in o:
                L = C.setdefault(i, [])
                if all(r[4] != q[4] or math.hypot(r[1] - q[1], r[2] - q[2]) > 12 for q in L):
                    L.append(r)
    P = viterbi(C, a.step, {c: a.vmax for c in a.cams} if a.vmax else None)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump({"t0": a.t0, "step": a.step, "P": P}, open(a.out, "w"))
    sc = [r[0] for r in P.values()]
    print(f"{a.out}: {len(P)}/{i1 - i0} コマ, 一致度の中央値 {np.median(sc) if sc else 0:.2f}, {time.time() - t:.0f}秒")
    warn_jumps(P, a.step, a.t0, a.vmax)
    for i in list(P)[:: max(1, len(P) // 24)]:
        r, s = P[i], a.t0 + a.step * i
        print(f"  {i:4d} {int(s // 3600)}:{int(s % 3600 // 60):02d}:{int(s % 60):02d} {r[4]} 一致{r[0]:.2f} x{r[1]:8.0f} y{r[2]:8.0f} 向き{r[3] % 360:4.0f}")


if __name__ == "__main__":
    main()
