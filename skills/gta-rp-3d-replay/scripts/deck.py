# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26"]
# ///
"""橋・高架の中心線と、路面の高さ・幅を、歩ける床のデータからなぞる。

  uv run deck.py 270,-2652,17 -30,-2590,30 -200,-2470,52 -440,-2316,62    おおよその折れ線（x,y,路面の高さ）。45m ごとに、その高さから 7m 以内の床を左右 45m まで探し、真ん中を出す
  uv run deck.py --at -537,-2227                                          その地点の床の高さを全部出す（最初の手がかり）

出てきた点を、場面の decks.js の "pts" に写す。幅が急に広がる所（分岐・合流）は、真ん中がずれるので、その点は使わないか、目で直す。
solve_tracks.py の `DECK` と人ごとの `deck` で車を路面に乗せ、data.js の PROPS（kind: 'deck'）で形を出す。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, math
from pathlib import Path

import numpy as np

A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
A.add_argument("points", nargs="*"); A.add_argument("--at"); A.add_argument("--step", type=float, default=45); A.add_argument("--nav", default=Path(__file__).resolve().parent.parent / "assets/maps/los-santos/navgrid.npz")


def main():
    import re, sys
    a = A.parse_args([re.sub(r"^(-\d)", r" \1", v) for v in sys.argv[1:]]); g = np.load(a.nav); X0, _, Y0, _, C, W = g["meta"]; W, K = int(W), g["k"]  # 先頭が負の数でも、引数の名前と間違えない

    def floors(x, y):
        b = (int((y - Y0) / C) * W + int((x - X0) / C)) * 1024; p, q = np.searchsorted(K, (b, b + 1024)); return [float(k - b - 100) / 2 + 0.25 for k in K[p:q]]
    num = lambda s: tuple(float(v) for v in s.split(","))
    if a.at:
        x, y = num(a.at); return print("床の高さ:", sorted({z for i in (-1, 0, 1) for j in (-1, 0, 1) for z in floors(x + i * C, y + j * C)}))
    P = [num(p) for p in a.points]
    for (x0, y0, z0), (x1, y1, z1) in zip(P, P[1:]):
        L = math.hypot(x1 - x0, y1 - y0); ux, uy = (x1 - x0) / L, (y1 - y0) / L
        for s in np.arange(0, L, a.step):
            x, y, z = x0 + ux * s, y0 + uy * s, z0 + (z1 - z0) * s / L; H = [(w, min(f, key=lambda q: abs(q - z))) for w in np.arange(-45, 46, 1.5) if (f := [q for q in floors(x - uy * w, y + ux * w) if abs(q - z) < 7])]
            if not H: print(f"見つからない ({x:.0f}, {y:.0f}) 高さ {z:.0f} のあたり"); continue
            m = (H[0][0] + H[-1][0]) / 2; print(f"[{x - uy * m:.0f}, {y + ux * m:.0f}, {np.median([h for _, h in H]):.1f}],  幅 {H[-1][0] - H[0][0]:.0f}m  床のある割合 {len(H) * 1.5 / (H[-1][0] - H[0][0] + 1.5):.0%}")


if __name__ == "__main__":
    main()
