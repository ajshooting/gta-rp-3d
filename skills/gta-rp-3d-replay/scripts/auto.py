# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "pyobjc-framework-Vision>=10; sys_platform == 'darwin'", "pyobjc-framework-Quartz>=10; sys_platform == 'darwin'", "rapidocr==3.10.1; sys_platform != 'darwin'", "onnxruntime>=1.20; sys_platform != 'darwin'"]
# ///
"""配信から、3D の下書きまでを作る。最初に AI（か人）が各配信の画面を1回だけ見て、時計やミニマップの場所を書き、あとは機械が測る

  uv run auto.py new  <場面フォルダ> --day 2026-12-17 --from 20:23:30 --to 20:40:40 --at -621 -234 [--near 300] [--files <atlas.webp と postals.json と replay.json のフォルダ>]
  uv run auto.py go   <場面フォルダ> [--from-dir ~/Downloads] [--auto]   何度でも実行してよい。進められる所まで進めて、次にすることを言う
  uv run auto.py show <場面フォルダ> <id> [--zoom 80 60 100 100]        その人の全部のコマを並べた絵（途中で配置が変わっていないか）と、拡大した絵を作る
  uv run auto.py learn <場面フォルダ> <id> 20:36:50 20:38:20            その人が倒れている時間から、ダウンの帯の手本を作り直す（別のサーバー用。build/down.json に入る）
  uv run auto.py near <場面フォルダ> 21:16:45 -150 -1775 [--near 200]    その時刻・場所のそばにいた全員（場面に出ていない人も）と、録画のその時刻のリンク。だれに倒されたか分からないときに

流れ:
  new   FollowBoard の記録（replay.json）から、現場の near m 以内に来た人・チーム・動画を拾って build/auto.json を作る（手で書いてもよい）
  go 1  1回目の切り出し（画面全体を24コマ）→ build/cap/look-*.jpg（目盛りつきの絵）と、場所の下書き build/screens.json
  見る  AI か人が look-*.jpg を見て screens.json を直し、"ok": true を付ける（配信ページを直接見て書いてもよい。それなら1回目は要らない）。--auto なら見ずに、機械の下書きのまま進む
  go 2  2回目の切り出し（時計・ミニマップ・画面の下、書いてあれば高度計など）
  go 3  時計合わせ・位置（模様 → 番地で検算）・ダウン・同乗・高度 → spec.py と data.js の下書き → 3D と点検
  build/review.md に、機械では決められなかった所（人か AI が見る所）が時刻つきで並ぶ
screens.json は、後から直してもよい。もう一度 go すると、その人の関係する所だけをやり直す。書き方は references/auto.md"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, datetime as dt, json, math, multiprocessing as mp, re, subprocess, sys
from pathlib import Path
import cv2, numpy as np

H = Path(__file__).resolve().parent; sys.path.insert(0, str(H))
import auto_read as rd, auto_screen as sc, auto_spec as sp
from minimap import found

T = lambda s: sum(int(v) * 60 ** (2 - i) for i, v in enumerate(s.split(":"))); say = lambda *a: print(*a, flush=True); hms = lambda t: str(dt.timedelta(seconds=round(t))); codes = lambda f: {str(p["code"]) for p in json.load(open(f))}


def load(sc): f = Path(sc) / "build/auto.json"; return f, found(json.load(open(f)))
def area(c): return ["--area", *c["area"]] if c.get("area") else []  # auto.json の "area": [x0, x1, y0, y1]。照合に使う地図の範囲。既定（track_*.py・postal.py の --area）の外へ出る人がいるときに書く
def keep(f, c): f.write_text(json.dumps(c, ensure_ascii=False, indent=1))
def run(name, *a, quiet=False):
    r = subprocess.run(["uv", "run", str(H / name) if name.endswith(".py") else name, *map(str, a)] if name.endswith(".py") else ["node", str(H / name), *map(str, a)], capture_output=True, text=True)
    if r.returncode: raise SystemExit(f"{name} が失敗しました\n{r.stdout[-800:]}\n{r.stderr[-1500:]}")
    return r.stdout


def new(a):
    B = Path(a.scene) / "build"
    if (B / "auto.json").exists(): raise SystemExit(f"{B / 'auto.json'} がもうあります。作り直すなら、先にどけてください（手で直した所が消えるため）")
    (B / "cap").mkdir(parents=True, exist_ok=True); s, e = T(a.start), T(a.end); e += 86400 * (e < s); F = Path(a.files).expanduser() if a.files else B / "cap"
    c = found(dict(day=a.day, start=s, end=e, step=5, at=a.at, patch=a.patch, atlas=str(F / "atlas.webp"), postals=str(F / "postals.json"), replay=str(F / "replay.json"), down="vcr-story-down.json", people={}))
    if Path(c["replay"]).exists():
        R = json.load(open(c["replay"])); d0 = dt.datetime.fromisoformat(a.day + "T00:00:00+09:00"); sec = lambda z: (dt.datetime.fromisoformat(z.replace("Z", "+00:00")) - d0).total_seconds(); c["fb_shift"] = sec(R["startAt"]); P = {t["streamerSlug"]: t["points"] for t in R["tracks"]}
        for q in R["streamers"]:
            n = [math.dist(p[1:3], a.at) for p in P.get(q["streamerSlug"], []) if s - 60 <= p[0] + c["fb_shift"] <= e + 60]; cover = lambda v: min(e, sec(v["endedAt"]) if v.get("endedAt") else e) - max(s, sec(v["startedAt"])); A = sorted((v for v in q["archives"] if v.get("embed") and cover(v) >= 120), key=lambda v: (-round(cover(v)), v["platform"] != "youtube"))  # 場面の途中で始まる・終わる録画も使う（無い時間は黒いコマになる）
            if not n or min(n) > a.near: continue
            v = A[0] if A else None; c["people"][re.sub(r"\W", "", q["streamerSlug"])] = dict(name=q["name"], team=q.get("affiliation") or "", slug=q["streamerSlug"], **(dict(platform=v["platform"], video=v["embed"]["videoId"], j0=round(30 - sec(v["startedAt"]), 1), **(dict(part=f"録画は {hms(max(s, sec(v['startedAt'])))}〜{hms(min(e, sec(v['endedAt'])))} だけ") if cover(v) < e - s - 5 else {})) if v else dict(platform="", video="", j0=0, skip="一覧に、この時間の録画の番号がない" + "".join(f"（{v['url']}）" for v in q["archives"][:1] if not v.get("embed")))))
        if not c["people"]: say(f"!! だれも見つかりません。replay.json は {R.get('day')} の配信日の記録です（深夜0時すぎの場面は、前の日の記録に入っている）。日付・時刻・--at・--near を確かめてください")
    keep(B / "auto.json", c); say(len(c["people"]), "人:", "、".join(q["name"] for q in c["people"].values()))
    if L := [f"  {q['name']}  {q['skip']}" for q in c["people"].values() if q.get("skip")]: say("!! 録画の番号が一覧にない人。録画が無いとは限らないので、本人のチャンネルの録画一覧を日付と長さで見る（題名が別のゲームでも開く）。見つけたら auto.json に platform・video・j0 を書いて skip を消す\n" + "\n".join(L))
    say(f"{B/'auto.json'} を確かめ、足りない人を足してから: uv run auto.py go {a.scene}")


def tick(W, n=60):
    """時計のコマの間隔。60と互いに素にすると、秒の位置が1つずつずれて、60コマで1秒の細かさまで合わせられる"""
    p = max(7, round(W / n)); return next(v for d in range(60) for v in (p - d, p + d) if v >= 7 and math.gcd(v, 60) == 1)


def when(c):
    """screens.json の "20:33:10" → 秒。深夜0時をまたぐ場面では、次の日とみなす"""
    return lambda v: (t := T(v)) + 86400 * (t < c["start"] - 43200)


def plan(S, c):
    """2回目に切り出すもの {名前: 切り出しの指定}。場所が途中で変わる人は、crop が [(時刻, 場所)] になる"""
    def crop(name): L = [[t, sc.wide(b, name)] for t, b in sc.pieces(S, name, when(c))]; return L[0][1] if len(L) == 1 else L
    one = lambda v: v if isinstance(v[0], float) else v[0][1]; W = lambda v, lo, hi: round(min(hi, max(lo, one(v)[2] * 1920)))
    o = {"f": dict(crop=[0.0, 0.0, 1.0, 1.0], w=320, cols=8, q=0.6)}
    if S.get("map"): v = crop("map"); o["z"] = dict(crop=v, w=W(v, 240, 480), cols=8, q=0.8)
    if S.get("clock"): v = crop("clock"); o["c"] = dict(crop=v, w=W(v, 160, 576), cols=6)
    if S.get("alt"): v = sc.wide(S["alt"], "alt"); o["a"] = dict(crop=v, w=W(v, 120, 240), cols=10)
    if S.get("down"): v = sc.wide(S["down"]["box"], "down"); o["d"] = dict(crop=v, w=W(v, 240, 800), cols=4)
    return o


def jobs(B, c, SC):
    """まだ撮っていない人の、切り出しの指定（job.js）を作る → {動画: (人, 何回目)}"""
    G, J = {}, {}; s, e, st = c["start"], c["end"], c["step"]; ok = lambda k, n: (B / f"cap/{k}-{n}.webp").exists()
    X = lambda k, n, q, a, d, m, o: f'{{name:"{k}-{n}",j0:{q["j0"]},times:G.T({a},{a + d * (m - 1)},{d}),sheets:{json.dumps(o)}}}'
    for k, q in c["people"].items():
        if q.get("skip") or k not in SC: continue
        L = []
        if not SC[k]:
            if not ok(k, "1.f"): d = tick(e - s, 24); L = [X(k, "1", q, s, d, 24, dict(f=dict(crop=[0, 0, 1, 1], w=960, cols=4)))]
        else:
            o = plan(SC[k], c); clk = o.pop("c", None); need = {n: v for n, v in o.items() if not ok(k, "2." + n)}; q.setdefault("crop", {})
            if clk and not ok(k, "2c.c"): d = tick(e - s); q["cj0"], q["ct"], q["crop"]["c"] = q["j0"], [s, d], clk["crop"]; L.append(X(k, "2c", q, s, d, 60, dict(c=clk)))
            if need:
                if len(need) == len(o): m = 30 if q.get("near") else 60; q["t0"], q["n"] = s - m, (e - s + 2 * m) // st + 1; q["tp"] = q["t0"]  # 時計がまだ合っていない人は、前後を長めに撮る
                q["crop"].update({n: v["crop"] for n, v in need.items()}); L.append(X(k, "2", q, q["t0"], st, q["n"], need))
        if L: G[q["video"]], J[q["video"]] = L, (k, 1 if not SC[k] else 2)
    if G: (B / "cap/job.js").write_text((H / "capture_inline.js").read_text().rstrip().removesuffix("'ok'") + "\nwindow.GJ={" + ",\n".join(f'"{v}":[{",".join(L)}]' for v, L in G.items()) + "};'ok'")
    return J


def away(*F):
    """古くなった結果をどける（消さずに .old を付ける）"""
    for f in F:
        if f.exists(): f.replace(f.with_name(f.name + ".old"))


def redo(B, c, k, q, S):
    """screens.json が書きかわった人の、関係する結果だけをどける。場所が、撮ってある範囲に入っていれば、撮り直さない"""
    now = {n: v for n, v in S.items() if n not in ("ok", "note", "skip")}; old = q.get("screen")
    if old == now: return
    q["screen"] = now
    if old is None: return
    C, o = q.get("crop", {}), plan(S, c); flat = lambda v: v if v and not isinstance(v[0], (int, float)) else [[-1e9, v]] if v else []
    for n, name, f in (("z", "map", "2.z"), ("c", "clock", "2c.c")):
        if n in C and [now.get(name), now.get("changes")] != [old.get(name), old.get("changes")]:
            P, L = sc.pieces(S, name, when(c)), flat(C[n])
            if len(P) != len(L) or any((i and abs(a[0] - b[0]) > 0.1) or not sc.inside(a[1], b[1], name) for i, (a, b) in enumerate(zip(P, L))): away(*(B / "cap").glob(f"{k}-{f}.*[ab]")) if P else None
    for n, name in (("a", "alt"), ("d", "down")):
        if n in C and (n not in o or o[n]["crop"] != C[n]): away(*(B / "cap").glob(f"{k}-2.{n}.*[ab]"))
    ch = {n for n in {*now, *old} if now.get(n) != old.get(n)}
    if ch & {"map", "hide", "changes", "bad", "aspect"}: away(B / f"auto/{k}.json", B / f"auto/{k}.postal.json", B / f"measured/{k}.json"); q.pop("map", None)
    if ch & {"clock", "sync", "clock_add", "changes"}: q.pop("clock", None)
    q.pop("down", None); say(f"{q['name']}: 見取り図の {'・'.join(sorted(ch))} が変わったので、関係する所をやり直す")


def look(z):
    """1回目の画像 → 場所の下書き（ミニマップの枠・時計）と、見る人に渡す絵"""
    k, B, c, q = z; C = rd.sheet(f"{B}/cap/{k}-1.f.webp"); d = tick(c["end"] - c["start"], 24); R = [c["start"] + d * i for i in range(len(C))]; I = [i for i, v in enumerate(C) if v.mean() > 12]; L = [C[i] for i in I]
    if len(L) < 6: return k, None, None, "黒い絵ばかり", None
    h = rd.hud(L, codes(c["postals"]) if Path(c["postals"]).exists() else None); m = [round(100 * v, 1) for v in (h[0][0], h[0][1], h[0][0] + h[0][2], h[0][1] + h[0][3])] if h else None; J = I[:: max(1, len(I) // 6)]; t = rd.clock_find([R[i] for i in J], [C[i] for i in J], c["day"]); note = []
    if not h or (Path(c["postals"]).exists() and not h[2]): note.append("map unsure")
    if m:  # 途中で枠の場所が変わっていないか：3つに分けて、線の残り方を比べる
        g = [v * C[0].shape[1] / 100 if i % 2 == 0 else v * C[0].shape[0] / 100 for i, v in enumerate(m)]; w = [float(rd.frame_score(E, round(g[0]), [round(g[1])], round(g[2]), [min(round(g[3]), C[0].shape[0] - 1)])[0]) if (E := rd.edges(q, C[0].shape[1])) else 0 for q in (L[: len(L) // 3], L[len(L) // 3 : -len(L) // 3], L[-(len(L) // 3) :])]
        if min(w) < 0.35 * max(w): note.append("layout may change")
    if not t: note.append("no clock found")
    return k, m, t, " / ".join(note), (L[len(L) // 2], sc.still(L))


def first(z):
    """1回目の画像から、時計のずれをだいたい合わせる（2回目の撮り直しを減らすため）"""
    k, B, c, q, S = z; C = rd.sheet(f"{B}/cap/{k}-1.f.webp"); d = tick(c["end"] - c["start"], 24); P = sc.pieces(S, "clock", when(c)); r = []
    for i, v in enumerate(C):
        t = c["start"] + d * i; x, y, w, h = sc.wide([b for u, b in P if u <= t][-1], "clock"); H_, W_ = v.shape[:2]; v = v[round(y * H_) : round((y + h) * H_), round(x * W_) : round((x + w) * W_)]; r.append((t, rd.clock_read([cv2.resize(v, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)])[0]))
    return k, rd.clock_lag(r, c["day"], S.get("clock_add", 0))


def clock(z):
    """2回目の時計の画像 → ずれ（全体, 前半, 後半）"""
    k, B, c, q, S = z; C = rd.sheet(f"{B}/cap/{k}-2c.c.webp"); s, d = q["ct"]; P = sc.pieces(S, "clock", when(c)); K = q["crop"]["c"]; K = K if isinstance(K[0], list) else [[-1e9, K]]; r = [None] * len(C)
    for j, (u, b) in enumerate(P):
        x, y, w, h = K[j][1]; I = [i for i in range(len(C)) if u <= s + d * i < (P[j + 1][0] if j + 1 < len(P) else 1e9)]; t = [(b[0] / 100 - x) / w, (b[1] / 100 - y) / h, (b[2] / 100 - x) / w, (b[3] / 100 - y) / h]
        for i, v in zip(I, rd.clock_read([C[i] for i in I], t)): r[i] = v
    r = [(s + d * i, v) for i, v in enumerate(r)]; f = lambda v: rd.clock_lag(v, c["day"], S.get("clock_add", 0)); return k, f(r), f(r[:30]), f(r[30:])


def cut(k, B, c, q, S):
    """広めに撮ったミニマップを、線に合わせてぴったりに切り直す（<id>-2.map）。使えない時間は黒にする → (番地を読む絵, 模様を照らす絵, 枠と線の強さ, 読めた番地の数)。隠れている所（hide）は、模様のほうだけ青で塗る。番地は見えている文字だけ読めばよいので、塗らない"""
    Z = rd.sheet(f"{B}/cap/{k}-2.z.webp"); W = when(c); K = q["crop"]["z"]; K = K if isinstance(K[0], list) else [[-1e9, K]]; P = sc.pieces(S, "map", W); tp = lambda i: q["tp"] + c["step"] * i; out, low = [None] * len(Z), [None] * len(Z); info = []; size = None; bad = [(W(v[0]) - 0.1, W(v[1]) + 0.1) for v in S.get("bad") or ()]
    f = rd.sheet(f"{B}/cap/{k}-2.f.webp")[0].shape; full = f[1] / f[0]
    for j, (u, b) in enumerate(P):
        x, y, w, h = K[j][1]; I = [i for i in range(len(Z)) if u <= tp(i) < (P[j + 1][0] if j + 1 < len(P) else 1e9)]; ch, cw = Z[0].shape[:2]
        if not I: continue
        g = [(b[0] / 100 - x) / w * cw, (b[1] / 100 - y) / h * ch, (b[2] / 100 - x) / w * cw, (b[3] / 100 - y) / h * ch]; px = (w * full / cw) / (h / ch); me = (g[2] - g[0]) * px / (g[3] - g[1]); asp = S.get("aspect") or (1.38 if abs(me / 1.38 - 1) < 0.15 else me); L = [Z[i] for i in I if Z[i].mean() > 12] or [Z[I[0]]]
        G = [sc.covered(b, sc.hides(S, tp(i), W)) for i in I]; few = min(G, key=len); L = [Z[i] for i, e in zip(I, G) if e == few and Z[i].mean() > 12] or L  # 隠れた辺がいちばん少ないコマで合わせる
        r, line = rd.snap(L[:: max(1, len(L) // 60)], g, asp, 0.025 if asp == 1.38 or S.get("aspect") else 0.05, px, few)
        if line < 4: r = g  # 線がはっきりしない所は、書いてある場所をそのまま使う
        size = size or (320, round(320 * (r[3] - r[1]) / px / (r[2] - r[0]))); M = cv2.getAffineTransform(np.float32([[r[0], r[1]], [r[2], r[1]], [r[0], r[3]]]), np.float32([[0, 0], [size[0], 0], [0, size[1]]])); box = [round(100 * (x + r[0] / cw * w), 2), round(100 * (y + r[1] / ch * h), 2), round(100 * (x + r[2] / cw * w), 2), round(100 * (y + r[3] / ch * h), 2)]
        for i in I:
            v = cv2.warpAffine(Z[i], M, size, flags=cv2.INTER_AREA if r[2] - r[0] > 330 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            v = v * 0 if any(p <= q["t0"] + c["step"] * i <= e for p, e in bad) else v; out[i], v = v, v.copy()
            for a in sc.hides(S, tp(i), W): v[max(0, round((a[1] - box[1]) / (box[3] - box[1]) * size[1])) : max(0, round((a[3] - box[1]) / (box[3] - box[1]) * size[1])), max(0, round((a[0] - box[0]) / (box[2] - box[0]) * size[0])) : max(0, round((a[2] - box[0]) / (box[2] - box[0]) * size[0]))] = (255, 0, 0)  # 照合に使わない青
            low[i] = v if out[i].any() else out[i]
        info.append([box, line])
    blank = np.zeros((size[1], size[0], 3), np.uint8); out, low = ([blank if v is None else v for v in L] for L in (out, low)); n = rd.count_codes([v for v in out if v.max() > 20] or out, codes(c["postals"])); return out, low, info, n


def put(f, C, cols):
    h, w = C[0].shape[:2]; V = C + [np.zeros_like(C[0])] * (-len(C) % cols); cv2.imwrite(f"{f}.webp", np.vstack([np.hstack(V[i : i + cols]) for i in range(0, len(V), cols)]), [cv2.IMWRITE_WEBP_QUALITY, 95]); Path(f"{f}.meta").write_text(f"{w},{h},{cols},{len(C)}")


def measure(z):
    """2回目の画像 → 位置（模様）・ダウン・高度"""
    k, B, c, q, S = z; o = Path(B) / "auto"; o.mkdir(exist_ok=True); f = o / f"{k}.json"; r = {}; cap = Path(B) / "cap"
    if (cap / f"{k}-2.z.webp").exists() and S.get("map") and not f.exists():
        m = f"{B}/cap/{k}-2.map"
        if "crop" in q: C, L, r["map"], r["codes"] = cut(k, B, c, q, S); put(m, C, 8)
        else: C = L = rd.sheet(f"{B}/cap/{k}-2.z.webp"); put(m, C, 8)  # 枠ぴったりに撮ってある画像
        h = round(100 * C[0].shape[0] / C[0].shape[1]); put(f"{B}/cap/{k}-2.m", [cv2.resize(v, (100, h), interpolation=cv2.INTER_AREA) for v in L], 12)  # 照合は横100pxで行う
        b = ["--atlas", c["atlas"], "--sheet", f"{B}/cap/{k}-2.m.webp", "--t0", q["t0"], "--step", c["step"], "--cams", "FHC", "--patch", c["patch"], *area(c), "--workers", 2, "--out", f]; R = json.load(open(c["replay"])) if Path(c.get("replay") or "").is_file() else dict(tracks=[])
        fb = any(t["streamerSlug"] == q.get("slug") and any(c["start"] - 60 <= p[0] + c["fb_shift"] <= c["end"] + 60 for p in t["points"]) for t in R["tracks"]); run("track_guided.py", *b, "--replay", c["replay"], "--slug", q["slug"], "--fb-shift", c["fb_shift"], *(["--hole", *c["hole"]] if c.get("hole") else [])) if fb else run("track_minimap.py", *b, "--cell", f"100x{h}", "--cols", 12, "--rows", 999, "--n", len(C))
    if S.get("down"): d = rd.down_words(rd.sheet(f"{B}/cap/{k}-2.d.webp"), S["down"]["words"]); on, sc_ = d >= 0.6, 1
    elif "down" in S: on, sc_ = [], 1  # null = ダウンを探さない
    elif p := next((p for p in (Path(B) / "down.json", H.parent / "assets/ui" / c["down"]) if p.exists()), None): d, sc_ = rd.down_score(rd.sheet(f"{B}/cap/{k}-2.f.webp", gray=True), json.load(open(p))["strip"]); on = d > 0.38
    else: print(f"{k}: ダウンの帯の手本（assets/ui/{c['down']}）が無いので、ダウンは探さない"); on, sc_ = [], 1  # 手本は配信の画面から作った物なので、リポジトリには入れていない
    r["down"], r["bar"] = [[q["t0"] + c["step"] * a, q["t0"] + c["step"] * b] for a, b in rd.spans(on)], sc_
    if (cap / f"{k}-2.a.webp").exists() and S.get("alt"):
        w, h, cols, n = (cap / f"{k}-2.a.meta").read_text().split(",")[:4]; x, y, cw, ch = q["crop"]["a"]; b = S["alt"]; g = Path(B) / "measured" / f"{k}.alt.json"; g.parent.mkdir(exist_ok=True)
        run("altimeter.py", "--sheet", cap / f"{k}-2.a.webp", "--cell", f"{w}x{h}", "--cols", cols, "--rows", 999, "--n", n, "--t0", q["t0"], "--step", c["step"], "--center", ((b[0] + b[2]) / 200 - x) / cw, ((b[1] + b[3]) / 200 - y) / ch, "--radius", (b[2] - b[0]) / 200 / cw, "--out", g); r["alt"] = {int(i): v for i, v in json.load(open(g))["alt"].items()}
    return k, r


def watch(z):
    """仲間の画面を見ている間のコマ番号 [[最初, 最後], …]"""
    k, B = z; return k, [[a, b] for a, b in rd.spans(rd.watching(rd.sheet(f"{B}/cap/{k}-2.f.webp")), 2, 1)]


def unwatch(B, k, q):
    """見ている間の位置は、相手のもの。本人の測定（measured）から外して、auto/<id>.watch.json へ移す"""
    f = B / f"measured/{k}.json"; M = json.loads(f.read_text()); W = {i: v for i, v in M["P"].items() if any(a <= int(i) <= b for a, b in q["watch"])}
    if W: (B / f"auto/{k}.watch.json").write_text(json.dumps(dict(P=W))); M["P"] = {i: v for i, v in M["P"].items() if i not in W}; f.write_text(json.dumps(M))


def pick(P, n, t0, c, down):
    """番地で確かめるコマ：乗り物で動くコマ、測れなかったコマ、前後から外れたコマ、止まっている徒歩は4つに1つ"""
    o = []; I = sorted(int(i) for i, v in P.items() if v[0] >= 0.5)
    for i in range(n):
        if not c["start"] - 10 <= t0 + c["step"] * i <= c["end"] + 10: continue
        p, q = [j for j in I if j < i][-1:], [j for j in I if j > i][:1]; v = P.get(str(i)); a, b = (P[str(p[0])] if p else None), (P[str(q[0])] if q else None)
        if v and v[0] >= 0.5:
            off = a and b and math.dist(v[1:3], [(a[z] * (q[0] - i) + b[z] * (i - p[0])) / (q[0] - p[0]) for z in (1, 2)]) > 25
            if v[4] != "F" or off or i % 4 == 0: o.append(i)
        elif not (a and b and a[4] == b[4] == "F" and math.dist(a[1:3], b[1:3]) < 25): o.append(i)
    return o


def postal(z):
    """番地で読み直して、模様の結果と突き合わせる"""
    k, B, c, q, w = z; o = Path(B) / "auto"; M = o / f"{k}.json"; out = o / f"{k}.postal.json"; P = json.load(open(M)); n = [v[4] for v in P["P"].values() if v[0] >= 0.5]; cams = "CF" + "H" * (n.count("H") > 2 or bool(q.get("alt")))  # ヘリの見え方は、乗っていそうな人だけ試す（遅くなるので）
    C = rd.sheet(f"{B}/cap/{k}-2.map.webp"); I = q.get("pick") or pick(P["P"], len(C), q["t0"], c, q["down"]); f = Path(B) / f"cap/{k}-pick.webp"
    I = [i for i in I if i < len(C) and C[i][:, :, 1].max() > 20]
    if not I: (Path(B) / f"measured/{k}.json").write_text(json.dumps(P)); return k, "番地で読むコマなし"
    if not out.exists():
        put(f.with_suffix(""), [C[i] for i in I], 8)
        run("postal.py", "--postals", c["postals"], "--sheet", f, "--index", ",".join(map(str, I)), "--t0", q["t0"], "--step", c["step"], "--atlas", c["atlas"], "--check", M, "--out", out, *area(c), "--patch", c["patch"], "--cams", cams, "--workers", w)
    return k, run("merge_postal.py", "--measured", M, "--postal", out, "--index", ",".join(map(str, I)), "--step", c["step"], "--strict", 0.7, "--out", Path(B) / f"measured/{k}.json")


def rough(B, c, P):
    """粗い記録（replay.json）を、測れなかった所の補いにする。測れた人どうしを比べて、記録の遅れも決める → {画面から測れていない人: 点}"""
    if not Path(c.get("replay") or "").is_file(): return {}
    R = {t["streamerSlug"]: [(p[0] + c["fb_shift"], p[1], p[2]) for p in t["points"] if c["start"] - 90 <= p[0] + c["fb_shift"] <= c["end"] + 90] for t in json.load(open(c["replay"]))["tracks"]}; best = []
    for sh in range(-30, 31, 2):
        d = [min(math.dist(q, p[1:]), 80) for k, L in P.items() for p in R.get(c["people"][k].get("slug"), ()) if (q := sp.at(L, [v[0] for v in L], p[0] + sh))]
        if len(d) > 20: best.append((sum(d) / len(d), sh))
    sh = min(best)[1] if best else -10; o = {}; no = {k for k, q in c["people"].items() if q.get("skip") or len(P.get(k, ())) < 0.1 * (c["end"] - c["start"]) / c["step"]}

    def smooth(L):  # 瞬間移動する点を除く：75m/s以下でつながる、いちばん長い並びだけを残す
        n = [1] * len(L); b = [-1] * len(L)
        for i, p in enumerate(L):
            for j in range(max(0, i - 40), i):
                if math.dist(L[j][1:], p[1:]) <= 75 * (p[0] - L[j][0]) + 30 and n[j] + 1 > n[i]: n[i], b[i] = n[j] + 1, j
        i = max(range(len(L)), key=n.__getitem__, default=-1); r = []
        while i >= 0: r.append(L[i]); i = b[i]
        return r[::-1]
    for k, q in c["people"].items():
        L = smooth([(round(t + sh, 1), x, y) for t, x, y in R.get(q.get("slug"), ()) if not any(q["t0"] + c["step"] * a - 5 <= t + sh <= q["t0"] + c["step"] * b + 5 for a, b in q.get("watch", ()))])  # 粗い記録も配信の画面から作られているので、仲間の画面を見ていた間は使わない
        if k not in no: (B / f"measured/{k}.rough.json").write_text(json.dumps(L))
        elif len(L) > 5:  # 録画を見られない人は、粗い記録だけで出す（一致度 0）
            v = [math.dist(a[1:], b[1:]) / max(1, b[0] - a[0]) for a, b in zip(L, L[1:])]; t0 = c["start"] - 120; q["rough_t0"] = t0; o[k] = [(t, x, y, "C" if max(v[max(0, i - 1) : i + 1]) > 5 else "F", 0) for i, (t, x, y) in enumerate(L)]
            (B / f"measured/{k}.json").write_text(json.dumps(dict(rough=True, P={str(round(t - t0)): [0, x, y, 0, m] for t, x, y, m, _ in o[k]})))
    say(f"粗い記録の遅れ {-sh}秒（{'測れた位置といちばん重なるずれ' if best else '測れた点が少ないので、いつもの値'}）。画面から測れていない{len(o)}人は粗い記録だけで置く"); return o


def shift(q, j0):
    """時計合わせの結果を入れる。動画のどこを撮ったかは変わらないので、撮った時刻のほうをずらす"""
    if "t0" in q: q["t0"] = round(q["t0"] + q["j0"] - j0, 2)
    q["j0"] = round(j0, 2)


def settle(a, B, c, ex):
    """見取り図を読み、足りない下書きと見る絵を作り、時計を合わせる → {人: 見取り図（まだ見ていない人は None）}, 進められない人"""
    Q = c["people"]; SC, RAW = sc.load(B, Q); has = lambda k, n: (B / f"cap/{k}-{n}.webp").exists(); live = lambda: [k for k, q in Q.items() if not q.get("skip")]
    for k, S in SC.items():
        if S and S.get("skip"): Q[k]["skip"] = S["skip"]
    G = []
    for k, m, t, note, v in ex.imap(look, [(k, str(B), c, Q[k]) for k in live() if has(k, "1.f") and not Q[k].get("looked")]):
        q = Q[k]
        if note == "黒い絵ばかり": away(B / f"cap/{k}-1.f.webp", B / f"cap/{k}-1.f.meta"); say(f"!! {q['name']}: 1回目の絵がほとんど真っ黒。撮り直してください"); continue
        q["looked"] = True; g = {"map": m, "clock": t} | ({"note": note} if note else {}); RAW[k] = {**g, **RAW.get(k, {})}; G.append((k, f"{k}   red=map {m}  cyan=clock {t}   {note}", *v, [(m, (60, 60, 255)), (t, (255, 255, 0))]))
    for i in range(0, len(G), 2): n = B / f"cap/look-{'+'.join(g[0] for g in G[i : i + 2])}.jpg"; sc.board(n, [g[1:] for g in G[i : i + 2]]); say("見る絵：", n)
    if G: sc.save(B, RAW); SC, _ = sc.load(B, Q)
    hold = {}
    for k in live():
        S = SC[k]
        if not S or not (S.get("ok") or a.auto): SC[k] = None; continue
        if "map" not in S: hold[k] = "map（ミニマップの枠。無ければ null）が書いてありません"
        elif not S.get("clock") and not S.get("sync"): hold[k] = '時計の場所（clock）も、時刻の手がかり（sync: [["動画の 1:23:45", "そのときの本当の時刻 20:35:10"]]）もありません'
        else: redo(B, c, k, Q[k], S)
    W = when(c); act = [k for k in live() if SC[k] and k not in hold]
    for k in act:
        q, S = Q[k], SC[k]
        if "clock" in q or S.get("clock") or not S.get("sync"): continue
        v = sorted(T(p) - W(t) for p, t in S["sync"]); m = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2; shift(q, m); q["clock"], q["near"] = [-0.5, 0.5, len(v), len(v)], True; say(f"{q['name']}: 書いてある時刻の手がかり {len(v)}個から j0 {q['j0']}")
        if v[-1] - v[0] > 2: q.setdefault("warn", {})["clock"] = f"時刻の手がかりどうしが {v[-1] - v[0]:.0f}秒 食い違う"; say("  !!", q["warn"]["clock"])
    for k, l in ex.imap_unordered(first, [(k, str(B), c, Q[k], SC[k]) for k in act if SC[k].get("clock") and has(k, "1.f") and not {"near", "clock"} & set(Q[k]) and not has(k, "2.f")]):
        if l and l[2] >= 5 and l[2] >= 0.6 * l[3]: q = Q[k]; shift(q, q["j0"] + (l[0] + l[1]) / 2); q["near"] = [round((l[0] - l[1]) / 2, 2), round((l[1] - l[0]) / 2, 2), l[2], l[3]]; say(f"{q['name']}: 1回目の絵の時計で、だいたい合わせた（{l[2]}/{l[3]}コマ、幅{l[1] - l[0]:.0f}秒）")
    for k, l, u, v in ex.imap_unordered(clock, [(k, str(B), c, Q[k], SC[k]) for k in act if SC[k].get("clock") and has(k, "2c.c") and "clock" not in Q[k] and "ct" in Q[k]]):
        q = Q[k]; w = q.setdefault("warn", {}); w.pop("clock", None)
        if not l or l[2] < 6:
            if isinstance(q.get("near"), list): q["clock"] = q["near"]; w["clock"] = f"2回目の時計を読めなかったので、1回目の絵の時計（幅{q['near'][1] - q['near'][0]:.0f}秒）を使った"; say(f"!! {q['name']}: {w['clock']}")
            else: hold[k] = f"時計を読めたのは {l[2] if l else 0}/60 コマだけ。clock の場所を直すか（何かが重なっているなら「時:分」だけを囲む）、clock を null にして sync を書いてください"
            continue
        if isinstance(q.get("near"), list) and (o := round((l[0] + l[1]) / 7200) * 3600): l, u, v = ([r[0] - o, r[1] - o, *r[2:]] if r else r for r in (l, u, v)); say(f"!! {q['name']}: 2回目の時計が、1回目の絵の時計と {o // 3600:+d}時間 違う。時の数字の読み違いとみなして、分だけを使った")
        shift(q, q["cj0"] + (l[0] + l[1]) / 2); q["clock"] = l; say(f"{q['name']}: 時計のずれ {l[0]:+.1f}〜{l[1]:+.1f}秒（{l[2]}/{l[3]}コマ一致）→ j0 {q['j0']}")
        if l[1] - l[0] > 2.5: w["clock"] = f"時計のずれを {l[1] - l[0]:.0f}秒の幅でしか決められなかった（読めたコマが少ない）"
        if u and v and min(u[2], v[2]) >= 6 and max(u[0], v[0]) - min(u[1], v[1]) > 3: w["clock"] = "前半と後半で時計のずれが違う（配信が途中で飛んでいるか、時計の場所が変わっている）"
        if "clock" in w: say("  !!", w["clock"])
        if has(k, "2.f") and (q["t0"] > c["start"] + 5 or q["t0"] + c["step"] * (q["n"] - 1) < c["end"] - 5): away(*(B / "cap").glob(f"{k}-2.[zfad].*[ab]"), B / f"auto/{k}.json", B / f"measured/{k}.json"); q["near"] = True; q.pop("down", None); q.pop("watch", None); say("  !! 動画の開始時刻が大きく違っていたので、2回目を撮り直してください")
    for k, v in hold.items(): say(f"!! {Q[k]['name']}（{k}）: {v}")
    return SC, hold


def go(a):
    f, c = load(a.scene); B = f.parent; (B / "cap").mkdir(exist_ok=True); (B / "measured").mkdir(exist_ok=True); Q = c["people"]
    if a.from_dir:  # 同じフォルダに残っている、前の場面の切り出しは取り込まない（人の ID は場面をまたいで同じなので、混ざる）
        s = B / "cap/.seen"; old = {g.name for g in Path(a.from_dir).expanduser().glob("*.txt") if g.stat().st_mtime < getattr(B.stat(), "st_birthtime", B.stat().st_ctime)}; s.write_text("\n".join(sorted(old | set(s.read_text().split("\n") if s.exists() else ()))))
    for d, pat in ((a.from_dir, "gta-*.txt"), (a.from_dir, "mcp-Claude_Browser-*.txt"), (str(B / "cap"), "gta-*.txt")):
        if d: say(run("import_sheets.py", Path(d).expanduser(), B / "cap", pat, ",".join(k + "-" for k in Q)).strip() or f"{d} の {pat}: 新しい画像なし")
    has = lambda k, n: (B / f"cap/{k}-{n}.webp").exists() and (B / f"cap/{k}-{n}.meta").exists()  # 撮り直しになった人は .meta だけがどけてある
    for g in [*(B / "cap").glob("*-[12].[fz].webp")]:  # 広告や読み込み中を撮ってしまった、中身のない画像は使わない
        if g.with_suffix(".meta").exists() and g.stat().st_size / (lambda w, h, _, n: w * h * n)(*map(int, g.with_suffix(".meta").read_text().split(",")[:4])) < 0.004: away(g); say(f"!! {g.name}: 中身がほとんど無い画像なので、使わない。切り出しをやり直す")
    with mp.get_context("spawn").Pool(a.workers) as ex:
        SC, hold = settle(a, B, c, ex); keep(f, c); J = jobs(B, c, {k: SC[k] for k in Q if k not in hold}); keep(f, c)
        R = [k for k, q in Q.items() if not q.get("skip") and SC[k] and k not in hold and "clock" in q and all(has(k, "2." + n) for n in plan(SC[k], c) if n != "c" and (n != "a" or "crop" in q))]
        for k in [*R]:  # 絵の枚数が、頼んだ枚数と違うなら、始まりの時刻も違う（全部の位置と出来事が、同じ秒だけずれる）
            if (n := int((B / f"cap/{k}-2.z.meta").read_text().split(",")[3])) != Q[k]["n"]: R.remove(k); say(f"!! {Q[k]['name']}（{k}）: 切り出しは {n}枚なのに、{Q[k]['n']}枚のつもりになっている。何秒目から撮った絵かを確かめて、auto.json の t0・tp・n を直してください")
        for k, r in ex.imap_unordered(measure, [(k, str(B), c, Q[k], SC[k]) for k in R if "down" not in Q[k]]):
            q = Q[k]; q.update(r); w = q.setdefault("warn", {}); w.pop("map", None)
            say(f"{q['name']}: 位置を照合。" + (f"枠 {' → '.join(str(v[0]) for v in q['map'])}（番地{q['codes']}個）" if r.get("map") else "") + f" ダウン {[tuple(map(sp.HM, v)) for v in q['down']] or 'なし'}" + (f" 高度計 {len(q['alt'])}コマ" if q.get("alt") else ""))
            if r.get("map") and not q["codes"]: w["map"] = "枠の中に番地を1つも読めなかった。screens.json の map が違うかもしれない"
            if r.get("map") and min(v[1] for v in q["map"]) < 4: w["map"] = w.get("map", "") + "枠の線がはっきりしないので、書いてある場所をそのまま使った"
            if "map" in w: say("  !!", w["map"])
            keep(f, c)
        L = [k for k in R if (B / f"auto/{k}.json").exists() and (not (B / f"measured/{k}.json").exists() or '"rough"' in (B / f"measured/{k}.json").read_text())]
        for k, s in ex.imap_unordered(postal, [(k, str(B), c, Q[k], 3 if len(L) == 1 else 2) for k in L]):
            say(f"{Q[k]['name']}: {s.splitlines()[0]}"); (B / f"auto/{k}.log").write_text(s)
        for k, r in ex.imap_unordered(watch, [(k, str(B)) for k in R if "watch" not in Q[k]]):
            Q[k]["watch"] = r
            if r: say(f"{Q[k]['name']}: 仲間の画面を見ている間は、本人の位置として使わない {[(sp.HM(Q[k]['t0'] + c['step'] * a), sp.HM(Q[k]['t0'] + c['step'] * b)) for a, b in r]}")
        for k in R:
            if Q[k]["watch"] and (B / f"measured/{k}.json").exists(): unwatch(B, k, Q[k])
        keep(f, c)
    if eye := [k for k in Q if not SC[k] and has(k, "1.f") and not Q[k].get("skip")]: say(f"\n次にすること：{len(eye)}人（{' '.join(eye)}）の {B / 'cap'}/look-*.jpg を見て、{B / 'screens.json'} の場所を直し、\"ok\": true を付けて、もう一度 go。見ずに進めるなら go --auto")
    if J: say(f"\n次にすること：{len(J)}人ぶんの切り出し。配信ページ（1080p）を開いて、開発者ツールのコンソールに {B / 'cap/job.js'} の中身を貼り、G.auto() を実行。G.msg が「終わり」になったら G.save()。保存したファイルを {B / 'cap'} に入れて、もう一度 go")
    for v, (k, n) in J.items(): q = Q[k]; say("  ", q["name"], {"youtube": f"https://www.youtube.com/watch?v={v}", "twitch": f"https://www.twitch.tv/videos/{v}"}.get(q["platform"], v), f"（{n}回目）")
    if not R: return
    P = {}
    for k in R:
        if not (B / f"auto/{k}.json").exists(): continue  # ミニマップが無い人は、粗い記録だけ
        M = json.load(open(B / f"measured/{k}.json"))["P"]; P[k] = sorted((Q[k]["t0"] + c["step"] * int(i), v[1], v[2], v[4], v[0]) for i, v in M.items() if v[0] >= 0.5)
    P = {k: v for k, v in P.items() if v}
    for k, (sh, w) in sp.retime(P, {k: q["clock"][1] - q["clock"][0] for k in P if (q := Q[k]).get("clock") and q["clock"][1] - q["clock"][0] > 2.5}).items():
        q = Q[k]; m = sum(q["clock"][:2]) / 2; q["t0"] += sh; q["j0"] = round(q["j0"] - sh, 1); q["clock"] = [m - sh, m - sh, *q["clock"][2:]]; P[k] = [(p[0] + sh, *p[1:]) for p in P[k]]; q["down"] = [[u + sh, v + sh] for u, v in q["down"]]; say(f"{q['name']}: 時計の幅が広いので、{Q[w]['name']}さんとの重なりで {sh:+.1f}秒 直した"); q.setdefault("warn", {})["clock"] = f"時計の幅が広いので、同じ車とみなした{Q[w]['name']}さんに合わせて {sh:+.1f}秒 動かした。両方の画面を見て、別の車（追いかけているだけ）なら、t0 を {-sh:+.1f}秒・j0 を {sh:+.1f}秒 して戻す"
    for k in R:
        n = (c["end"] - c["start"]) / c["step"]; m = sum(c["start"] <= p[0] <= c["end"] for p in P.get(k, ()))
        if m < 0.4 * n: Q[k].setdefault("warn", {})["few"] = f"位置を読めたのは {m / n:.0%} だけ。" + ("ミニマップの場所（screens.json の map）が違うか、何かに隠れているかもしれない（hide）" if SC[k].get("map") else "ミニマップが無い")
        else: Q[k].setdefault("warn", {}).pop("few", None)
    P |= rough(B, c, P); keep(f, c); txt, ST, see = sp.draft(c, P); S = B / "spec.py"; D = B.parent / "data.js"
    if not S.exists() or "\nAUTO = True" in S.read_text(): S.write_text(txt)
    else: say("spec.py は人が直しているので、上書きしません")
    log = run("solve_tracks.py", a.scene)
    if not D.exists() or D.read_text().startswith("// auto.py が作った下書き"): D.write_text(sp.data_js(c, P, ST, None))
    if not (B.parent / "map.js").exists(): (B.parent / "map.js").write_text("".join(f"export {{ {n} }} from '../../../maps/los-santos/{g}.js';\n" for n, g in (("MASK", "mapmask"), ("TERRAIN", "terrain"), ("ROOFS", "roofs"), ("BLOCKS", "blocks"))))
    run("director.mjs", a.scene); chk = subprocess.run(["node", str(H / "check_data.mjs"), str(D)], capture_output=True, text=True).stdout.strip(); tr = json.load(open(B / "tracks.json")); W = c["end"] - c["start"]; hi = 0
    for L in tr.values(): hi += sum(max(0, v["t"] - u["t"]) for u, v in zip(L, L[1:]) if u.get("conf") == "高")
    out = [f"# 機械では決められなかった所（{len(see)}件）", "", "人か AI が、この時刻の画面を見て決める。直したら spec.py の AUTO = True を消し、data.js の1行目を消してから書きかえる。", ""] + [f"- {sp.HM(t)}  {s}" for t, s in see] + ["", "## 人ごとの警告", ""] + [f"- {q['name']}：{v}" for q in Q.values() for v in (q.get("warn") or {}).values()] + [f"- {q['name']}：画面からは測っていない（{q['skip']}）" + ("" if k in P else "。粗い記録も無いので、3D に出していない") for k, q in Q.items() if q.get("skip")] + ["", "## 経路を作ったときの警告", "", "```", log.strip(), "```", "", "## データの点検", "", "```", chk, "```"]
    (B / "review.md").write_text("\n".join(out) + "\n"); say(f"\n{len(P)}人の下書きができました。確かさ「高」の時間 {hi / W / max(1, len(tr)):.0%}。{chk.splitlines()[-1] if chk else ''}\n見直す所 {len(see)}件 → {B/'review.md'}")


def show(a):
    """1人の全部のコマ（時刻つき）と、拡大した絵"""
    f, c = load(a.scene); B = f.parent; g = B / f"cap/{a.id}-1.f.webp"; C = rd.sheet(str(g)); d = tick(c["end"] - c["start"], 24); V = [cv2.resize(v, (480, 480 * v.shape[0] // v.shape[1]), interpolation=cv2.INTER_AREA) for v in C]
    for i, v in enumerate(V): cv2.rectangle(v, (0, 0), (78, 16), (0, 0, 0), -1); cv2.putText(v, sp.HM(c["start"] + d * i), (3, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    o = B / f"cap/show-{a.id}.jpg"; cv2.imwrite(str(o), np.vstack([np.hstack(V[i : i + 4]) for i in range(0, len(V), 4)]), [cv2.IMWRITE_JPEG_QUALITY, 85]); say(o)
    if a.zoom:
        x, y, x2, y2 = a.zoom; h, w = C[0].shape[:2]; I = [i for i, v in enumerate(C) if v.mean() > 12]; Z = lambda v: (lambda q: cv2.resize(q, None, fx=(r := 900 / q.shape[1]), fy=r, interpolation=cv2.INTER_CUBIC))(v[round(y / 100 * h) : round(y2 / 100 * h), round(x / 100 * w) : round(x2 / 100 * w)]); o = B / f"cap/zoom-{a.id}.jpg"; sc.board(o, [(f"{a.id}  {x:g} {y:g} {x2:g} {y2:g}", Z(C[I[len(I) // 2]]), Z(sc.still(C)), ())], a.zoom); say(o)


def learn(a):
    f, c = load(a.scene); q = c["people"][a.id]; C = rd.sheet(f"{f.parent}/cap/{a.id}-2.f.webp", gray=True); s = rd.down_learn([v for i, v in enumerate(C) if T(a.start) <= q["t0"] + c["step"] * i <= T(a.end)]); n = f.parent / "down.json"; n.write_text(json.dumps(dict(strip=s), separators=(",", ":"))); [p.pop("down", None) for p in c["people"].values()]; keep(f, c); say(n, "を作りました。もう一度 go")



def near(a, late=26):
    """粗い記録の時刻は、いつも約26秒遅れている。位置も数十mずれるので、候補を絞るだけ。決めるのは録画の画面で"""
    f, c = load(a.scene); R = json.load(open(c["replay"])); t = when(c)(a.time); d0 = dt.datetime.fromisoformat(c["day"] + "T00:00:00+09:00"); sec = lambda z: (dt.datetime.fromisoformat(z.replace("Z", "+00:00")) - d0).total_seconds(); P = {q["streamerSlug"]: q["points"] for q in R["tracks"]}; cast = {q.get("slug") for q in c["people"].values()}; o = []
    for q in R["streamers"]:
        L = [(math.dist(p[1:3], a.at), p[0] + sec(R["startAt"]) - late, p) for p in P.get(q["streamerSlug"], ()) if abs(p[0] + sec(R["startAt"]) - late - t) <= a.sec]
        if not L or min(L)[0] > a.near: continue
        u = [(v["url"], t + 15 - sec(v["startedAt"])) for v in q["archives"] if sec(v["startedAt"]) < t and (not v.get("endedAt") or sec(v["endedAt"]) > t)]; d, s, p = min(L); o.append((d, f"{d:4.0f}m  {sp.HM(s)}  ({p[1]:.0f},{p[2]:.0f})  {q['name']}（{q.get('affiliation') or '所属なし'}{'' if q['streamerSlug'] in cast else '・場面にいない'}）  " + "  ".join(f"{k}{'&' if '?' in k else '?'}t={int(v)}s" for k, v in u)))
    say("\n".join(v for _, v in sorted(o)) or "だれもいません。--near か --sec を広げてください")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("scene"); p.add_argument("--day", required=True); p.add_argument("--from", dest="start", required=True); p.add_argument("--to", dest="end", required=True); p.add_argument("--at", type=float, nargs=2, required=True); p.add_argument("--near", type=float, default=300); p.add_argument("--files"); p.add_argument("--patch", default="none"); p.set_defaults(fn=new)
    p = sub.add_parser("show"); p.add_argument("scene"); p.add_argument("id"); p.add_argument("--zoom", type=float, nargs=4, metavar=("左", "上", "右", "下")); p.set_defaults(fn=show)
    p = sub.add_parser("go"); p.add_argument("scene"); p.add_argument("--auto", action="store_true", help="screens.json を見ずに、機械の下書きのまま進む"); p.add_argument("--from-dir"); p.add_argument("--workers", type=int, default=2); p.set_defaults(fn=go)
    p = sub.add_parser("learn"); p.add_argument("scene"); p.add_argument("id"); p.add_argument("start"); p.add_argument("end"); p.set_defaults(fn=learn)
    p = sub.add_parser("near"); p.add_argument("scene"); p.add_argument("time"); p.add_argument("at", type=float, nargs=2); p.add_argument("--near", type=float, default=200); p.add_argument("--sec", type=float, default=25); p.set_defaults(fn=near)
    a = ap.parse_args(); a.fn(a)
