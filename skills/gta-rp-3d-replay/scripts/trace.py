"""小さい地図のコマを1つずつ、いるはずの場所のまわり全部と比べて候補を出し、速さの上限を守ってつながる1本を選ぶ（look.py trace の中身）。

minimap.py の照合との違い：アイコン・計器の線・番地の数字を比べる所から外し、地図を下から上まで広く使う。1コマごとに独立に探すので、前のコマの間違いを引きずらない。
"""
import math

import cv2
import numpy as np

from minimap import AX, AY, BX, BY, CAM, PATCHES

WT = np.array([1, 0.8], np.float32)  # 明るさ（道と建物の差）と、黄-青（高速・水・緑）


def feat(I, e):  # e = 細い黒い字を消す大きさ
    I = cv2.morphologyEx(I, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (e, e))).astype(np.float32); b, g, r = I[..., 0], I[..., 1], I[..., 2]
    return cv2.GaussianBlur(np.stack([np.clip((r + g + b) / 3, 110, 235), np.clip((r + g) / 2 - b, -60, 60)], -1), (0, 0), 1.0)


def world(atlas, patch="none"):  # 細かい段の地図と、粗い段の（ぼかした）地図。patch = サーバー独自の地形
    M = cv2.imread(atlas)
    if PATCHES[patch]: PATCHES[patch](M, lambda x, y: (int(AX * x + BX), int(AY * y + BY)), 1 / AX)
    M = feat(M, 3); return M, cv2.GaussianBlur(M, (0, 0), 2.0)


def usable(c, cam, hide):  # アイコン・計器の線・自分の印・左下の字・隠れている所を使わない
    h, w = c.shape[:2]; cx, cy = CAM[cam][3:]; Y, X = np.mgrid[:h, :w]; q = cv2.cvtColor(c, cv2.COLOR_BGR2HSV); hu, s = q[..., 0], q[..., 1]
    m = cv2.dilate((((s > 120) & ((hu < 9) | (hu > 90))) | (c.max(-1) < 70)).astype(np.uint8), np.ones((5, 5), np.uint8)) == 0
    m &= ~((abs(X - cx * w) < w * 0.05) & (abs(Y - cy * h) < h * 0.08))
    if cam != "H": m &= ~((Y > h * 0.76) & (X < w * 0.36))
    for n in range(0, len(hide or ()), 4): x0, y0, x1, y1 = hide[n:n + 4]; m[int(y0 * h):math.ceil(y1 * h), int(x0 * w):math.ceil(x1 * w)] = False
    return m


