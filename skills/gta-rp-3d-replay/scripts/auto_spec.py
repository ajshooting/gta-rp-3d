"""測った点から、だれとだれが同じ車に乗っていたか・どこで倒れたかを決めて、spec.py と data.js の下書きを作る部品（auto.py から使う）"""
import bisect, json, math, statistics as st

AWAY = 25      # 倒れた場所からこれだけ離れたら、運ばれ始めたとみなす (m)
SAN = lambda n: n if n.endswith(("くん", "さん", "ちゃん", "君")) else n + "さん"
HM = lambda t: f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


rough = lambda L: not any(p[4] for p in L)  # 粗い記録だけの人（一致度が全部 0）


def at(P, T, t, hole=11):
    """測った点 P=[(秒, x, y, 表示, 一致度)] の、時刻 t の位置。前後の点が hole 秒より空いていたら None"""
    i = bisect.bisect_right(T, t)
    if not 0 < i < len(T): return None
    a, b = P[i - 1], P[i]
    if b[0] - a[0] > hole: return None
    u = (t - a[0]) / (b[0] - a[0]); return a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u


def together(A, B, near=60, tight=(12, 20), slip=1.5):
    """2人が同じ乗り物で動いていた時間 [(開始, 終了, 離れの中央値, 時計の差)]。後ろを追う別の車は、離れが大きいか、何秒かずらすとぴったり重なる。slip = 時計のずれとして許す秒, tight = 離れの上限（短い間, 1分以上の間）"""
    TB = [p[0] for p in B]; S = [s / 2 for s in range(-16, 17)]; R = []; o = []
    for p in A:
        if p[3] == "F": continue
        d = [(math.dist(p[1:3], q) if (q := at(B, TB, p[0] + s)) else None) for s in S]
        if d[16] is None: continue
        ok = min(v for v in d[11:22] if v is not None) < near
        if ok:
            if R and p[0] - R[-1][-1][0][0] <= 21: R[-1].append((p, d))
            else: R.append([(p, d)])
    for g in R:
        L = sum(math.dist(u[0][1:3], v[0][1:3]) for u, v in zip(g, g[1:]))
        if len(g) < 5 or L < 250: continue
        m = [st.median([w for q in g if (w := q[1][i]) is not None] or [999]) for i in range(len(S))]; i = min(range(len(S)), key=lambda i: (m[i], abs(S[i])))
        if abs(S[i]) <= slip and m[i] < tight[g[-1][0][0] - g[0][0][0] >= 60]: o.append((g[0][0][0], g[-1][0][0], round(m[i]), S[i]))
    J = []
    for r in o:  # 同じ2人の細切れは、あいだに離れた証拠がなければつなぐ
        if J and r[0] - J[-1][1] <= 120 and sum(J[-1][1] < p[0] < r[0] and p[3] == "F" for p in A) < 3 and st.median([d for p in A if J[-1][1] < p[0] < r[0] and (q := at(B, TB, p[0] + r[3])) and (d := math.dist(p[1:3], q)) is not None] or [0]) < near: J[-1] = (J[-1][0], r[1], max(J[-1][2], r[2]), r[3])
        else: J.append(r)
    return J


def carried(P, down, k, b, xy, last, m):
    """倒れた k さんが last〜m のどこかで動かされたとき、運んだ人 → (開始, 終了, 運んだ人, 離れの中央値)。動かされている間、いちばん長くそばにいた、倒れていない人"""
    L = [p for p in P[k] if last - 20 <= p[0] <= b]; best = None
    for q in P:
        if q == k or rough(P[q]): continue
        T = [p[0] for p in P[q]]; h = [(p, d) for p in L if not any(u < p[0] < v for u, v in down.get(q, ())) and (c := at(P[q], T, p[0], 16)) and (d := math.dist(p[1:3], c)) < 35]
        if len(h) < 4 or max(math.dist(xy, p[1:3]) for p, _ in h) < 100 or min(math.dist(xy, p[1:3]) for p, _ in h) > 100: continue  # 倒れた場所と着いた先の、両方でそばにいた人だけ
        r = ((len(h), -st.median(d for _, d in h)), h[-1][0][0], q); best = max(best or r, r)
    return best and (last + 1 if m - last > 15 else m - 2, best[1], best[2], round(-best[0][1]))


