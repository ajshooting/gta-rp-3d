"""切り抜き・編集動画の照合結果を、本当の時刻ごとの measured/<id>.json にまとめる（場面が飛ぶ動画用）

  python3 clip_points.py clips.json --base 20:20:00 --out <場面>/build/measured

clips.json = { "middleee": { "files": ["out/mi_a.json", …], "runs": [[最初の番号, 最後の番号, "20:35:12", 0.7], …] }, … }
  files  track_minimap.py の出力（1つの動画を区間ごとに照合した物。後に書いた物が優先）
  runs   編集で切れていない、本人の画面の区間。1秒おきに切り出したコマの番号と、最初のコマの本当の時刻、一致度の下限
出力の番号 = 基準の時刻（--base）からの秒。spec.py の TIME では「基準の秒 + n」と書く:
  CLIP = ('middleee',); TIME = lambda k, n: BASE + n if k in CLIP else T0 + 5 * n - LAG[k]
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json, os

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("clips"); ap.add_argument("--base", required=True, help="基準の時刻 h:mm:ss"); ap.add_argument("--out", required=True); ap.add_argument("--step", type=float, default=1, help="コマの間隔（秒）")
a = ap.parse_args()
sec = lambda s: sum(float(v) * k for v, k in zip(s.split(":"), (3600, 60, 1)))
here = os.path.dirname(os.path.abspath(a.clips))
for who, c in json.load(open(a.clips)).items():
    P, out = {}, {}
    for f in c["files"]:
        P.update({int(i): v for i, v in json.load(open(os.path.join(here, f)))["P"].items()})
    last = None
    for first, end, t, low in c["runs"]:
        n0 = round(sec(t) - sec(a.base))
        if last is not None and n0 <= last:
            print(f"注意 {who} {t}: 前の区間と時刻が重なっている")
        got = 0
        for i in range(first, end + 1):
            last = round(n0 + (i - first) * a.step)
            if i in P and P[i][0] >= low:
                out[last] = [round(P[i][0], 3), *(round(v, 1) for v in P[i][1:4]), P[i][4]]; got += 1
        if got < (end - first + 1) / 2:
            print(f"注意 {who} {t}: {end - first + 1}コマのうち{got}コマしか読めていない")
    json.dump({"P": {str(n): out[n] for n in sorted(out)}}, open(os.path.join(a.out, who + ".json"), "w"), separators=(",", ":"))
    print(who, len(out), "点")
