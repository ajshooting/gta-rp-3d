# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "matplotlib>=3.8", "pillow>=10"]
# ///
"""測ったままの点と、つないだ経路を、3Dの座標軸に描く（README やお知らせ用の1枚絵）。

  uv run flight.py <場面のフォルダ> <出力.webp か .png> --who s0516:#f59cc4,s0468:#7cc8f0
      [--view 60,24] [--up 4] [--rows s0516@2:00:29x8] [--mark "x,y,名前[,l]; …"] [--box x0,y0,x1,y1] [--size 1660x940]

  点   … build/measured/<id>.json の位置と、<id>.alt.json の高度計の読み。両方そろったコマだけ（補った点は混ぜない）
  線   … tracks.js の経路（ビューアと同じ物）。床の灰色は、その影
  --rows … 点の生の値を、表にして左上に並べる。その点には白い輪が付く
  --view … 見る向き（0〜90。0は南から、90は東から）と、見下ろす角度
ヘリに乗っている間だけを描く。地図の画像は使わない。
"""
import argparse, json, pathlib, re
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

BG, INK, SUB, GRID, WALL, SHADE = "#0b0b0b", "#efefef", "#a3a3a3", "#333333", "#1f1f1f", "#5a5a5a"


def hms(t):
    return f"{int(t // 3600) % 24}:{int(t // 60 % 60):02d}:{int(t % 60):02d}"


def sec(s):
    h, m, x = map(float, s.split(":"))
    return h * 3600 + m * 60 + x


def tracks(d):
    s = (d / "tracks.js").read_text(encoding="utf-8")
    modes = json.loads(re.search(r"MODES=(\[.*?\]);", s).group(1))
    return modes, {m[1]: json.loads(m[2]) for m in re.finditer(r"^\s*\"?([\w.-]+)\"?\s*:\s*(\[\[.*\]\]),?\s*$", s, re.M)}


def smooth(K, dt=0.5):
    """[秒, x, y, z] の列を、点を通るなめらかな線にする（ビューアの見え方に合わせる）"""
    t, P = K[:, 0], K[:, 1:]
    keep = np.r_[True, np.diff(t) > 1e-6]
    t, P = t[keep], P[keep]
    if len(t) < 3:
        return np.c_[t, P]
    v = np.gradient(P, t, axis=0)
    q = np.unique(np.r_[np.arange(t[0], t[-1], dt), t])
    i = np.clip(np.searchsorted(t, q, "right") - 1, 0, len(t) - 2)
    h = (t[i + 1] - t[i])[:, None]
    u = (q - t[i])[:, None] / h
    return np.c_[q, (2*u**3 - 3*u**2 + 1)*P[i] + (u**3 - 2*u**2 + u)*h*v[i] + (3*u**2 - 2*u**3)*P[i + 1] + (u**3 - u**2)*h*v[i + 1]]


