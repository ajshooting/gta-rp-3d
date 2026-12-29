#!/usr/bin/env python3
"""配信の時計を直す。その人の手で書いた時刻も、まとめて同じだけずらす。

  python3 retime.py <場面フォルダ> s0755=+1.25 s0815=-1.75        何をどう直すかだけ出す
  python3 retime.py <場面フォルダ> s0755=+1.25 s0815=-1.75 --write 書き換える

秒は「本当の時刻 − いまの時刻」。知らせが出た瞬間で測ったなら、「みんなの時刻 − その人の時刻」。
直す所：build/spec.py の SHIFT と、その人の行の 'h:mm:ss'（1秒単位に丸める。場面の始まりと終わりの時刻はそのまま。add=[('sXXXX', …)] のように、ほかの人の時計で書いた時刻は、その人のぶんだけ動かす）、
data.js の j0（逆向き）・生死・出来事・だれが倒したか（出来事は、写っている人の平均でずらす）。
このあと solve_tracks.py → look.py bells → solve_tracks.py --compare → director.mjs → check_data.mjs の順で確かめる。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, re
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("scene"); ap.add_argument("moves", nargs="+"); ap.add_argument("--write", action="store_true"); a = ap.parse_args()
D = {k: float(v) for k, v in (m.split("=") for m in a.moves)}; R = {k: int(abs(v) + 0.5) * (1 if v > 0 else -1) for k, v in D.items()}; d = Path(a.scene).expanduser(); sp, dp = d / "build/spec.py", d / "data.js"; s, j = sp.read_text(), dp.read_text()
num = lambda t: sum(float(x) * m for x, m in zip(t.split(":"), (3600, 60, 1))); show = lambda v: f"{int(v // 3600)}:{int(v // 60 % 60):02d}:{v % 60:0{4 if v % 1 else 2}{'.1f' if v % 1 else '.0f'}}"
lo, hi = (float(eval(x)) for x in re.search(r"^START, END = ([^,#]+), ([^#\n]+)", s, re.M).groups())
move = lambda t, n: t if num(t) in (lo, hi) or not n else show(min(max(num(t) + n, lo), hi))
HMS = r"\d+:\d\d:\d\d(?:\.\d+)?"
fmt = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")

# spec.py：SHIFT
m = re.search(r"^SHIFT = dict\(([^)]*)\)", s, re.M); old = {k: float(v) for k, v in re.findall(r"(s\d+)=([-+.\d]+)", m[1])} if m else {}
new = {**old, **{k: old.get(k, 0) + v for k, v in D.items()}}; line = "SHIFT = dict(" + ", ".join(f"{k}={fmt(v)}" for k, v in new.items() if v) + ")"
if m: s = s[:m.start()] + line + s[m.end():]
else: raise SystemExit("spec.py に SHIFT がない。T0 の次に「SHIFT = dict()」と「T0 = {k: v + SHIFT.get(k, 0) for k, v in T0.items()}」を足してから")
# spec.py：その人の行（次の人の行まで）
b = s.index("\nS = {"); e = s.index("\n}", b); keys = [(x.start(), x[1]) for x in re.finditer(r"\n    '(\w+)': dict\(", s[:e]) if x.start() >= b] + [(e, None)]; out, n = s[:keys[0][0]], {}
for (p, k), (q, _) in zip(keys, keys[1:]):
    t = s[p:q]
    r = R.get(k, 0); t = re.sub(rf"\('(s\d+)', '({HMS})', '({HMS})'|'({HMS})'", lambda x: f"('{x[1]}', '{move(x[2], R.get(x[1], 0))}', '{move(x[3], R.get(x[1], 0))}'" if x[1] else f"'{move(x[4], r)}'", t); n[k] = len(re.findall(f"'{HMS}'", t)) if r else 0
    out += t
s = out + s[e:]
# data.js：j0・生死
L = j.split("\n"); three = lambda x, n: "{}, {}, {}".format(*(int(v) for v in show(num(":".join(re.split(r", *", x))) + n).split(":")))
for i, l in enumerate(L):
    m = re.match(r"  A\('(\w+)'", l)
    if m and m[1] in D:
        k = m[1]; l, c = re.subn(r"\b(yt|tw)\('([^']+)', (-?[\d.]+)\)", lambda x: f"{x[1]}('{x[2]}', {fmt(float(x[3]) - D[k])})", l); assert c == 1, k
        l = re.sub(r"st\((.*?)\)(?=, \[|\))", lambda x: "st(" + re.sub(r"\[(\d+, \d+, \d+)(?=, ')", lambda y: "[" + three(y[1], R[k]), x[1]) + ")", l, count=1)
    m = re.match(r"  E\((\d+, \d+, \d+), .*actors: \[([^\]]*)\]", l)
    if m:
        w = re.findall(r"'(\w+)'", m[2]); v = sum(D.get(k, 0) for k in w) / max(len(w), 1); v = int(abs(v) + 0.5) * (1 if v > 0 else -1)
        if v: l = l.replace(m[1], three(m[1], v), 1)
    m = re.match(r"  \['(\d+:\d\d:\d\d)', '(\w+)', \[", l)
    if m and m[2] in R: l = l.replace(m[1], move(m[1], R[m[2]]), 1)
    if l != L[i] and not a.write: print("-", L[i].strip()[:190]); print("+", l.strip()[:190])
    L[i] = l
for k in D: print(f"{k}  {D[k]:+g}秒  SHIFT {fmt(old.get(k, 0))} → {fmt(new[k])}  spec.py の時刻 {n.get(k, 0)}か所を {R[k]:+d}秒")
if a.write: sp.write_text(s); dp.write_text("\n".join(L)); print("書いた")
else: print("--write を付けると書き換える")
