"""画面を機械で読む部品（auto.py から使う）：時計 → 動画のずれ、ミニマップの枠、ダウンの帯"""
import datetime as dt, os, re, sys
import cv2, numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def sheet(f, gray=False):
    """シート（.webp と .meta）→ コマの列"""
    w, h, c, n = map(int, open(os.path.splitext(f)[0] + ".meta").read().split(",")[:4]); I = cv2.imread(f, 0 if gray else 1)
    return [I[i // c * h : i // c * h + h, i % c * w : i % c * w + w] for i in range(n)]


# ---- 時計。1コマ読めるたびに「ずれはこの60秒のどこか」と分かるので、秒の位置を変えて何十コマも読み、いちばん多くのコマに合う所を選ぶ。読み違いは少数派になって消える
def clock_parse(s):
    """読んだ文字から [年, 月, 日, 時, 分, 秒]（書いていない所は None）。「2026-12-17 20:35」「12/17 20:35:08」「20:35」「8:35 PM」「午後8:35」など"""
    n = lambda *v: r if (r := [None if q is None else int(q) for q in v])[-3] in (None, *range(24)) else None  # 24時以上は読み違い
    if m := re.search(r"(20\d\d).?([01]\d).?([0-3]\d)\D{0,3}([0-2]\d)\D?([0-5]\d)(?::([0-5]\d))?", s): return n(*m.groups())
    if m := re.search(r"(?<!\d)([01]?\d)[/.\-月]([0-3]?\d)\D{1,3}([0-2]?\d):([0-5]\d)(?::([0-5]\d))?", s): return n(None, *m.groups())
    if m := re.search(r"(?<!\d)([0-2]?\d)[:：]([0-5]\d)(?:[:：]([0-5]\d))?(?!\d)", s):
        h, q, z = (None if v is None else int(v) for v in m.groups()); p = re.search(r"([AP])\.?M|午([前後])", s, re.I)
        if p: h = h % 12 + 12 * ((p[1] or "").upper() == "P" or p[2] == "後")
        return [None, None, None, h, q, z] if h < 24 else None
    return None


def clock_read(C, tight=None):
    """時計の切り出しの列 → [clock_parse の結果 か None]。tight = 切り出しの中での文字の場所（割合の 左, 上, 右, 下）。半分も読めないときは、無線の一覧などが重なっているとみて「時:分」の所だけを強めて読む"""
    from postal import read_text
    def strict(c):
        for s, g in ((3, 0), (4, 1)) if c.shape[1] < 400 else ((2, 0), (3, 1)):
            b = cv2.resize(c, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
            if g: b = cv2.cvtColor(np.clip((b.min(2).astype(float) - 120) * 255 / 135, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)  # 白い文字だけを残す
            if m := clock_parse(" ".join(q[0] for q in read_text(b))): return m

    def loose(c):
        h, w = c.shape[:2]; x, y, x2, y2 = tight; x = x2 - 0.34 * (x2 - x) if (x2 - x) * w > 4 * (y2 - y) * h else x; dy = 0.05 * (y2 - y); q = c[max(0, round((y - dy) * h)) : round((y2 + dy) * h), max(0, round(x * w)) : round((x2 + 0.01) * w)]  # 横に長い枠は「日付 時:分」とみて、右の3分の1だけ
        if min(q.shape[:2]) < 8: return None
        g = cv2.resize(q, None, fx=200 / q.shape[0], fy=200 / q.shape[0], interpolation=cv2.INTER_CUBIC).min(2).astype(float); lo, hi = np.percentile(g, (40, 98)); g = np.clip((g - lo) * 255 / max(12, hi - lo), 0, 255)
        b = cv2.cvtColor(cv2.copyMakeBorder(g.astype(np.uint8), 60, 60, 60, 60, cv2.BORDER_CONSTANT), cv2.COLOR_GRAY2BGR); m = re.search(r"([0-2]\d)\D?([0-5]\d)", " ".join(q[0] for q in read_text(b)))
        return [None, None, None, int(m[1]), int(m[2]), None] if m and int(m[1]) < 24 else None
    R = [strict(c) for c in C]
    return R if tight is None or sum(map(bool, R)) >= len(C) / 2 else [r or loose(c) for r, c in zip(R, C)]


def clock_lag(R, day, add=0):
    """R = [(そのつもりだった時刻, clock_parse の結果)], add = 画面の時計が何秒進んでいるか → (ずれの下限, 上限, 合ったコマ数, 読めたコマ数)。ずれ＝つもりの時刻 − 本当の時刻"""
    d0 = dt.date.fromisoformat(day); q = []
    for t, r in R:
        if not r: continue
        y, mo, d, h, m, s = r; v = t - (h * 3600 + m * 60 + (s or 0) - add)
        try: v = v - (dt.date(y or d0.year, mo, d) - d0).days * 86400 if mo else (v + 43200) % 86400 - 43200  # 日付が無い時計は、いちばん近い日とみなす
        except ValueError: continue
        q.append((v - (60 if s is None else 1), v))  # ずれは (下, 上] のどこか
    if not q: return None
    n, v = max((sum(a < u <= b for a, b in q), u) for _, u in q); K = [(a, b) for a, b in q if a < v <= b]; return max(a for a, _ in K), min(b for _, b in K), n, len(q)


def clock_find(R, C, day):
    """画面全体のコマ C（つもりの時刻 R）から、時計らしい文字を探す → [左, 上, 右, 下]（0〜100）。つもりの時刻に近い「時:分」だけを信じる"""
    from postal import read_text
    o = []
    for t, c in zip(R, C):
        f = 1920 / c.shape[1]; b = cv2.resize(c, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC); H, W = b.shape[:2]
        for s, x, y, x2, y2 in read_text(b, small=0.008, box=True):
            if (m := clock_parse(s)) and (g := clock_lag([(t, m)], day)) and abs(g[1] - 30) < 330: o.append((100 * x / W, 100 * y / H, 100 * x2 / W, 100 * y2 / H))
    if not o: return None
    near = lambda a, b: abs(a[2] - b[2]) < 1.5 and abs(a[1] - b[1]) < 1.5
    b = max(o, key=lambda a: sum(near(a, q) for q in o)); return [round(float(v), 1) for v in np.median([q for q in o if near(b, q)], 0)]


# ---- ミニマップの枠。背景は動くが枠の線は動かないので、何コマも重ねると線だけが残る。縦横の比 1.38 の四角を探し、中に番地の数字が読めるものを選ぶ（顔のカメラの枠と間違えないように）
def edges(C, w):
    gx = gy = 0; m = 0
    for q in C:
        if q.mean() < 12: continue
        g = cv2.cvtColor(cv2.resize(q, (w, round(w * q.shape[0] / q.shape[1])), interpolation=cv2.INTER_AREA) if q.shape[1] != w else q, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = gx + np.minimum(abs(np.diff(g, axis=1, prepend=g[:, :1])), 25); gy = gy + np.minimum(abs(np.diff(g, axis=0, prepend=g[:1])), 25); m += 1
    if m < 3: return None
    gx, gy = gx / m, gy / m; return np.cumsum(np.pad(gx - cv2.blur(gx, (9, 1)), ((1, 0), (0, 0))), 0), np.cumsum(np.pad(gy - cv2.blur(gy, (1, 9)), ((0, 0), (1, 0))), 1)


def frame_score(E, x, y, x2, y2):
    """四角 (x, y)-(x2, y2) の4辺に線がどれだけ乗っているか。y は列でもよい"""
    ix, iy = E; r = 0.12; y, y2 = np.asarray(y), np.asarray(y2); a, b = np.rint(y + (y2 - y) * r).astype(int), np.rint(y2 - (y2 - y) * r).astype(int); p, q = round(x + (x2 - x) * r), round(x2 - (x2 - x) * r)
    s = np.array([(ix[b, x] - ix[a, x]) / (b - a), (ix[b, x2] - ix[a, x2]) / (b - a), (iy[y, q] - iy[y, p]) / (q - p), (iy[y2, q] - iy[y2, p]) / (q - p)]); return s.min(0) + 0.25 * s.sum(0)


def snap(C, g, aspect=1.38, tol=0.025, px=1.0, off=()):
    """だいたいの枠 g（コマの中の画素で 左, 上, 右, 下）を、まわりの線に合わせ直す。C = 枠より少し広く切り出したコマの列, px = コマの中の縦横の比を画面の比に直す倍率, off = 隠れている辺（0 左, 1 右, 2 上, 3 下）→ (枠, 線のはっきり度)。書いてある場所から遠いほど、はっきりした線が無いと選ばない"""
    h, w = C[0].shape[:2]; E = edges(C, w); use = [i for i in range(4) if i not in off]
    if E is None or len(use) < 2: return g, 0.0
    a = max(4, 0.11 * (g[2] - g[0])); b = max(4, 0.11 * (g[3] - g[1]))
    def score(x, y, x2, y2):
        ix, iy = E; r = 0.12; a_, b_ = np.rint(y + (y2 - y) * r).astype(int), np.rint(y2 - (y2 - y) * r).astype(int); p, q = round(x + (x2 - x) * r), round(x2 - (x2 - x) * r)
        s = np.sort(np.array([(ix[b_, x] - ix[a_, x]) / (b_ - a_), (ix[b_, x2] - ix[a_, x2]) / (b_ - a_), (iy[y, q] - iy[y, p]) / (q - p), (iy[y2, q] - iy[y2, p]) / (q - p)])[use], 0)
        far = np.maximum(max(abs(x - g[0]), abs(x2 - g[2])) / a, np.maximum(abs(y - g[1]), abs(y2 - g[3])) / b); return (s[1 if len(use) == 4 else 0] + s.mean(0)) * (1 - 0.35 * far)

    def best(X, X2, Y, Y2, d):
        o = (-1.0, *g)
        for x in X:
            for x2 in X2:
                if x2 - x < 0.6 * (g[2] - g[0]): continue
                m = (x2 - x) * px / aspect
                for e in np.unique(np.rint(np.linspace(m * (1 - tol), m * (1 + tol), 5 if d == 1 else 3)).astype(int)):
                    y = np.array([v for v in Y if Y2[0] <= v + e <= Y2[-1]])
                    if len(y): s = score(x, y, x2, y + e); i = int(s.argmax()); o = max(o, (float(s[i]), x, int(y[i]), x2, int(y[i] + e)))
        return o
    R = lambda v, r, d, n: list(range(max(1, round(v - r)), min(n - 1, round(v + r)) + 1, d))
    q = best(R(g[0], a, 2, w), R(g[2], a, 2, w), R(g[1], b, 1, h), R(g[3], b, 1, h), 2); q = best(R(q[1], 2, 1, w), R(q[3], 2, 1, w), R(q[2], 2, 1, h), R(q[4], 2, 1, h), 1); return list(q[1:]), round(q[0], 1)


def count_codes(C, codes, n=6):
    """枠の中のコマから、一覧にある番地がいくつ読めるか（枠が合っているかの確かめ）"""
    from postal import read_text
    C = [C[i] for i in np.linspace(0, len(C) - 1, min(n, len(C))).round().astype(int)]; return sum(v in codes for c in C for v in re.findall(r"\d{4}", " ".join(q[0] for q in read_text(cv2.resize(c, None, fx=640 / c.shape[1], fy=640 / c.shape[1], interpolation=cv2.INTER_CUBIC)))))


def hud(C, codes=None, look=None, aspect=1.38, wide=(0.085, 0.26), top=8):
    """C = 画面全体のコマの列, codes = 番地の一覧, look = 数字を読むのに使う大きなコマ（ふつうは C と同じ） → (左, 上, 幅, 高さ)（画面に対する割合）, 線のはっきり度, 読めた番地の数"""
    E = edges(C, 320)
    if E is None: return None
    H = E[1].shape[0]; A = []
    for W in range(round(320 * wide[0]), round(320 * wide[1])):
        h = round(W / aspect); ys = np.arange(round(H * 0.02), H - h)
        for x in [*range(1, 96), *range(190, 319 - W)]:
            s = frame_score(E, x, ys, x + W, ys + h)
            for y in np.argsort(-s)[:2]: A.append((float(s[y]), x, int(ys[y]), x + W, int(ys[y]) + h))
    A.sort(reverse=True); K = []; iou = lambda a, b: (o := max(0, min(a[3], b[3]) - max(a[1], b[1])) * max(0, min(a[4], b[4]) - max(a[2], b[2]))) / ((a[3] - a[1]) * (a[4] - a[2]) + (b[3] - b[1]) * (b[4] - b[2]) - o)
    for q in A:
        if len(K) < top and all(iou(q, k) < 0.6 for k in K): K.append(q)
    n = [0] * len(K)
    if codes:
        from postal import read_text
        L = look or C; L = [L[i] for i in np.linspace(0, len(L) - 1, min(6, len(L))).round().astype(int)]
        for i, (_, x, y, x2, y2) in enumerate(K):
            for q in L:
                f = q.shape[1] / 320; c = q[round(y * f) : round(y2 * f), round(x * f) : round(x2 * f)]; t = " ".join(v[0] for v in read_text(cv2.resize(c, None, fx=640 / c.shape[1], fy=640 / c.shape[1], interpolation=cv2.INTER_CUBIC))); n[i] += sum(v in codes for v in re.findall(r"\d{4}", t))
    m = max(n); j = max(range(len(K)), key=lambda i: (n[i] >= max(1, 0.7 * m), K[i][0])); best = K[j]
    w = C[0].shape[1]; k = w / 320; F = edges(C, w) if w > 320 else E; b = [round(v * k) for v in best[1:]]; H = F[1].shape[0]; b[3] = min(b[3], H - 1); d = round(1.6 * k)
    for _ in range(2):  # 元の細かさで、4辺を1つずつ詰める
        for i in range(4):
            c = [(float(frame_score(F, *v)), v) for e in range(-d, d + 1) if 1 <= (v := [u + e * (z == i) for z, u in enumerate(b)])[i] < (w, H)[i % 2] and abs((v[2] - v[0]) / (v[3] - v[1]) / aspect - 1) < 0.025 + 1.5 / (v[3] - v[1])]; b = max(c)[1] if c else b
    x, y, x2, y2 = b; return [round(x / w, 4), round(y / H, 4), round((x2 - x) / w, 4), round((y2 - y) / H, 4)], round(best[0], 1), n[j]


# ---- ダウンの帯。倒れると画面の下いっぱいに出る帯の、文字の並びを手本と比べる。画面の解像度が違う人は帯の倍率も違うので、倍率ごとに試す
SCALES = (1, 0.9, 0.8, 0.75, 0.7, 0.67)


def down_score(C, T):
    """C = 横320px の画面（白黒）の列, T = 手本 → コマごとの似ぐあい（0.38 以上でダウン中）, 倍率"""
    T = np.array(T, np.float32); D = []; C = [np.asarray(c[-50:], np.float32) for c in C]
    for s in SCALES:
        h, w = round(18 * s), round(250 * s); t = cv2.resize(T[3:21, 35:285], (w, h), interpolation=cv2.INTER_AREA); m = np.zeros((18, 250), np.uint8); m[:, 35:180] = 1; m = cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST) > 0
        a = t[m]; a = a - a.mean(); x0 = 160 - w // 2; o = []
        for c in C:
            v = -1.0
            for e in (0, 1, 2):
                q = c[50 - e - h : 50 - e, x0 : x0 + w]; q = np.clip(q - cv2.GaussianBlur(q, (0, 0), 6 * s), -40, 40)[m]; q = q - q.mean(); v = max(v, float((a * q).sum() / np.sqrt((a * a).sum() * (q * q).sum() + 1e-6)))
            o.append(v)
        D.append(o)
    D = np.array(D); j = int(np.sort(D, 1)[:, -12:].mean(1).argmax()); return D[j], SCALES[j]


def down_learn(C):
    """倒れているコマ（横320px・白黒）の列 → 手本。サーバーが違って帯の形が違うときに作り直す"""
    o = [np.clip((q := np.asarray(c[-22:], np.float32)) - cv2.GaussianBlur(q, (0, 0), 6), -40, 40) for c in C]; return np.median(o, 0).round().astype(int).tolist()


def down_words(C, words):
    """倒れたときだけ出る言葉が、コマに書いてあるか → 似ぐあいの列（0〜1。0.6 以上でダウン中）。1文字の読み違いは許す（位置をそろえて、合う文字を数える）"""
    from postal import read_text
    like = lambda t, w: max(sum(p == q for p, q in zip(t[i:], w)) for i in range(max(1, len(t) - len(w) // 2))) / len(w); o = []; words = [w.replace(" ", "").lower() for w in words]
    for c in C:
        f = max(1, 700 / c.shape[1]); t = "".join(q[0] for q in read_text(cv2.resize(c, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC), lang=("ja-JP", "en-US"))).replace(" ", "").lower(); o.append(max(like(t, w) for w in words))
    return np.array(o)


def watching(C):
    """倒れた人は、仲間の画面を切り替えて見られる（VCR STORY）。その間、画面の上に「観戦中 ○○」の札が出て、ミニマップは見ている相手の物になる。C = 横320px の画面（色つき）の列 → 札が出ているか"""
    T = np.full((60, 200, 3), (33, 27, 24), np.uint8); T[:3] = (110, 170, 70); T[18:30, 16:46] = (70, 120, 50); T[16:32, 54:124] = 130; T[33:52, 52:92] = T[33:52, 146:180] = (70, 66, 62)  # 札の絵：暗い板・上の緑の線・名前・説明
    for x in (17, 104, 126): T[32:51, x : x + 18] = 225  # 白いキー3つ
    T = [cv2.resize(T, (round(50 * s), round(15 * s)), interpolation=cv2.INTER_AREA) for s in (1, 0.92, 0.84, 0.77, 0.7)]  # 札の大きさは、その人の画面の解像度で変わる
    return np.array([max(cv2.matchTemplate(c[:32, 105:205], t, cv2.TM_CCOEFF_NORMED).max() for t in T) for c in C]) > 0.63  # 札が無いコマは 0.60 まで、あるコマは 0.66 から


def spans(on, gap=4, n=3):
    """はい・いいえの列 → [(最初, 最後)]。gap コマまでの途切れはつなぎ、n コマに満たないものは捨てる"""
    o = []
    for i in [i for i, v in enumerate(on) if v]:
        if o and i - o[-1][1] <= gap: o[-1][1] = i
        else: o.append([i, i])
    return [(p, q) for p, q in o if sum(bool(v) for v in on[p : q + 1]) >= n]
