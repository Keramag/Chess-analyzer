"""ChessQ V6 Lite INT8: photo -> input tensor -> piece placement and orientation."""

import io
import math
import re

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

MODEL_RELEASE = "cq-vit-s-644-v6-seed1-onnx-int8-r1"
PREPROCESSING = "pillow-bilinear-exif-applied-v2"  # v2: PNG/WebP are box-reduced before the resize, as JPEG is drafted
SIZE = 644
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
PIECES = ".PNBRQKpnbrqk"
FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
MAX_PIXELS = 50_000_000


class Refused(Exception):
    """An upload we do not process; status is the HTTP code, the message is fixed text."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def load_image(data: bytes) -> tuple[Image.Image, str]:
    """Decode an upload to an upright RGB image; returns it and the detected Pillow format."""
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        if fmt not in FORMATS:
            raise Refused(415, "Unsupported image: send a JPEG, PNG or WebP photo.")
        if img.width * img.height > MAX_PIXELS:
            raise Refused(413, "Image too large: at most 50 megapixels.")
        if fmt == "JPEG":
            img.draft("RGB", (SIZE, SIZE))  # decode a big JPEG at a reduced scale
        else:  # PNG/WebP decode in full: shrink at once so the transpose and convert copies are small (info/EXIF is kept)
            if img.mode not in ("L", "RGB"):
                img = img.convert("RGB")  # as before; reduce() would premultiply alpha, and refuses palette/1-bit/16-bit
            img = img.reduce(max(1, min(img.size) // SIZE))
        return ImageOps.exif_transpose(img).convert("RGB"), fmt
    except Image.DecompressionBombError:
        raise Refused(413, "Image too large: at most 50 megapixels.") from None
    except (OSError, SyntaxError, ValueError, EOFError):
        raise Refused(415, "Unsupported image: send a JPEG, PNG or WebP photo.") from None


def preprocess(img: Image.Image) -> np.ndarray:
    x = np.asarray(img.resize((SIZE, SIZE), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1)[np.newaxis]


def placement(logits) -> str:
    idx = np.asarray(logits).reshape(64, 13).argmax(axis=1)  # argmax: first index wins ties
    squares = "".join("1" if i == 0 else PIECES[i] for i in idx)
    return "/".join(re.sub("1+", lambda m: str(len(m[0])), squares[r : r + 8]) for r in range(0, 64, 8))


_PLACEMENT = re.compile(r"(?:[PNBRQKpnbrqk1-8]{1,8}/){7}[PNBRQKpnbrqk1-8]{1,8}")


def valid_placement(s) -> bool:
    """FEN piece placement grammar only: 8 ranks of 8 squares, no adjacent digits; no chess legality."""
    if not isinstance(s, str) or not _PLACEMENT.fullmatch(s):
        return False
    return all(not re.search("[1-8]{2}", r) and sum(int(c) if c.isdigit() else 1 for c in r) == 8 for r in s.split("/"))


def orientation(cos: float, sin: float) -> str:
    # 1e-9: cos/sin of exactly 100 degrees must not round to just beyond it
    return "white" if abs(math.degrees(math.atan2(sin, cos))) <= 100 + 1e-9 else "black"


class Recognizer:
    def __init__(self, model_path: str):
        self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])

    def run(self, tensor: np.ndarray) -> tuple[np.ndarray, tuple[float, float]]:
        logits, direction = self.session.run(["logits", "direction"], {"image": tensor})
        return logits[0], (float(direction[0][0]), float(direction[0][1]))
