"""画面の見取り図（build/screens.json）を扱う部品（auto.py から使う）。AI か人が、各配信の時計やミニマップの場所を書く紙。書き方は references/auto.md

場所はどれも、画面の左上を 0、右下を 100 とした [左, 上, 右, 下]。だいたいでよい（少し広めに切り出して、機械が線に合わせ直す）。
{ "*":     全員に共通のこと（各人の欄が優先）
  "alice": { "ok": true,                     見て確かめた印。これが無い人は切り出さない
             "map": [1.5, 72.8, 15.6, 90.9], ミニマップの枠。無い・隠れているなら null
             "clock": [91, 9, 99.5, 12],     時計の文字。読めないなら null にして sync を書く
             ... } }"""
import json, re
import cv2, numpy as np

BOX = {"map", "clock", "alt"}  # 場所1つで書くもの
KEYS = BOX | {"ok", "hide", "down", "sync", "clock_add", "bad", "changes", "aspect", "skip", "note"}
PAD = {"map": (0.12, 1.0), "clock": (0.12, 0.8), "alt": (0.06, 0.3), "down": (0, 0)}  # 広めに切り出す割合（枠の大きさに対して）と、最低の幅（画面の%）


def _box(v, at):
    if not (isinstance(v, list) and len(v) == 4 and all(isinstance(q, (int, float)) for q in v)): raise SystemExit(f"screens.json の {at}: [左, 上, 右, 下] の4つの数で書いてください → {v}")
    if not (0 <= v[0] < v[2] <= 100 and 0 <= v[1] < v[3] <= 100): raise SystemExit(f"screens.json の {at}: 0〜100 で、左<右・上<下 になっていません → {v}")
    if max(v) <= 1: raise SystemExit(f"screens.json の {at}: 0〜1 の割合ではなく、0〜100 で書いてください → {v}")


def _check(S, who):
    if bad := set(S) - KEYS: raise SystemExit(f"screens.json の {who}: 知らない項目 {sorted(bad)}。使えるのは {sorted(KEYS)}")
    for k in BOX & set(S):
        if S[k] is not None: _box(S[k], f"{who} の {k}")
    for v in S.get("hide") or (): _box(v, f"{who} の hide")
    if S.get("down"):
        if set(S["down"]) != {"box", "words"} or not S["down"]["words"]: raise SystemExit(f'screens.json の {who} の down: {{"box": [左, 上, 右, 下], "words": ["倒れたときだけ出る言葉"]}} と書いてください')
        _box(S["down"]["box"], f"{who} の down")
    for n, k, ex in (("sync", (2,), '[["動画の 1:23:45", "そのときの本当の時刻 20:35:10"]]'), ("bad", (2, 3), '[["20:31:00", "20:31:40", "理由"]]')):
        for v in S.get(n) or ():
            if not isinstance(v, list) or len(v) not in k or not all(isinstance(q, str) and re.fullmatch(r"\d+:\d\d:\d\d", q) for q in v[:2]): raise SystemExit(f"screens.json の {who} の {n}: {ex} の形で書いてください → {v}")
    for v in S.get("changes") or ():
        if "from" not in v or not set(v) & {"map", "clock", "hide"} or set(v) - {"from", "map", "clock", "hide"}: raise SystemExit(f'screens.json の {who} の changes: {{"from": "20:33:10", "map": [...]}} の形で、map・clock・hide だけを書けます')
        _check({k: q for k, q in v.items() if k != "from"}, f"{who} の changes")


def load(B, ids):
    """→ {人: 共通の欄と合わせたもの}, 書いてあるままの中身"""
    f = B / "screens.json"
    try: R = json.loads(f.read_text()) if f.exists() else {}
    except json.JSONDecodeError as e: raise SystemExit(f"{f} が JSON として読めません: {e}")
    if odd := set(R) - set(ids) - {"*"}: raise SystemExit(f"screens.json の {sorted(odd)} は、auto.json の people にいません")
    for k, v in R.items(): _check(v, k)
    return {k: {**R.get("*", {}), **R[k]} if k in R else ({**R["*"]} if R.get("*", {}).get("map") else None) for k in ids}, R


def save(B, R):
    """1人1行で書く（人が直しやすいように）"""
    J = lambda v: json.dumps(v, ensure_ascii=False); (B / "screens.json").write_text("{\n" + ",\n".join(f"  {J(k)}: {J(v)}" for k, v in R.items()) + "\n}\n")


def pieces(S, name, T):
    """場所が途中で変わる人のために [(この時刻から, 場所)]。ふつうは1つ"""
    o = [(-1e9, S[name])] if S.get(name) else []
    for v in sorted(S.get("changes") or (), key=lambda v: T(v["from"])):
        if v.get(name): o.append((T(v["from"]), v[name]))
    if o: o[0] = (-1e9, o[0][1])
    return o


