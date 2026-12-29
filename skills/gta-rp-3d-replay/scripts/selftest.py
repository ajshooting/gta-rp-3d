# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy>=1.26", "opencv-python-headless>=4.9", "pyobjc-framework-Vision>=10; sys_platform == 'darwin'", "pyobjc-framework-Quartz>=10; sys_platform == 'darwin'", "rapidocr==3.10.1; sys_platform != 'darwin'", "onnxruntime>=1.20; sys_platform != 'darwin'"]
# ///
"""測る道具が、この機械で動くかを試す（1分ほど）: uv run selftest.py

でたらめに作った街の地図と、その上を歩いた「ミニマップ」の絵を自分で描き、時計・番地・位置を読ませて、正しい答えと比べる。ゲームの地図や配信の絵は要らない。
Mac や Linux で GTA_WIN=1 を付けると、Windows と同じ道（文字コード・並べて動かす方法・画像の開き方）を通る。"""
import win
import json, math, shutil, subprocess, sys, tempfile
from pathlib import Path
import cv2, numpy as np
import auto_read as rd, ocr
from minimap import AX, AY, BX, BY, CAM

H, D, N = Path(__file__).resolve().parent, Path(tempfile.mkdtemp()) / "日本語の場所", 24; D.mkdir(); rng = np.random.default_rng(3); bad = 0


def ok(name, good, note):
    global bad
    bad += not good; print("よい  " if good else "だめ  ", name, note, flush=True)


# 街：建物の色の四角と、道。1px = 0.5m、中心が (0, 0)、北が上。番地は、地図の画像には無く、ミニマップにだけ出る
S = 2800; px = lambda x, y: (int(S / 2 + 2 * x), int(S / 2 - 2 * y)); im = np.full((S, S, 3), (222, 226, 228), np.uint8)
for x, y, w, h, c in zip(*rng.uniform(-700, 700, (2, 700)), *rng.uniform(15, 60, (2, 700)), rng.integers(150, 215, 700)): cv2.rectangle(im, px(x, y), px(x + w, y - h), (int(c), int(c), int(c)), -1)
for a, b, c in zip(*rng.uniform(-700, 700, (2, 22)), rng.integers(0, 2, 22)): cv2.line(im, px(-700, a) if c else px(a, 700), px(700, b) if c else px(b, -700), (120, 190, 235) if a > 300 else (250, 250, 250), 24)
A = cv2.warpAffine(cv2.GaussianBlur(im, (0, 0), 2), np.float32([[AX / 2, 0, BX - AX * S / 4], [0, -AY / 2, BY + AY * S / 4]]), (3145, 4096), borderValue=(228, 226, 222)); cv2.imwrite(str(D / "atlas.png"), A)
codes = [dict(code=str(5001 + i), x=float(x), y=float(y)) for i, (x, y) in enumerate((x + 9 * math.sin(y), y) for y in range(-600, 601, 85) for x in range(-600, 601, 95))]; (D / "postals.json").write_text(json.dumps(codes), encoding="utf-8")
for q in codes: cv2.putText(im, q["code"], (px(q["x"] - 20, q["y"] - 7)), 0, 1.15, (40, 40, 40), 3, cv2.LINE_AA)
way = [(-160 + 14 * i, 120 * math.sin(i / 5), (20 * i) % 360) for i in range(N)]  # 5秒ごとの (x, y, 向き)
W, h = 480, 346; m, _, _, cx, cy = CAM["F"]; sheet = np.zeros((h * 4, W * 6, 3), np.uint8); X, Y = np.meshgrid(np.arange(W), np.arange(h)); u, v = m * ((X + 0.5) / W - cx), m * (cy * h - Y - 0.5) / W
for i, (x, y, p) in enumerate(way):
    c, s = math.cos(math.radians(p)), math.sin(math.radians(p)); q = cv2.remap(im, (S / 2 + 2 * (x + u * c + v * s)).astype(np.float32), (S / 2 - 2 * (y - u * s + v * c)).astype(np.float32), cv2.INTER_LINEAR, borderValue=(228, 226, 222)); sheet[i // 6 * h : (i // 6 + 1) * h, i % 6 * W : (i % 6 + 1) * W] = q
cv2.imwrite(str(D / "z.webp"), sheet, [cv2.IMWRITE_WEBP_QUALITY, 90]); (D / "z.meta").write_text(f"{W},{h},6,{N}"); cv2.imwrite(str(D / "m.png"), cv2.resize(sheet, (600, 72 * 4), interpolation=cv2.INTER_AREA))


def run(name, *a):
    r = subprocess.run([sys.executable, str(H / name), *map(str, a)], capture_output=True, text=True, encoding="utf-8")
    if r.returncode: ok(name, False, r.stderr[-1500:]); return {}
    return json.loads(Path(a[-1]).read_text(encoding="utf-8"))["P"]


def near(name, P, lim):
    d = [math.dist(q[1:3], way[int(i)][:2]) for i, q in P.items()]; ok(name, len(d) >= 0.8 * N and np.median(d) < lim, f"{len(d)}/{N}コマ、ずれの中央値 {np.median(d) if d else 0:.1f}m")


C = [np.full((44, 330, 3), 70, np.uint8) for _ in range(6)]; [cv2.putText(c, f"2026-12-19 00:{20 + i}", (8, 31), 0, 0.85, (255, 255, 255), 2, cv2.LINE_AA) for i, c in enumerate(C)]
R = rd.clock_read(C); ok("時計の文字", sum(bool(r) and r[3:5] == [0, 20 + i] for i, r in enumerate(R)) >= 5, " ".join(f"{r[3]}:{r[4]:02d}" if r else "読めない" for r in R))
area = ["--area", -1100, 1100, -1100, 1100]
near("位置（模様）", run("track_minimap.py", "--atlas", D / "atlas.png", "--sheet", D / "m.png", "--cell", "100x72", "--cols", 6, "--rows", 99, "--n", N, "--t0", 0, "--cams", "F", *area, "--workers", 2, "--out", D / "a.json"), 4)
near("位置（番地）", run("postal.py", "--postals", D / "postals.json", "--sheet", D / "z.webp", "--cams", "F", "--atlas", D / "atlas.png", *area, "--workers", 2, "--out", D / "b.json"), 12)
print("全部よい" if not bad else f"だめ {bad}件", f"（{sys.platform}、Python {sys.version.split()[0]}、文字の読み取り {'Vision' if ocr.VISION else 'RapidOCR'}、{win.HOW}）"); shutil.rmtree(D.parent, ignore_errors=True); sys.exit(bool(bad))
