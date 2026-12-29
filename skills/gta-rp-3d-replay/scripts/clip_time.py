# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "pyobjc-framework-Vision>=10; sys_platform == 'darwin'", "pyobjc-framework-Quartz>=10; sys_platform == 'darwin'", "rapidocr==3.10.1; sys_platform != 'darwin'", "onnxruntime>=1.20; sys_platform != 'darwin'"]
# ///
"""切り抜き・編集動画の「動画の秒」と「本当の時刻」の対応を、画面の時計だけから決める（場面が飛ぶ動画用）

  uv run clip_time.py cap/alice.c.webp --t0 470 [--own cap/alice.o.webp --ahead 29.5] [--at 640=0:22:22 …] [--out alice.time.json]

シートは、画面の時計の所を1秒おきに切り出した物（--t0 = 最初のコマの動画の秒）。
編集は時間を先へ飛ばすだけで、戻さない。だから、ある時計の「分」が読めたコマは、その後のコマの下限と、その前のコマの上限になる。読めたコマを全部重ねると、時計が分までしか出ていなくても、1〜数秒まで絞れる区間が出る（分の変わり目が、飛ばさずに映っている所）
  --own    配信者が自分で出している時計のシート。2つの時計がそろうと、分の変わり目が1分に2回になり、幅が1〜2秒まで縮む
  --ahead  配信者の時計が、ゲームの時計より何秒進んでいるか。書かなければ、2つの時計が食い違わない値を探して使う。途中で変わる動画は「57 640=27」（動画の640秒からは27秒）のように書く
  --at     ほかの人の画面で確かめた時刻（動画の秒=本当の時刻）。幅の広い区間を絞る。何個でも
出力：区間ごとに、動画の秒・その時刻・決められなかった幅。幅が大きい区間は、同じ瞬間が映っているほかの人の画面を探して --at に足す"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, bisect, json


def keep(R):
    """[(動画の秒, 分)] から読み違いを除く。時計は戻らないので、戻らない並びでいちばん長い物を残す。1コマだけの分（前後と違う）も除く"""
    R = [r for i, r in enumerate(R) if any(0 <= j < len(R) and R[j][1] == r[1] for j in (i - 1, i + 1))]; T, I, P = [], [], []
    for i, (_, m) in enumerate(R):
        j = bisect.bisect_right(T, m); P.append(I[j - 1] if j else -1); T[j:j + 1] = [m]; I[j:j + 1] = [i]
    i, L = I[-1] if I else -1, []
    while i >= 0: L.append(R[i]); i = P[i]
    return L[::-1]


def envelope(Q):
    """[(動画の秒, 下限, 上限)]（本当の時刻 − 動画の秒 の範囲）→ 飛ばすだけで戻らないことを使って、前後から絞る"""
    Q = sorted(Q); m = -1e9; O = []
    for t, a, b in Q: m = max(m, a); O.append([t, m, b])
    m = 1e9
    for q in reversed(O): m = q[2] = min(m, q[2])
    return O


def runs(O):
    """同じ範囲が続く所を1つの区間にまとめる"""
    L = []
    for t, a, b in O:
        if L and (L[-1][2], L[-1][3]) == (a, b): L[-1][1] = t
        else: L.append([t, t, a, b])
    return L


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clock"); ap.add_argument("--t0", type=float, required=True); ap.add_argument("--step", type=float, default=1); ap.add_argument("--own"); ap.add_argument("--ahead", nargs="*", default=[]); ap.add_argument("--at", nargs="*", default=[]); ap.add_argument("--from", dest="a", type=float, default=-1e9, help="ここより前のコマは使わない（動画の秒）"); ap.add_argument("--out")
    a = ap.parse_args(); from auto_read import clock_read, sheet
    sec = lambda s: sum(float(v) * k for v, k in zip(reversed(s.split(":")), (1, 60, 3600))); hms = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
    def mins(f):
        R = [(a.t0 + a.step * i, r[3] * 60 + r[4]) for i, r in enumerate(clock_read(sheet(f))) if r and a.t0 + a.step * i >= a.a]; K = keep(R); print(f"{f}: {len(K)}コマの時計を使う（読めた {len(R)}）"); return K
    G = mins(a.clock); Q = [(t, m * 60 - t, m * 60 + 60 - t) for t, m in G]
    if a.own:
        W = mins(a.own); H = [(float(q.split("=")[0]), float(q.split("=")[1])) if "=" in q else (-1e9, float(q)) for q in a.ahead]
        own = lambda f: [(t, m * 60 - f(t) - t - 0.5, m * 60 + 60 - f(t) - t + 0.5) for t, m in W]; bad = lambda f: sum(max(0, lo - hi) for _, lo, hi in envelope(Q + own(f)))
        if not H:
            B = [(bad(lambda t: h / 2), h / 2) for h in range(-20, 141)]; b = min(B)[0]; K = [h for v, h in B if v <= b + 1e-6]; H = [(-1e9, sum(K) / len(K))]
            print(f"配信者の時計の進み：{K[0]:g}〜{K[-1]:g}秒 → {H[0][1]:g}秒を使う" + ("" if b < 1 else "  !! どの値でも食い違う。途中で進みが変わったか、時計の読み違い。!! の区間の前後で、2つの時計の分が変わるコマを目で見て、--ahead 57 640=27 のように分ける"))
        Q += own(lambda t: [v for s, v in sorted(H) if s <= t][-1])
    Q += [(float(t), sec(s) - float(t) - 0.5, sec(s) - float(t) + 0.5) for t, s in (q.split("=") for q in a.at)]
    L = runs(envelope(Q))
    for s, e, lo, hi in L: print(f"{s:7.0f}〜{e:<6.0f} {hms(s + (lo + hi) / 2)}〜{hms(e + (lo + hi) / 2)}  幅 {hi - lo:3.0f}秒" + ("  !! 合わない（時計の読み違いか、--at・--ahead の間違い）" if hi < lo else ""))
    if a.out: json.dump([[s, e, round((lo + hi) / 2, 1), round(hi - lo, 1)] for s, e, lo, hi in L if hi >= lo], open(a.out, "w"))