def hides(S, t, T):
    h = S.get("hide") or []
    for v in sorted(S.get("changes") or (), key=lambda v: T(v["from"])):
        if t >= T(v["from"]) and "hide" in v: h = v["hide"] or []
    return h


def covered(b, H):
    """枠 b の辺のうち、隠れている所 H に4割より多く覆われているもの {0 左, 1 右, 2 上, 3 下}"""
    o = set()
    for e, (p, lo, hi, n) in enumerate(((b[0], b[1], b[3], 0), (b[2], b[1], b[3], 0), (b[1], b[0], b[2], 1), (b[3], b[0], b[2], 1))):
        if sum(max(0, min(a[3 - n], hi) - max(a[1 - n], lo)) for a in H if a[n] - 0.5 <= p <= a[n + 2] + 0.5) > 0.4 * (hi - lo): o.add(e)
    return o


def wide(b, name):
    """少し広めの場所（0〜1 の [左, 上, 幅, 高さ]）"""
    r, m = PAD[name]; dx, dy = max(m, (b[2] - b[0]) * r) if r else 0, max(m, (b[3] - b[1]) * r) if r else 0; x, y, x2, y2 = max(0, b[0] - dx), max(0, b[1] - dy), min(100, b[2] + dx), min(100, b[3] + dy)
    return [round(v / 100, 4) for v in (x, y, x2 - x, y2 - y)]


def inside(b, c, name):
    """場所 b（0〜100）が、もう切り出してある範囲 c（0〜1 の [左, 上, 幅, 高さ]）に、余裕をもって入っているか"""
    r, m = PAD[name]; dx, dy = 0.3 * max(m, (b[2] - b[0]) * r), 0.3 * max(m, (b[3] - b[1]) * r); x, y, x2, y2 = (100 * v for v in (c[0], c[1], c[0] + c[2], c[1] + c[3]))
    return (b[0] - dx >= x or x <= 0.01) and (b[1] - dy >= y or y <= 0.01) and (b[2] + dx <= x2 or x2 >= 99.99) and (b[3] + dy <= y2 or y2 >= 99.99)


# ---- 見る人（AI か人）に渡す絵
def ruler(im, at=(0, 0, 100, 100), marks=()):
    """絵のまわりに 0〜100 の目盛りを付ける。at = この絵が画面のどこか, marks = [(場所, 色)]"""
    h, w = im.shape[:2]; L, U = 40, 22; o = np.full((h + U, w + L, 3), 24, np.uint8); o[U:, L:] = im; X, Y = lambda v: L + (v - at[0]) / (at[2] - at[0]) * w, lambda v: U + (v - at[1]) / (at[3] - at[1]) * h
    for n, (a, b, P, long) in enumerate(((at[0], at[2], X, w), (at[1], at[3], Y, h))):
        one = long / (b - a); st = next(s for s in (0.1, 0.5, 1, 5, 10) if s * one >= 5); big = next(s for s in (1, 2, 5, 10, 20) if s * one >= 44)
        for i in range(int(np.ceil(a / st - 1e-6)), int(b / st + 1e-6) + 1):
            v = i * st; q = round(P(v)); B = abs(v / big - round(v / big)) < 1e-6; p, r = ((q, U - (9 if B else 4)), (q, U)) if n == 0 else ((L - (9 if B else 4), q), (L, q)); cv2.line(o, p, r, (200, 200, 200), 1)
            if B:
                e = o[U:, min(q, w + L - 1)] if n == 0 else o[min(q, h + U - 1), L:]; e[:] = (e * 0.62 + 255 * 0.38).astype(np.uint8); cv2.putText(o, f"{v:g}", (q - 8, 11) if n == 0 else (2, q + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
    for b, c in marks:
        if b: cv2.rectangle(o, (round(X(b[0])), round(Y(b[1]))), (round(X(b[2])), round(Y(b[3]))), c, 1)
    return o


def still(C):
    """動かない物（時計・枠・計器）だけがくっきり残る絵。背景は混ざってぼやける"""
    V = [q for q in C if q.mean() > 12]; return np.median(np.stack(V or C), 0).astype(np.uint8)


def board(f, rows, at=(0, 0, 100, 100)):
    """rows = [(題, 1コマ, 動かない物だけの絵, 印)] → 左に1コマ、右に動かない物だけの絵"""
    o = []
    for t, a, b, m in rows:
        r = np.hstack([ruler(a, at, m), ruler(b, at, m)]); s = np.full((24, r.shape[1], 3), 60, np.uint8); cv2.putText(s, t, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA); o += [s, r]
    cv2.imwrite(str(f), np.vstack(o), [cv2.IMWRITE_JPEG_QUALITY, 88])
