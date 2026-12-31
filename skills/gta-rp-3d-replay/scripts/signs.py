"""画面の合図で、手で書いた動きと時計を点検する（look.py gauge・bells の中身）

gauge  速度計やヘリの計器は、運転席にいるときだけ出る。人ごとに「車の区間」と「徒歩の区間」の画面の下半分を比べて計器の形を覚え、spec.py と食い違う所を出す
bells  警察の無線の知らせ（右上に出る赤いふだ。「10-99 警官ダウン」など）は、警察の全員の画面に同時に出る。出た時刻を比べて、時計が遅れている・進んでいる人を出す
"""
import cv2, numpy as np
import look

FEET, WHEEL = ("foot", "diver", "lying"), ("car", "bike", "boat")


def cells(B, c, k, box, gray):  # 1人ぶんの全部のコマを、box の所だけ順に
    f = B / f"cap/{k}-2.f"; w, h, cols, n = map(int, f.with_suffix(".f.meta").read_text().split(",")[:4]); I = cv2.imread(str(f.with_suffix(".f.webp")), 0 if gray else 1); t0 = look.zero(B, c, k); x0, y0, x1, y1 = (int(v * s) for v, s in zip(box, (w, h, w, h)))
    for i in range(n): yield t0 + 5 * i, I[i // cols * h + y0:i // cols * h + y1, i % cols * w + x0:i % cols * w + x1]


def gauge1(q):
    B, c, k = q; cv2.setNumThreads(1); g = look.spec(B); sec = look.secs(g); S = [(sec(p), sec(e), m) for p, e, m, *_ in g["S"][k].get("seg", [])]
    if not (B / f"cap/{k}-2.f.webp").exists(): return ""
    H, L, X, out = [], [], [], []
    for t, v in cells(B, c, k, (0, 0.55, 1, 1), 1):
        if not g["START"] <= t <= g["END"]: continue
        v = v.astype(np.float32); d = v - cv2.GaussianBlur(v, (0, 0), 4); H.append(np.clip(d / (np.sqrt(cv2.GaussianBlur(d * d, (0, 0), 6)) + 6), -2, 2)); X.append(t); L.append(next((m for p, e, m in S if p <= t <= e), ""))
    H, L = np.array(H), np.array(L); ft = np.isin(L, FEET)
    for kind, sel in (("車", np.isin(L, WHEEL)), ("ヘリ", L == "heli")):
        a, b = sel, ft
        if min(a.sum(), b.sum()) < 8: continue
        for _ in range(4):  # 書きまちがえた区間を外しながら、計器の形を覚える
            m, D = np.median(H[b], 0), np.median(H[a], 0); D[(np.abs(D - m) < 0.5) | (np.abs(D) < 0.5) | (np.abs(D) < np.abs(m))] = 0  # 計器の線だけを残す（徒歩のときだけ出る表示が消えたのを、計器と読まない）
            z = (H * D).sum((1, 2)) / ((D * D).sum() + 1e-6); a, b = sel & (z > 0.5), ft & (z < 0.5)
            if min(a.sum(), b.sum()) < 5: break
        if (D != 0).sum() < 40: out.append(f"{kind}の計器の形が決まらない"); continue
        for M, name in ((sel & (z < 0.4), f"{kind}に乗っているはずが、計器が無い"), (ft & (z > 0.6), f"降りているはずが、{kind}の計器がある")):
            r = []
            for i in np.flatnonzero(M):
                if r and i - r[-1][1] <= 1: r[-1][1] = i
                else: r.append([i, i])
            out += [f"{name} {look.hms(X[i])}〜{look.hms(X[j])}（{j - i + 1}コマ、強さ {z[i:j + 1].mean():.2f}）" for i, j in r if j > i]
    return f"{k} {c['people'][k]['name']}" + "".join("\n  " + x for x in out) if out else ""


def rides(q):
    """ヘリに乗っていた時間を、計器の絵だけから出す（spec.py に書いていない人にも使える）。手がかりは、測った点の縮尺（H=空、F=徒歩）"""
    B, c, k = q; cv2.setNumThreads(1); g = look.spec(B); f = B / f"measured/{k}.json"; name = f"{k} {c['people'][k]['name']}"
    if not f.exists() or not (B / f"cap/{k}-2.f.webp").exists(): return f"{name}  切り出しか測定が無い"
    P = look.J(f)["P"]; H, X, kind = [], [], []
    for i, (t, v) in enumerate(cells(B, c, k, (0, 0.55, 1, 1), 1)):
        v = v.astype(np.float32); d = v - cv2.GaussianBlur(v, (0, 0), 4); H.append(np.clip(d / (np.sqrt(cv2.GaussianBlur(d * d, (0, 0), 6)) + 6), -2, 2)); X.append(t); p = P.get(str(i)); kind.append(p[4] if p and p[0] >= 0.55 else "")
    H, kind = np.array(H), np.array(kind); a, b = kind == "H", kind == "F"
    if min(a.sum(), b.sum()) < 4: return f"{name}  空か徒歩の点が少なくて、計器の形が決まらない"
    for _ in range(5):
        m, D = np.median(H[b], 0), np.median(H[a], 0); D[(np.abs(D - m) < 0.5) | (np.abs(D) < 0.5) | (np.abs(D) < np.abs(m))] = 0
        z = (H * D).sum((1, 2)) / ((D * D).sum() + 1e-6); a, b = z > 0.55, z < 0.3
        if min(a.sum(), b.sum()) < 4: break
    r = []
    for i, t in enumerate(X):
        if not g["START"] <= t <= g["END"] or z[i] <= 0.45: continue
        if r and i - r[-1][2] <= 2: r[-1][1:] = [t, i]  # 1コマだけ消えたのは、背景に紛れただけ
        else: r.append([t, t, i])
    return f"{name}  ヘリ " + (" ".join(f"{look.hms(p)}〜{look.hms(e)}" for p, e, _ in r) or "なし") + ("" if (D != 0).sum() >= 400 else "  （計器の絵が小さい。pair で確かめる）")


def red(q):  # 赤いふだが見えるか [(時刻, 見える)]
    B, c, k = q; cv2.setNumThreads(1); L = []
    if not (B / f"cap/{k}-2.f.webp").exists(): return k, L
    for t, v in cells(B, c, k, (0.72, 0.02, 1, 0.3), 0):
        b, g, r = (v[..., i].astype(int) for i in range(3)); m = ((r > 130) & (g < 95) & (r - g > 80) & (b > g + 10) & (b < r)).astype(np.uint8); L.append((t, bool(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, max(6, v.shape[1] // 13)), np.uint8)).any())))
    return k, L


def bells(P, lo, hi):
    """[(知らせの始まり, 長さ)] と、人ごとの {id: (いまの食い違い, 直したときの食い違い, 直す秒の幅)}"""
    P = {k: L for k, L in P.items() if 3 <= sum(b for _, b in L) < 0.25 * len(L)}; ts = np.arange(lo, hi, 0.5); n = np.zeros(len(ts)); E = []
    for L in P.values():
        for t, b in L: n[(ts >= t - 2.5) & (ts < t + 2.5)] += b
    on = n >= max(4, len(P) * 0.25)
    for i in np.flatnonzero(on):
        if i and on[i - 1]: E[-1][1] = ts[i] - E[-1][0] - 1
        else: E.append([ts[i] + 1, 4.0])
    miss = lambda L, o, E: sum(b != any(s <= t + o < s + d for s, d in E) for t, b in L if any(s - 12 < t + o < s + d + 12 for s, d in E))
    off = {k: 0.0 for k in P}; R = {}
    for _ in range(6):
        for e in E: ds, d = min(((x, d) for x in np.arange(-3, 3.1, 0.5) for d in np.arange(4, 24, 0.5)), key=lambda q: (sum(miss([z for z in L if e[0] - 15 < z[0] < e[0] + 25], off[k], [(e[0] + q[0], q[1])]) for k, L in P.items()), abs(q[0]))); e[0] += ds; e[1] = d
        for k, L in P.items(): z = {o: miss(L, o, E) for o in np.arange(-6, 6.1, 0.25)}; m = min(z.values()); ok = [o for o in z if z[o] == m]; off[k] = min(ok, key=abs); R[k] = (z[0.0], m, min(ok), max(ok))
    return E, R