def rides(P, down, loose=None):
    """全員の組から、同乗を決める → {乗せてもらった人: [[開始, 終了, 運転した人, 離れ, 決め手]]}。運転した人は、測れた点の多い人とみなす（ここは機械では確かめられない）。loose = {人: 時計の幅（秒）}"""
    ks = sorted(k for k in P if not rough(P[k])); G = []; loose = loose or {}  # 粗い記録だけの人は、重なりを見ても当てにならない
    inn = lambda k, s, e: any(p < e and q > s for p, q in down.get(k, ()))
    for i, a in enumerate(ks):
        for b in ks[i + 1 :]:
            for s, e, d, sh in together(P[a], P[b], slip=1.5 + (loose.get(a, 0) + loose.get(b, 0)) / 2):
                if not inn(a, s, e) and not inn(b, s, e): G.append((s, e, a, b, d))
    o, E = {}, {}

    def put(W, D, r):  # W が D に乗る。人どうしの向きが輪になると描けないので、輪になるなら断る
        R, new = {D}, {D}
        while new: new = {y for x in new for y in E.get(x, ())} - R; R |= new
        if W in R: return False
        E.setdefault(W, set()).add(D); o.setdefault(W, []).append([r[0], r[1], D, *r[2:]]); return True
    for k in ks:
        for a, b in down.get(k, ()):
            xy, last, m = fall(P[k], a, b)
            if xy and m < b and (r := carried(P, down, k, b, xy, last, m)): put(k, r[2], (r[0], r[1], r[3], "倒れている"))
    for s, e, a, b, d in sorted(G, key=lambda g: g[0] - g[1]):
        n = lambda k: (sum(s <= p[0] <= e for p in P[k]) // 2, len(P[k]), k); D, W = (a, b) if n(a) > n(b) else (b, a); r = (s, e, d, "測れた点の数"); put(W, D, r) or put(D, W, r)
    for W, L in o.items():  # 運転した人が、さらに別の人に乗せてもらっていたら、その人につけ替える（輪は無いので、必ず終わる）。重なりは長いほうを残す
        for r in L:
            while v := next((q for q in o.get(r[2], ()) if min(q[1], r[1]) - max(q[0], r[0]) > 0.5 * (r[1] - r[0])), None): r[2] = v[2]
        L.sort(key=lambda r: r[0] - r[1]); K = []
        for r in L:
            if all(r[1] <= q[0] or r[0] >= q[1] for q in K): K.append(r)
        o[W] = sorted(K)
    return o


def retime(P, wide):
    """時計を広い幅でしか決められなかった人（wide = {人: 幅の秒}）を、時計の確かな人と同じ車に乗っていた間の重なりで直す → {人: (足す秒, 相手)}。追いかける車だと、追う間の秒だけずれるので、相手を人が確かめる"""
    o = {}
    for k, w in wide.items():
        L = [(e - s, sh, q) for q in P if q != k and q not in wide and not rough(P[q]) for s, e, d, sh in together(P[k], P[q], slip=w / 2 + 1) if e - s >= 60]
        if L: o[k] = max(L)[1:]
    return o


def fall(P, a, b):
    """→ 倒れた場所（倒れてから40秒ほどの真ん中）, 最後にそこで測れた時刻, そこから離れて初めて測れた時刻（動かされていなければ b）"""
    n = [p for p in P if a - 1 <= p[0] <= a + 45] or [p for p in P if a - 20 <= p[0] <= a + 5]
    if not n: return None, a, b
    xy = round(st.median(p[1] for p in n), 1), round(st.median(p[2] for p in n), 1); last = a; f = [p for p in P if a <= p[0] <= b]
    for u, v in zip(f, f[1:]):
        if min(math.dist(u[1:3], xy), math.dist(v[1:3], xy)) > AWAY: return xy, last, u[0]
        if math.dist(u[1:3], xy) <= AWAY: last = u[0]
    return xy, b, b


def height(q, step, H):
    """高度計の読み → [(秒, 高さ)]。ヘリに乗っている間だけを使い、前後とかけ離れた読み違いを除く"""
    L = sorted((q["t0"] + step * int(i), z) for i, z in (q.get("alt") or {}).items() if z > 2); L = [v for v in L if any(abs(v[0] - t) <= step for t in H)]
    return [(round(t, 1), z) for i, (t, z) in enumerate(L) if len(n := [w for u, w in L[max(0, i - 2) : i + 3] if u != t and abs(u - t) <= 20]) and abs(z - st.median(n)) < 60]


def draft(cfg, P):
    """→ spec.py の本文, 人ごとの状態 {id: [(秒, 状態, 説明)]}, 人が見る所の一覧"""
    Q = cfg["people"]; S0, E0 = cfg["start"], cfg["end"]; down = {k: [tuple(d) for d in Q[k].get("down", ())] for k in P}; R = rides(P, down, {k: v[1] - v[0] for k in P if (v := Q[k].get("clock"))}); S, ST, see = {}, {}, []
    for k in P:
        if rough(P[k]): see.append((S0, f"{SAN(Q[k]['name'])}は画面から測れていない（{Q[k].get('skip') or 'まだ切り出していないか、ミニマップを読めない'}）。粗い記録だけで置いた"))
        seg, drop = [], []; rs = [r for r in R.get(k, ()) if r[1] > S0 and r[0] < E0]
        for s, e, D, d, why in rs:
            seg.append((s, e, "ride", {"with": D, "note": f"{SAN(Q[D]['name'])}の車に同乗"})); drop.append((s - 1, e + 1))
            if why != "倒れている": see.append((s, f"{SAN(Q[k]['name'])}と{SAN(Q[D]['name'])}は {HM(s)}〜{HM(e)} に同じ車（離れの中央値{d}m）。どちらが運転したかは未確認"))
            else: see.append((s, f"倒れた{SAN(Q[k]['name'])}を、{SAN(Q[D]['name'])}が {HM(s)}〜{HM(e)} に運んだ（離れの中央値{d}m。{'同じチーム' if Q[D]['team'] == Q[k]['team'] else '別のチームなので、確保とみなした'}）。担いだか車かは未確認"))
        for a, b in down[k]:
            if b < S0 or a > E0: continue
            xy, last, m = fall(P[k], a, b); by = next((r for r in rs if a - 5 < r[0] < b), None)
            if by: m = by[0]
            elif m < b: see.append((last, f"倒れた{SAN(Q[k]['name'])}は {HM(last)}〜{HM(m)} に動かされた。だれが運んだかは分からない")); m = last + 1 if m - last > 15 else m - 2
            if xy: seg.append((a, max(a + 1, m - 0.5), "lying", {"at": xy, "note": "ダウン"}))
            ST.setdefault(k, []).append((a, "down", "")); see.append((a, f"{SAN(Q[k]['name'])}のダウンは {HM(a)} ごろ（5秒きざみ）" + ("" if xy else "。倒れた場所を測れていない")))
            if by and Q[by[2]]["team"] != Q[k]["team"]: ST[k].append((by[0], "arrested", f"{SAN(Q[by[2]]['name'])}の車で運ばれる"))
        for u, v in zip(P[k], P[k][1:]):
            if not rough(P[k]) and v[0] - u[0] > 30 and math.dist(u[1:3], v[1:3]) > 60 and v[0] > S0 and u[0] < E0 and not any(s <= (u[0] + v[0]) / 2 <= e for s, e, *_ in rs) and not any(a <= (u[0] + v[0]) / 2 <= b for a, b in down[k]): see.append((u[0], f"{SAN(Q[k]['name'])}は {HM(u[0])}〜{HM(v[0])} の位置を読めていない（動き {math.dist(u[1:3], v[1:3]):.0f}m）"))
        h = [p[0] for p in P[k] if p[3] == "H" and S0 <= p[0] <= E0 and not any(s <= p[0] <= e for s, e, *_ in rs)]; al = height(Q[k], cfg["step"], h) if h else []
        if len(al) > 0.3 * len(h): see.append((h[0], f"{SAN(Q[k]['name'])}は {HM(h[0])} からヘリ。高度は、画面の高度計から機械で読んだ（{len(al)}コマ、{min(z for _, z in al):.0f}〜{max(z for _, z in al):.0f}m）"))
        elif h: see.append((h[0], f"{SAN(Q[k]['name'])}は {HM(h[0])} からヘリ。高度は測っていない（画面に針の高度計があれば、screens.json の alt にその円を書く）"))
        S[k] = {"seg": sorted(seg, key=lambda q: q[0])} | ({"drop": drop} if drop else {}) | ({"alt": al} if h and len(al) > 0.3 * len(h) else {}) | ({"min": 0, "norough": True, "ground": True} if rough(P[k]) else {})
    t0 = {k: Q[k]["rough_t0" if rough(P[k]) else "t0"] for k in P}; room = cfg.get("room")
    txt = f'''"""auto.py が作った下書き。人が直したら、先頭の AUTO = True を消す（消すと、次から上書きしない）。書き方は scripts/solve_tracks.py の先頭"""
AUTO = True
BASE_H = {int(S0 // 3600)}
START, END = {S0}, {E0}
T0 = {t0!r}
STEP = {cfg["step"]}
SEC = {set(k for k in P if rough(P[k])) or "()"}  # 粗い記録だけの人（番号 = 秒）
TIME = lambda k, n: T0[k] + (1 if k in SEC else STEP) * n
''' + (f"ROOM = {room!r}\n" if room else "") + "S = {\n" + "".join(f"    {k!r}: {v!r},\n" for k, v in S.items()) + "}\n"
    return txt, ST, sorted(see)


def data_js(cfg, P, ST, cap):
    """data.js の下書き。名前・チーム・動画・ダウンは機械で入れ、見出しや役割は空けておく"""
    Q = cfg["people"]; J = lambda v: json.dumps(v, ensure_ascii=False); hs = lambda t: f"T({int(t // 3600)}, {int(t % 3600 // 60)}, {int(t % 60)})"; day = cfg["day"].replace("-", "/"); teams = list(dict.fromkeys(q["team"] for q in Q.values())); pal = ["#e03232", "#5db6e5", "#e6c04a", "#9ad07a"]
    tid = {t: ("police" if "警察" in t else f"team{i}") for i, t in enumerate(teams)}; teams.sort(key=lambda t: tid[t] == "police"); col = {t: ("#5db6e5" if tid[t] == "police" else [c for c in pal if c != "#5db6e5"][i % 3]) for i, t in enumerate(teams)}; hm = lambda t: f"{int(t // 3600)}:{int(t % 3600 // 60):02d}"
    how = lambda k: J([f"画面からは測れていない（{Q[k].get('skip') or 'ミニマップを読めない'}）。公開されている粗い位置の記録だけで置いた"]) if rough(P[k]) else f"[`{cfg['step']}秒おきの${{MEASURED[{J(k)}]?.[1]}}コマのうち、${{MEASURED[{J(k)}]?.[0]}}コマで画面のミニマップから位置を読めた`, 'すべて機械で測ったまま。人の目では確かめていない']"
    ac = []
    for k in P:
        q = Q[k]; vod = "null" if q.get("skip") else J({"platform": q["platform"], "id": q["video"], "j0": q["j0"], "calib": "画面の時計を機械で読んだ"}); s = [{"t": 0, "state": "alive"}] + [{"t": round(t), "state": x} | ({"note": n} if n else {}) for t, x, n in ST.get(k, ())]
        ac.append(f"  {{ id: {J(k)}, name: {J(q['name'])}, team: {J(tid[q['team']])}, color: {J(col[q['team']])}, role: '', vod: {vod}, states: {J(s)}, keys: keysOf({J(k)}),\n    evidence: {how(k)} }},")
    ev = [f"  {{ t: {hs(t)}, type: 'down', title: {J(SAN(Q[k]['name']) + 'がダウン')}, src: '本人の画面（機械で検出）', actors: [{J(k)}] }}," for t, k in sorted((t, k) for k, L in ST.items() if k in P for t, x, _ in L if x == "down")]; x, y = cfg["at"]
    return f'''// auto.py が作った下書き。人が直したら、この行を消す（消すと、次から上書きしない）
import {{ T }} from '../../../viewer/helpers.js';
import {{ TRACKS, MODES, NOTES, MEASURED }} from './tracks.js';

export const SCENE = {{
  title: {J(cfg.get("title", "無題の場面"))}, meta: {{ crime: {J(cfg.get("crime", ""))}, group: {J(teams[0])}, result: '', date: {J(cfg["day"])}, time: '{hm(cfg["start"])}〜{hm(cfg["end"])}' }},
  subtitle: '{day} {hm(cfg["start"])}〜{hm(cfg["end"])} ・ 機械だけで作った下書き', dateLabel: '{day} 日本時間', start: {hs(cfg["start"])}, end: {hs(cfg["end"])}, focus: {hs(cfg["start"])}, origin: {{ x: {round(x)}, y: {round(y)} }},
}};
export const TEAMS = {J([[tid[t], t, "", col[t]] for t in teams])};
const keysOf = (id) => TRACKS[id].map((q) => {{
  const [t, m, c, n, f, ...p] = q, o = {{ t, mode: MODES[m], conf: ['高', '中', '低'][c], note: n < 0 ? undefined : NOTES[n] }};
  if (typeof p[0] === 'string') o.with = p[0]; else {{ o.x = p[0]; o.y = p[1]; o.z = p[2]; }}
  if (f & 1) o.jump = true; if (f & 2) o.hard = true; if (f & 4) o.tight = true;
  return o;
}});
export const ACTORS = [
{chr(10).join(ac)}
];
export const ROSTER = {J([{"name": q["name"], "note": q["skip"]} for k, q in Q.items() if q.get("skip") and k not in P])};
export const EVENTS = [
{chr(10).join(ev)}
];
export const KILLS = []; // だれがだれを倒したか。[倒れた時刻, 倒れた人, [倒した人], 手段, '確か' か '推定']。機械では決められないので、measure.md の「だれが倒したか」の手順で書く
export const PHASES = [{{ t: 0, text: '' }}];
export const SKIPS = [];
export const PROPS = [];
export const PLACES = {{ labels: [] }};
export const CAMERAS = [
  {{ id: 'main', name: '現場のまわり', target: [{round(x)}, {round(y)}, 40], from: [{round(x + 60)}, {round(y - 190)}, 190] }},
  {{ id: 'city', name: '街全体', target: [{round(x)}, {round(y - 260)}, 0], from: [{round(x)}, {round(y - 2060)}, 1500] }},
];
export const ABOUT = `
<p>{day} の場面を、配信の画面から<b>機械だけで</b>起こした下書きです。人の目ではまだ確かめていません。</p>
<h3>位置</h3>
<p>各配信のミニマップを{cfg["step"]}秒おきに切り出し、地図の模様と番地の数字で照らし合わせました。測れない間は、前後の点を道路に沿ってつないでいます。</p>
<h3>機械が決めたこと</h3>
<ul><li>時刻：画面のサーバーの時計を文字認識で読みました。</li><li>ダウン：画面の下に出る帯で見つけました（{cfg["step"]}秒きざみ）。</li><li>同乗：2人の動きが重なるかどうかで決めました。だれが運転したかは確かめていません。</li></ul>
<h3>地図</h3>
<p>街の形は Grand Theft Auto V（Rockstar Games）を参考にした簡易モデルです。</p>`;
'''
