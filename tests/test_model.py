import io
import math

import numpy as np
import pytest
from PIL import Image

from chess_app.model import PIECES, load_image, orientation, placement, preprocess, valid_placement

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"


@pytest.mark.parametrize("s", ["8/8/8/8/8/8/8/8", START, "P6p/8/8/8/8/8/8/8", "KK6/8/8/8/8/8/8/PPPPPPPP"])
def test_valid_placement_accepts(s):
    assert valid_placement(s)


@pytest.mark.parametrize(
    "s",
    [
        "8/8/8/8/8/8/8",  # 7 ranks
        "8/8/8/8/8/8/8/8/8",  # 9 ranks
        "7/8/8/8/8/8/8/8",  # sums to 7
        "P7p/8/8/8/8/8/8/8",  # sums to 9
        "44/8/8/8/8/8/8/8",  # adjacent digits
        "P34/8/8/8/8/8/8/8",
        "08/8/8/8/8/8/8/8",
        "0/8/8/8/8/8/8/8",
        "9/8/8/8/8/8/8/8",
        "X7/8/8/8/8/8/8/8",  # foreign letter
        START + " ",
        START + "\n",
        "",
        "8//8/8/8/8/8/8",
        "٨/8/8/8/8/8/8/8",  # Arabic-Indic eight
        None,
        8,
    ],
)
def test_valid_placement_refuses(s):
    assert not valid_placement(s)


def logits_for(board: list[str]) -> np.ndarray:
    """board: 8 strings of 8 chars, rank 8 first, '.' empty."""
    logits = np.zeros((64, 13), dtype=np.float32)
    for i, ch in enumerate("".join(board)):
        logits[i, PIECES.index(ch)] = 5.0
    return logits


def test_placement_start_position():
    board = ["rnbqkbnr", "pppppppp", "........", "........", "........", "........", "PPPPPPPP", "RNBQKBNR"]
    assert placement(logits_for(board)) == "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"


def test_placement_runs_of_empty_squares():
    board = [".k......", "........", "..p..P..", "...N....", "........", "........", "......K.", "Q......."]
    assert placement(logits_for(board)[np.newaxis]) == "1k6/8/2p2P2/3N4/8/8/6K1/Q7"


def test_placement_empty_board():
    assert placement(np.zeros((1, 64, 13))) == "8/8/8/8/8/8/8/8"  # all ties: first index ('.') wins


def test_placement_ties_take_first_index():
    logits = np.zeros((64, 13))
    logits[0, [3, 9]] = 1.0  # B and b tie on a8
    assert placement(logits) == "B7/8/8/8/8/8/8/8"


def direction(deg: float) -> tuple[float, float]:
    return math.cos(math.radians(deg)), math.sin(math.radians(deg))


@pytest.mark.parametrize("deg", [0, 100, -100, 99.9, -99.9])
def test_orientation_white(deg):
    assert orientation(*direction(deg)) == "white"


@pytest.mark.parametrize("deg", [100.01, -100.01, 180, 135])
def test_orientation_black(deg):
    assert orientation(*direction(deg)) == "black"


def asymmetric_image() -> Image.Image:
    """Distinct flat colour blocks, so a wrong rotation changes the tensor a lot."""
    img = Image.new("RGB", (480, 320), (240, 240, 240))
    img.paste((200, 30, 30), (0, 0, 240, 160))
    img.paste((30, 160, 30), (240, 0, 480, 80))
    img.paste((30, 30, 200), (0, 240, 120, 320))
    return img


def jpeg(img: Image.Image, orientation_tag: int | None = None) -> bytes:
    buf = io.BytesIO()
    exif = Image.Exif()
    if orientation_tag:
        exif[0x0112] = orientation_tag
    img.save(buf, "JPEG", quality=95, exif=exif.tobytes())
    return buf.getvalue()


def exif_pair() -> tuple[bytes, bytes]:
    upright = asymmetric_image()
    # pixels turned 90 degrees counter-clockwise; tag 6 says "rotate 90 clockwise to display"
    return jpeg(upright), jpeg(upright.transpose(Image.Transpose.ROTATE_90), 6)


def test_exif_orientation_is_applied():
    a, b = exif_pair()
    ta, tb = (preprocess(load_image(x)[0]) for x in (a, b))
    assert ta.shape == (1, 3, 644, 644) and ta.dtype == np.float32
    assert np.abs(ta - tb).mean() < 0.02  # JPEG tolerance
    unrotated = preprocess(Image.open(io.BytesIO(b)).convert("RGB"))
    assert np.abs(ta - unrotated).mean() > 0.5  # the tag mattered
