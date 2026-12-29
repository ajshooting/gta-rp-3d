"""画像の文字を読む。macOS は、入っている Vision を使う。ほか（Windows・Linux）は RapidOCR を使う（読み取りのデータは部品に入っていて、動かすときに通信しない）。
環境変数 GTA_OCR=rapid で、macOS でも RapidOCR になる（uv run --with rapidocr --with onnxruntime …）。時計と番地の数字は、どちらもほぼ同じだけ読める。番地は RapidOCR のほうが3倍ほど時間がかかる"""
import functools, os, sys

VISION = sys.platform == "darwin" and os.environ.get("GTA_OCR") != "rapid"


def read_text(im, small=0.02, lang=("en-US",), box=False):
    """→ [(文字, 中心x, 中心y)]。box=True なら [(文字, 左, 上, 右, 下)]。small は、読む字のいちばん小さい高さ（画像の高さに対する割合）"""
    L = (vision if VISION else rapid)(im, small, lang)
    return L if box else [(s, (x + x2) / 2, (y + y2) / 2) for s, x, y, x2, y2 in L]


def vision(im, small, lang):
    import cv2, Vision
    from Foundation import NSData
    b = cv2.imencode(".png", im)[1].tobytes(); r = Vision.VNRecognizeTextRequest.alloc().init(); r.setRecognitionLevel_(0); r.setUsesLanguageCorrection_(False); r.setRecognitionLanguages_(list(lang)); r.setMinimumTextHeight_(small)
    Vision.VNImageRequestHandler.alloc().initWithData_options_(NSData.dataWithBytes_length_(b, len(b)), None).performRequests_error_([r], None); H, W = im.shape[:2]
    return [(q.topCandidates_(1)[0].string(), (b := q.boundingBox()).origin.x * W, (1 - b.origin.y - b.size.height) * H, (b.origin.x + b.size.width) * W, (1 - b.origin.y) * H) for q in r.results() or []]


@functools.cache
def engine():
    from rapidocr import RapidOCR
    return RapidOCR(params={"Global.log_level": "critical", "Global.use_cls": False, "Det.limit_type": "max", "Det.limit_side_len": 960, "EngineConfig.onnxruntime.intra_op_num_threads": 2, "EngineConfig.onnxruntime.inter_op_num_threads": 1})


def rapid(im, small, lang):
    r = engine()(im)
    if r.boxes is None: return []
    return [(s, *map(float, b.min(0)), *map(float, b.max(0))) for s, b in zip(r.txts, r.boxes) if min(b.max(0) - b.min(0)) >= small * im.shape[0] * 0.8]