def heli(d, ids):
    modes, T = tracks(d)
    data = (d / "data.js").read_text(encoding="utf-8")
    out = {}
    for n in ids:
        seg, cur = [], []
        for k in T[n] + [[0, -1]]:
            if len(k) >= 8 and modes[k[1]] == "heli":
                cur.append([k[0], *k[5:8]])
                continue
            if len(cur) > 3:
                seg.append(np.array(cur, float))
            cur = []
        m = d / "build/measured"
        p, a = json.loads((m / f"{n}.json").read_text()), json.loads((m / f"{n}.alt.json").read_text())
        alt = {round((a["t0"] + a["step"] * int(i)) * 2): z for i, z in a["alt"].items()}
        raw = []
        for i, v in sorted(p["P"].items(), key=lambda x: int(x[0])):
            t = p["t0"] + p["step"] * int(i)
            z = alt.get(round(t * 2))
            if z is not None and any(s[0, 0] <= t <= s[-1, 0] for s in seg):
                raw.append([t, v[1], v[2], z, v[3], v[0]])  # 時刻 x y 高度 向き 一致度
        name, team = re.search(rf"A\('{n}',\s*'([^']*)',\s*'(\w+)'", data).groups()
        team = re.search(rf"\['{team}',\s*'([^']*)'", data)
        out[n] = dict(name=name, team=team[1] if team else "", seg=[smooth(s) for s in seg], raw=np.array(raw))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=pathlib.Path)
    ap.add_argument("out", type=pathlib.Path)
    ap.add_argument("--who", required=True)
    ap.add_argument("--view", default="60,24")
    ap.add_argument("--up", type=float, default=4)
    ap.add_argument("--rows")
    ap.add_argument("--mark", default="")
    ap.add_argument("--box")
    ap.add_argument("--size", default="1660x940")
    ap.add_argument("--pan", default="0,0,1", help="図の位置（右へ・上へ、画面の幅に対する割合）と大きさ")
    o = ap.parse_args()
    who = dict(w.split(":") for w in o.who.split(","))
    H = heli(o.scene, who)
    W, Hh = map(int, o.size.split("x"))
    have = {f.name for f in fm.fontManager.ttflist}
    plt.rcParams["font.family"] = [f for f in ("Hiragino Sans", "BIZ UDPGothic", "Yu Gothic", "Noto Sans CJK JP") if f in have] or ["sans-serif"]
    num = next((f for f in ("DIN Alternate", "Bahnschrift", "DejaVu Sans") if f in have), None)
    mono = next((f for f in ("Menlo", "Consolas", "DejaVu Sans Mono") if f in have), None)

    P = np.vstack([s[:, 1:] for h in H.values() for s in h["seg"]])
    if o.box:
        x0, y0, x1, y1 = map(float, o.box.split(","))
    else:
        (x0, y0), (x1, y1) = np.floor(P[:, :2].min(0) / 500) * 500, np.ceil(P[:, :2].max(0) / 500) * 500
    top = np.ceil(P[:, 2].max() / 100) * 100
    az, el = [float(v) for v in o.view.split(",")]
    if not 0 < az < 90:
        ap.error("--view の向きは 0〜90 の間（南東から見る。床と壁の目盛りを、この向きに合わせて置いている）")
    az, el = np.radians([az, el])
    c, far = ((x0 + x1) / 2, (y0 + y1) / 2), max(x1 - x0, y1 - y0) * 2.6

    def pj(p):
        p = np.atleast_2d(np.asarray(p, float))
        x, y, z = p[:, 0] - c[0], p[:, 1] - c[1], (p[:, 2] - top / 2) * o.up
        u, v = x * np.cos(az) + y * np.sin(az), -x * np.sin(az) + y * np.cos(az)
        w = v * np.cos(el) - z * np.sin(el) + far
        return np.c_[u / w, (z * np.cos(el) + v * np.sin(el)) / w] * far, w

    dpi = 200
    k = dpi / 72  # 1pt が何画素か。大きさは「画面での画素（2倍の絵の半分）」で書く
    px = lambda v: v * 2 / k
    fig = plt.figure(figsize=(W / dpi, Hh / dpi), dpi=dpi, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ln = lambda p, **a: ax.plot(*pj(p)[0].T, solid_capstyle="round", **a)
    tx = lambda p, s, dx=0, dy=0, **a: ax.annotate(s, pj(p)[0][0], xytext=(px(dx), px(dy)), textcoords="offset points", annotation_clip=False, **a)

    # 箱：床の目盛り500m、奥の壁の目盛り100m。左上は、名前と表のために空けておく
    for x in np.arange(x0, x1 + 1, 500):
        ln([[x, y0, 0], [x, y1, 0]], c=GRID, lw=px(.6))
    for y in np.arange(y0, y1 + 1, 500):
        ln([[x0, y, 0], [x1, y, 0]], c=GRID, lw=px(.6))
    for z in np.arange(100, top + 1, 100):
        ln([[x0, y1, z], [x1, y1, z]], c=WALL, lw=px(.8))
    ln([[x0, y1, 0], [x0, y1, top]], c=GRID, lw=px(.8))
    ln([[x0, y0, 0], [x1, y0, 0], [x1, y1, 0]], c="#6b6b6b", lw=px(.9))
    ln([[x1, y1, 0], [x1, y1, top]], c="#6b6b6b", lw=px(.9))
    f = dict(color=SUB, fontsize=px(11), fontfamily=num, ha="center", va="center")
    g = (x1 - x0) * .03
    for x in np.arange(np.ceil(x0 / 1000) * 1000, x1 + 1, 1000):
        ln([[x, y0, 0], [x, y0 - g, 0]], c="#6b6b6b", lw=px(.9)); tx([x, y0 - g * 3, 0], f"{x:.0f}".replace("-", "−"), **f)
    for y in np.arange(np.ceil(y0 / 1000) * 1000, y1 - 1, 1000):
        ln([[x1, y, 0], [x1 + g, y, 0]], c="#6b6b6b", lw=px(.9)); tx([x1 + g * 3, y, 0], f"{y:.0f}".replace("-", "−"), **f)
    for z in np.arange(0, top + 1, 100):
        tx([x1, y1, z], f"{z:.0f}", dx=8, **{**f, "ha": "left"})
    q = lambda a, b: np.degrees(np.arctan2(*(pj([b])[0][0] - pj([a])[0][0])[::-1]))
    f2 = dict(color=SUB, fontsize=px(11), ha="center", va="center", rotation_mode="anchor")
    tx([(x0 + x1) / 2, y0 - g * 6.5, 0], "東西 x（m）", rotation=q([x0, y0, 0], [x1, y0, 0]), **f2)
    tx([x1 + g * 7, (y0 + y1) / 2, 0], "南北 y（m）", rotation=q([x1, y0, 0], [x1, y1, 0]), **f2)
    tx([x1, y1, top], "高度 z（m）", dy=18, **f2)

    for h in H.values():
        for s in h["seg"]:
            ln(np.c_[s[:, 1:3], np.zeros(len(s))], c=SHADE, lw=px(.7), alpha=.55)
    # 点から床への柱 → 線 → 点。線は奥から順に、地の色のふちを付けて重ねる
    from matplotlib.collections import LineCollection
    for n, h in H.items():
        r = h["raw"]
        ax.add_collection(LineCollection(np.stack([pj(r[:, 1:4])[0], pj(np.c_[r[:, 1:3], np.zeros(len(r))])[0]], 1), colors=who[n], lw=px(.45), alpha=.28))
    S, C, D = [], [], []
    for n, h in H.items():
        for s in h["seg"]:
            q2, w = pj(s[:, 1:])
            for i in range(0, len(q2) - 1, 6):
                S.append(q2[i:i + 7]); C.append(who[n]); D.append(w[i:i + 7].mean())
    zo = np.argsort(D)[::-1]
    for a, i in enumerate(zo):
        near = 1.15 - .45 * (D[i] - min(D)) / np.ptp(D)
        ax.plot(*S[i].T, c=BG, lw=px(3.4) * near, zorder=3 + a * 1e-4, solid_capstyle="butt")
        ax.plot(*S[i].T, c=C[i], lw=px(1.3) * near, zorder=3 + a * 1e-4 + 5e-5, solid_capstyle="round")
    for n, h in H.items():
        ax.scatter(*pj(h["raw"][:, 1:4])[0].T, s=px(3.1) ** 2, c=who[n], lw=px(.7), edgecolors=BG, zorder=5)

    for m in filter(None, (v.strip() for v in o.mark.split(";"))):
        x, y, z, s, dx, dy, *a = [v.strip() for v in m.split(",")]
        p = [float(x), float(y), float(z)]
        ax.scatter(*pj(p)[0].T, s=px(5) ** 2, facecolors=BG, edgecolors=INK, lw=px(1), zorder=7)
        tx(p, s, dx=float(dx), dy=float(dy), color=INK, fontsize=px(11.5), ha=a[0] if a else "left", va="center", zorder=8, bbox=dict(fc=BG, ec="none", pad=px(2)),
           arrowprops=dict(arrowstyle="-", color="#7a7a7a", lw=px(.7), shrinkA=2, shrinkB=px(3)))

    mx, my, sc = map(float, o.pan.split(","))
    b = pj([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (0, top)])[0]
    wd = np.ptp(b[:, 0]) * 1.16 / sc
    m = (b.max(0) + b.min(0)) / 2 - np.array([mx, my]) * wd
    ax.set_xlim(m[0] - wd / 2, m[0] + wd / 2); ax.set_ylim(m[1] - wd * Hh / W / 2, m[1] + wd * Hh / W / 2)

    # 見出し：だれの色か、点と線の意味
    T = lambda x, y, s, **a: fig.text(x * 2 / W, 1 - y * 2 / Hh, s, **{**dict(color=INK, fontsize=px(12), va="center"), **a})
    L = lambda xs, y, **a: fig.add_artist(plt.Line2D([v * 2 / W for v in xs], [1 - y * 2 / Hh] * len(xs), **a))
    y = 26
    for n, h in H.items():
        L([24, 44], y, c=who[n], lw=px(1.6)); L([34], y, c=who[n], marker="o", ms=px(4.4), mec=BG, mew=px(.8))
        T(52, y, h["name"]); T(144, y, h["team"], color=SUB); T(272, y, f"{len(h['raw'])}点", color=SUB, ha="right"); y += 19
    if o.rows:
        n, rest = o.rows.split("@"); t, cnt = rest.split("x")
        r = H[n]["raw"]; i = np.abs(r[:, 0] - sec(t)).argmin(); r = r[i:i + int(cnt)]
        ax.scatter(*pj(r[:, 1:4])[0].T, s=px(7) ** 2, facecolors="none", edgecolors=INK, lw=px(.9), zorder=6)
        y += 20
        L([34], y, c="none", marker="o", ms=px(8), mec=INK, mew=px(.9)); T(52, y, f"{H[n]['name']}の{len(r)}点")
        y += 23; cols = (24, 128, 188, 232, 272, 322)
        for x, s in zip(cols, ("時刻", "x", "y", "高度", "向き", "一致度")):
            T(x, y, s, color=SUB, fontsize=px(10.5), ha="left" if x == 24 else "right")
        L([24, 322], y + 10, c="#4a4a4a", lw=px(.7)); y += 21
        for v in r:
            for x, s in zip(cols, (hms(v[0]), f"{v[1]:.1f}", f"{v[2]:.1f}", f"{v[3]:.1f}", f"{v[4]:.0f}°", f"{v[5]:.2f}")):
                T(x, y, s, fontfamily=mono, fontsize=px(10.5), ha="left" if x == 24 else "right")
            y += 16
    fig.canvas.draw()
    from PIL import Image
    im = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[..., :3])
    im.save(o.out, **(dict(quality=88, method=6) if o.out.suffix == ".webp" else {}))
    print(o.out, im.size, f"{o.out.stat().st_size / 1000:.0f}KB", {h["name"]: len(h["raw"]) for h in H.values()}, "高さの強調", f"{o.up:g}倍")


if __name__ == "__main__":
    main()