def cand(M, c, cam, box, hide=None, top=10):
    """1コマの候補 [(一致度, x, y, 向き)…]。一致度の高い順。どれも30m以上離れている"""
    cv2.setNumThreads(1); c = cv2.resize(c, (240, round(c.shape[0] * 240 / c.shape[1])), interpolation=cv2.INTER_AREA); h, w = c.shape[:2]; ca, cb, p, cx, cy = CAM[cam]; x0, x1, y0, y1 = box
    if c.mean() < 12 or c.std() < 6: return []
    G, K = feat(c, 5), usable(c, cam, hide); G2 = cv2.GaussianBlur(G, (0, 0), 2.0)
    def grid(st, G):  # 画面の点 → カメラから見た右と奥（m）
        X, Y = np.meshgrid(np.arange(st // 2, w, st), np.arange(st // 2, h, st)); u, v = (X + 0.5) / w - cx, cy * h / w - (Y + 0.5) / w; d = np.maximum(1 - p * v, 0.05); R, U = ca * u / d, cb * v / d
        k = (np.hypot(R, U) < (1500 if cam == "H" else 650)) & K[Y, X]; g = G[Y[k], X[k]]; return R[k].astype(np.float32), U[k].astype(np.float32), (g - g.mean(0)) * WT if len(g) else g
    def ncc(x, y, hd, g, M):
        R, U, z = g; s, t = math.sin(math.radians(hd)), math.cos(math.radians(hd))
        P = M[np.clip(AY * (y[:, None] - R * s + U * t) + BY, 0, M.shape[0] - 1).astype(np.int32), np.clip(AX * (x[:, None] + R * t + U * s) + BX, 0, M.shape[1] - 1).astype(np.int32)]; P = (P - P.mean(1, keepdims=True)) * WT
        return np.einsum("ijk,jk->i", P, z) / (np.sqrt((P * P).sum((1, 2)) * (z * z).sum()) + 1e-6)
    A, F = grid(12, G2), grid(6, G)
    if len(A[0]) < 20 or (F[2] ** 2).sum(1).mean() < 9: return []  # 見えている所が狭い、または模様が無い
    X, Y = (v.ravel().astype(np.float32) for v in np.meshgrid(np.arange(x0, x1 + 1, 20.0), np.arange(y0, y1 + 1, 20.0))); C = []
    for hd in range(0, 360, 8): z = ncc(X, Y, hd, A, M[1]); C += [(float(z[j]), X[j], Y[j], hd) for j in np.argsort(-z)[:5]]
    out = []
    for z, x, y, hd in sorted(C, reverse=True)[:40]:
        if any(math.dist((x, y), o[1:3]) < 30 and abs((hd - o[3] + 180) % 360 - 180) < 20 for o in out): continue
        for st, ds in ((8, 4), (3, 2), (1.5, 1)):
            xs, ys = (v.ravel() for v in np.meshgrid(x + np.arange(-2, 3) * st, y + np.arange(-2, 3) * st)); b = (-9,)
            for t in (hd - ds, hd, hd + ds):
                v = ncc(xs, ys, t, F, M[0]); j = v.argmax()
                if v[j] > b[0]: b = (float(v[j]), float(xs[j]), float(ys[j]), t)
            z, x, y, hd = b
        if all(math.dist((x, y), o[1:3]) > 30 for o in out): out.append((z, x, y, hd % 360))
        if len(out) >= top: break
    return sorted(out, reverse=True)


def path(T, C, vmax, miss=0.4):
    """各コマの候補から、速さの上限を守ってつながり、一致度の和がいちばん高い1本を選ぶ → {コマの番号: 候補}。miss は、1コマ飛ばすときの点"""
    N = [(0.0, -1, None, None)]  # 点数, コマ, 候補, 前
    for i, c in enumerate(C):
        new = []
        for o in c:
            b = max(((n[0] + miss * (i - n[1] - 1) + o[0], j) for j, n in enumerate(N) if n[1] < 0 or math.dist(n[2][1:3], o[1:3]) <= vmax * (T[i] - T[n[1]]) + 25), default=None)
            if b: new.append((b[0], i, o, N[b[1]]))
        N = [n for n in N if i - n[1] < 40 or n[1] < 0] + new
    e = max(N, key=lambda n: n[0] + miss * (len(C) - 1 - n[1])); r = {}
    while e[2]: r[e[1]] = e[2]; e = e[3]
    return r


def sures(R, C, T, low):
    """採ってよいコマ。似た候補が先や後ろにもある（まっすぐな道など）ときは、前後5秒のコマがどちらも決まっていて、その真ん中に近いほうなら採る"""
    ok = {j for j, o in R.items() if sure(o, C[j], low)}
    for j in [j for j in R if j not in ok and R[j][0] >= low and {j - 1, j + 1} <= ok and T[j + 1] - T[j - 1] <= 11]:
        a, b, o = R[j - 1], R[j + 1], R[j]; m = ((a[1] + b[1]) / 2, (a[2] + b[2]) / 2); d = math.dist(m, o[1:3])
        if d <= 60 and all(math.dist(m, q[1:3]) >= d + 40 for q in C[j] if o[0] - q[0] < 0.1 and math.dist(q[1:3], o[1:3]) > 80): ok.add(j)
    return ok


def sure(o, c, low):  # 採ってよいか：一致度が low 以上で、80mより離れた2番目の候補と 0.1 以上の差
    return o[0] >= low and all(o[0] - q[0] >= 0.1 for q in c if math.dist(q[1:3], o[1:3]) > 80)
