# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "pyobjc-framework-Vision>=10; sys_platform == 'darwin'", "pyobjc-framework-Quartz>=10; sys_platform == 'darwin'", "rapidocr==3.10.1; sys_platform != 'darwin'", "onnxruntime>=1.20; sys_platform != 'darwin'"]
# ///
"""針ではなく数字で出る高度計（ヘリの計器）を読む → measured/<id>.alt.json

  uv run altimeter_digits.py ../servers/…/build/cap/s1384-2.n.webp --box 0.6 0.9 0.08 0.56 --out ../servers/…/build/measured/s1384.alt.json [--thousand]

--box は、1コマの中で数字が書いてある所（割合で x0 x1 y0 y1）。先に `look.py crop` で1回見て決める。
単位の記号や枠の線を、4桁目の数字として読むことが多い。1000m を超えない人は下3桁だけを使う。超える人は --thousand（前のコマが 880m より上なら、小さい値に 1000 を足す）。
ヘリでは届かない高さへ跳んだ値は捨てる。上りは5秒に70mほどだが、下りは急降下で 260m 落ちた例があるので、下りはゆるく見る（5秒おきの切り出しでの数字）。地面にいる間にも画面に残った数字を読むことがあるので、spec.py の alt() で、降りている時間を除く。
"""
import win  # Windows のときだけ、文字コードなどを整える
import argparse, json, re
from pathlib import Path

import cv2

from ocr import read_text

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("sheet"); ap.add_argument("--box", type=float, nargs=4, required=True, metavar=("X0", "X1", "Y0", "Y1")); ap.add_argument("--out", required=True); ap.add_argument("--step", type=float, default=5); ap.add_argument("--thousand", action="store_true")
a = ap.parse_args(); f = Path(a.sheet); I = cv2.imread(str(f)); w, h, c, n = map(int, f.with_suffix(".meta").read_text().split(",")[:4]); b = a.box; A, o = {}, {}
for i in range(n):
    v = I[i // c * h : (i // c + 1) * h, i % c * w : (i % c + 1) * w][int(b[2] * h) : int(b[3] * h), int(b[0] * w) : int(b[1] * w)]
    v = cv2.copyMakeBorder(cv2.resize(v, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC), 30, 30, 30, 30, cv2.BORDER_REPLICATE)
    for t, *_ in read_text(v):
        if m := re.fullmatch(r"\d{2,4}", re.sub(r"[ Mm]", "", t.replace("O", "0").replace("o", "0"))): A[i] = int(m[0]); break
p = j = None
for i, z in A.items():
    z = z if a.thousand and 1000 <= z < 1400 else z % 1000
    if a.thousand and p and i - j < 15 and p > 880 and z < 400: z += 1000
    if p is not None and not -280 * (i - j) <= z - p <= 100 * (i - j) + 60: continue
    o[i] = p = z; j = i
Path(a.out).write_text(json.dumps(dict(step=a.step, alt=o))); print(f"{n}コマ中 {len(A)}コマ読めた → {len(o)}コマ残した", " ".join(f"{i}={z}" for i, z in o.items() if i % 12 == 0))
