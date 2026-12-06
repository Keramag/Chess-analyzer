"""Position plausibility checks and one Stockfish analysis per call (a fresh child process each time)."""

import os
import re
import selectors
import subprocess
import time

from .model import valid_placement

DEFAULT_PATH = "/usr/games/stockfish"
DEADLINE = 8.0  # seconds for start-up, handshake and every read together
MOVETIME_MS = 2000
MAX_OUTPUT = 1024 * 1024
_CASTLING = re.compile(r"-|(?=.)K?Q?k?q?")
_MOVE = re.compile(r"([a-h][1-8])([a-h][1-8])([qrbn]?)")
_KNIGHT = [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)]
_KING = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
_CASTLE_SQUARES = {"K": ((4, 0), (7, 0)), "Q": ((4, 0), (0, 0)), "k": ((4, 7), (7, 7)), "q": ((4, 7), (0, 7))}


class EngineFailed(Exception):
    """The engine did not produce an analysis (deadline, early exit, unparsable output)."""


def board(placement: str) -> dict[tuple[int, int], str]:
    """{(file 0-7 = a-h, rank 0-7 = 1-8): piece letter} for a valid placement."""
    squares = {}
    for i, row in enumerate(placement.split("/")):
        f = 0
        for c in row:
            if c.isdigit():
                f += int(c)
            else:
                squares[(f, 7 - i)] = c
                f += 1
    return squares


def attackers(squares: dict, king_square: tuple[int, int], by_white: bool) -> int:
    """How many pieces of one colour attack a square (blocking applied to sliders)."""
    own = str.upper if by_white else str.lower
    f, r = king_square
    n = 0
    pawn_rank = r - 1 if by_white else r + 1  # a white pawn attacks upwards, a black one downwards
    n += sum(squares.get((f + d, pawn_rank)) == own("p") for d in (-1, 1))
    n += sum(squares.get((f + df, r + dr)) == own("n") for df, dr in _KNIGHT)
    n += sum(squares.get((f + df, r + dr)) == own("k") for df, dr in _KING)
    for df, dr in _KING:
        sliders = own("rq") if 0 in (df, dr) else own("bq")
        x, y = f + df, r + dr
        while 0 <= x < 8 and 0 <= y < 8:
            piece = squares.get((x, y))
            if piece:
                n += piece in sliders
                break
            x, y = x + df, y + dr
    return n


def _king(squares: dict, white: bool) -> tuple[int, int]:
    return next(sq for sq, p in squares.items() if p == ("K" if white else "k"))


def check_position(placement, turn, castling) -> str | None:
    """A fixed refusal message, or None when the position may go to the engine."""
    if not valid_placement(placement):
        return "Invalid piece placement."
    if turn not in ("w", "b"):
        return "The side to move must be w or b."
    if not isinstance(castling, str) or not _CASTLING.fullmatch(castling):
        return "Invalid castling rights."
    squares = board(placement)
    pieces = list(squares.values())
    if pieces.count("K") != 1 or pieces.count("k") != 1:
        return "Each side needs exactly one king."
    if any(p in "Pp" and r in (0, 7) for (_, r), p in squares.items()):
        return "Pawns cannot stand on the first or the last rank."
    for side in (str.isupper, str.islower):
        mine = [p for p in pieces if side(p)]
        if len(mine) > 16 or sum(p in "Pp" for p in mine) > 8:
            return "Each side can have at most 8 pawns and 16 pieces."
    for flag in castling.strip("-"):
        king, rook = _CASTLE_SQUARES[flag]
        if squares.get(king) != ("K" if flag.isupper() else "k") or squares.get(rook) != ("R" if flag.isupper() else "r"):
            return "Castling rights need the king and that rook on their starting squares."
    white = turn == "w"
    if attackers(squares, _king(squares, not white), by_white=white):
        return "The side that just moved cannot be left in check: is the side to move right?"
    if attackers(squares, _king(squares, white), by_white=not white) > 2:
        return "The side to move cannot be in check from more than two pieces."
    return None


def _run(fen: str, deadline: float) -> tuple[list[str], str]:
    """Info lines and the bestmove line; the child is killed and reaped on every path."""
    end = time.monotonic() + deadline
    try:
        proc = subprocess.Popen(
            [os.environ.get("STOCKFISH_PATH", DEFAULT_PATH)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
    except OSError:
        raise EngineFailed from None
    with proc:  # __exit__ closes the pipes and waits (reaps)
        try:
            commands = (
                "uci\nsetoption name Threads value 1\nsetoption name Hash value 32\nisready\n"
                f"position fen {fen}\ngo movetime {MOVETIME_MS}\n"
            )
            try:
                proc.stdin.write(commands.encode())
            except OSError:
                raise EngineFailed from None
            info, buf, total = [], b"", 0
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    left = end - time.monotonic()
                    if left <= 0 or not sel.select(left):
                        raise EngineFailed
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:  # the engine exited
                        raise EngineFailed
                    total += len(chunk)
                    if total > MAX_OUTPUT:  # a chatty or broken engine cannot fill our memory
                        raise EngineFailed
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    for raw in lines:
                        line = raw.decode("ascii", "replace").strip()
                        if line.split(" ", 1)[0] == "bestmove":
                            return info, line
                        if line.startswith("info ") and " score " in line:
                            info.append(line)
        finally:
            proc.kill()  # a no-op once it has exited


def analyse(placement: str, turn: str, castling: str, deadline: float | None = None) -> dict:
    if check_position(placement, turn, castling) is not None:
        raise ValueError("position refused")  # callers check first; nothing unchecked reaches the engine
    info, best = _run(f"{placement} {turn} {castling} - 0 1", DEADLINE if deadline is None else deadline)
    white = turn == "w"
    tokens = best.split()
    if len(tokens) >= 2 and tokens[1] == "(none)":  # no legal move: decide it ourselves, not from the engine's score
        squares = board(placement)
        if attackers(squares, _king(squares, white), by_white=not white):
            return {"terminal": "checkmate", "winner": "black" if white else "white", "best": None}
        return {"terminal": "stalemate", "best": None}
    move = _MOVE.fullmatch(tokens[1]) if len(tokens) >= 2 else None
    if move is None or not info:
        raise EngineFailed
    try:
        t = info[-1].split()
        kind, value = t[t.index("score") + 1], int(t[t.index("score") + 2])
        depth = int(t[t.index("depth") + 1])
    except (ValueError, IndexError):
        raise EngineFailed from None
    if kind not in ("cp", "mate"):
        raise EngineFailed
    return {
        "score": {"kind": kind, "value": value if white else -value},  # UCI scores are from the side to move
        "best": {"from": move[1], "to": move[2], "promotion": move[3] or None},
        "depth": depth,
    }
