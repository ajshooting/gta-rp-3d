"""模様で測った点（track_*.py）と、番地で測った点（postal.py）を、前後のつながりで突き合わせて1つにする:
  uv run merge_postal.py --measured measured/<id>.json --postal <id>.postal.json [もう1つ …] --index 12,13,… --out measured/<id>.json
- 両方が40m以内なら、その点は確か。食い違うコマは、全部の候補から「無理のない速さでつながる、いちばん確からしい並び」を選んで決める
- --index は、番地を読もうとしたコマ（シートに入れたコマ）の番号。番地で確かめられず、並びからも外れた模様だけの点は消す
- 最後に「絵を見る」に出た点は、番地で確かめられず、前後の線からも外れている。元のコマを目で見て、違えば --drop で消す
- 全画面の地図を開いた瞬間は、徒歩の表示として別の場所に合うことがある。乗り物のあいだの「徒歩」の点は軽く扱う"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json, math

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--measured", required=True); ap.add_argument("--postal", required=True, nargs="+"); ap.add_argument("--index", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--step", type=float, default=5, help="コマの間隔（秒）"); ap.add_argument("--vmax", type=float, default=72, help="乗り物の速さの上限（m/s。速い車で約70）"); ap.add_argument("--drop", default="", help="目で見て違うと分かったコマ"); ap.add_argument("--strict", type=float, default=0, help="「絵を見る」のうち、一致度がこれ未満の物を自動で消す（人が見ないとき。0.7）")
a = ap.parse_args(); nums = lambda s: {int(v) for v in s.split(",") if v}
M = json.load(open(a.measured)); Q = dict(M["P"]); N, C = {}, {}; I = nums(a.index); D = lambda p, q: math.dist(p[1:3], q[1:3])
for f in a.postal: r = json.load(open(f)); N.update(r["P"]); C.update(r["postal"])
for i in nums(a.drop): Q.pop(str(i), None); N.pop(str(i), None)
Q0 = dict(Q); both = {i for i in I if str(i) in Q and str(i) in N}; good = {i for i in both if D(Q[str(i)], N[str(i)]) < 40}; ids = sorted({int(i) for i in Q} | {int(i) for i in N})
near = lambda i: [(Q.get(str(j)) or N.get(str(j)))[4] for j in range(i - 2, i + 3) if j != i and (str(j) in Q or str(j) in N)]
K = []  # 候補：(コマ, 由来, 点, 重み)
for i in ids:
    m, n = Q.get(str(i)), N.get(str(i))
    if m: K.append((i, "模様", m, 3 if i in good else (0.9 if m[0] >= 0.7 else 0.6 if m[0] >= 0.55 else 0.35) * (0.55 if i in both else 1)))
    if n and i not in good:
        c = len(C[str(i)]["codes"]); w = (1.6 if c >= 5 else 1.2 if c == 4 else 0.4) + (0.5 if "fine" in C[str(i)] else 0); s = near(i)
        K.append((i, "番地", n, w * (0.7 if n[4] == "F" and s and s.count("F") < len(s) / 2 else 1)))
F, W = [w for *_, w in K], [-1] * len(K)
for j, (i, g, p, w) in enumerate(K):
    for q in range(max(0, j - 60), j):
        i0, g0, p0, _ = K[q]
        if i0 == i: continue
        foot = p[4] == p0[4] == "F" and i - i0 <= 2 and g == g0 == "模様"  # 番地は、車でも徒歩の見え方で読めることがある
        lim = 14 if foot else a.vmax; v = max(0, D(p, p0) - (20 if foot else 30)) / (a.step * (i - i0))
        if v <= lim and F[q] + w - 0.5 * (v / lim) ** 2 > F[j]: F[j], W[j] = F[q] + w - 0.5 * (v / lim) ** 2, q
j = max(range(len(K)), key=lambda j: F[j]); sel = {}
while j >= 0: sel[K[j][0]] = K[j][1]; j = W[j]
sw, rm, add, no = [], [], [], []
for i in ids:
    s = str(i); g = sel.get(i)
    if g == "番地": (sw if s in Q else add).append(i); Q[s] = N[s]
    elif not g and s in Q and i in I: rm.append(i); Q.pop(s)
    if s in N and g != "番地" and i not in good: no.append(i)
low = [i for i in good if str(i) in Q and Q[str(i)][0] < 0.5 <= N[str(i)][0]]
for i in low: Q[str(i)] = N[str(i)]  # 点数が低くて使っていなかったが、番地と同じ所だった
M["P"] = {str(i): Q[str(i)] for i in ids if str(i) in Q}; M["postal"] = sorted({*M.get("postal", []), *sw, *add, *low} & {int(i) for i in M["P"]}); json.dump(M, open(a.out, "w"), separators=(",", ":"))
print(f"検算 {len(both)}（40m以内 {len(good)}） / 差しかえ {len(sw)} / 消す {len(rm)} / 足す {len(add) + len(low)} / 番地のほうを使わない {len(no)}")
for t, L in (("差しかえ", sw), ("消す", rm), ("番地を使わない", no)):
    for i in L: print(f"  {t} {i}: 模様 {Q0.get(str(i))} 番地 {N.get(str(i))} {C.get(str(i), {}).get('codes', '')}")
ok = [i for i in ids if str(i) in Q and str(i) in N and Q[str(i)][0] >= 0.5]
weak = []
for i in ids:
    if str(i) in Q and str(i) not in N and Q[str(i)][0] >= 0.5 and not (Q[str(i)][4] == "F" and Q[str(i)][0] > 0.7):
        p, q = [v for v in ok if v < i][-1:], [v for v in ok if v > i][:1]
        if p and q and q[0] - p[0] <= 12:
            A, B = Q[str(p[0])], Q[str(q[0])]; u = (i - p[0]) / (q[0] - p[0]); d = math.dist([A[z] + (B[z] - A[z]) * u for z in (1, 2)], Q[str(i)][1:3])
            if d > 60 + (0 if Q[str(i)][0] < 0.6 else 0.35 * D(A, B)): weak.append(i) if Q[str(i)][0] < a.strict else print(f"  絵を見る {i}: {Q[str(i)]} 前後の線から {d:.0f}m")
if weak:
    for i in weak: M["P"].pop(str(i), None)
    json.dump(M, open(a.out, "w"), separators=(",", ":")); print("  自動で消した", weak)
