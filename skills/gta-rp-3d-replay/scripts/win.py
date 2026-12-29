"""Windows でも動くようにする下ごしらえ。ほかの OS では何もしない。直接動かすスクリプトは、最初にこれを import する。

- 文字コード: Windows の Python は、ふつう cp932 でファイルを読み書きする → UTF-8 で起動し直す
- 画像: Windows の OpenCV は、日本語を含む場所のファイルを開けない → 読み書きだけ Python でする
- 並べて動かす: Windows には fork（親の中身をそのまま使う子）が無い → HOW が "spawn" になり、Pool の最初の関数で、地図と画像を子に渡す
環境変数 GTA_WIN=1 を付けると、Mac や Linux でも Windows と同じ道を通る（試すため）"""
import os, subprocess, sys

WIN = os.name == "nt" or bool(os.environ.get("GTA_WIN")); HOW = "spawn" if WIN else "fork"
if WIN:
    os.environ["PYTHONUTF8"] = "1"  # ここから起こす子（並べて動かす分・ほかのスクリプト）も UTF-8 にする
    if not sys.flags.utf8_mode: sys.exit(subprocess.call([sys.executable, "-X", "utf8", *sys.orig_argv[1:]]))
    try: import cv2, numpy as np
    except ImportError: pass  # 画像を使わないスクリプト
    else:
        def imread(f, flags=cv2.IMREAD_COLOR): return cv2.imdecode(np.fromfile(f, np.uint8), flags) if os.path.exists(f) and os.path.getsize(f) else None
        def imwrite(f, im, params=()):
            ok, b = cv2.imencode(os.path.splitext(f)[1], im, list(params))
            if ok: b.tofile(f)
            return ok
        cv2.imread, cv2.imwrite = imread, imwrite
