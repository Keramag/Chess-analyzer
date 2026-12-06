import json
import logging
import os
import subprocess
import time

import pytest

import chess_app.app as app_module
from chess_app import engine
from chess_app.engine import EngineFailed, analyse, attackers, board, check_position
from conftest import AUTH
from test_model import START, asymmetric_image, jpeg


def ok(placement, turn="w", castling="-"):
    return check_position(placement, turn, castling) is None


def test_start_position_is_accepted():
    assert ok(START, "w", "KQkq") and ok(START, "b", "-")


def test_nine_queens_are_accepted():
    assert ok("6rk/6pp/8/8/QQQQQQQQ/8/8/K6Q")


@pytest.mark.parametrize("castling", ["QK", "KK", "", "x", "-K", "KQkq ", "KQkqK"])
def test_bad_castling_strings_are_refused(castling):
    assert check_position(START, "w", castling) == "Invalid castling rights."


@pytest.mark.parametrize("castling", ["K", "Qk", "Kq", "KQkq"])
def test_castling_subsets_in_order_are_accepted(castling):
    assert ok(START, "w", castling)


@pytest.mark.parametrize("turn", ["W", "white", "", "w ", None])
def test_bad_turn_is_refused(turn):
    assert check_position(START, turn, "-") == "The side to move must be w or b."


def test_bad_placement_is_refused():
    for p in ["8/8", START + " w", None, 1]:
        assert check_position(p, "w", "-") == "Invalid piece placement."


@pytest.mark.parametrize(
    "placement, turn, castling, message",
    [
        ("8/8/8/8/8/8/8/K7", "w", "-", "Each side needs exactly one king."),
        ("k7/8/8/8/8/8/8/K6K", "w", "-", "Each side needs exactly one king."),
        ("P3k3/8/8/8/8/8/8/4K3", "w", "-", "Pawns cannot stand on the first or the last rank."),
        ("4k3/8/8/8/8/8/8/p3K3", "w", "-", "Pawns cannot stand on the first or the last rank."),
        ("4k3/8/8/8/P7/8/PPPPPPPP/4K3", "w", "-", "Each side can have at most 8 pawns and 16 pieces."),
        ("4k3/8/8/8/N7/8/PPPPPPPP/RNBQKBNR", "w", "-", "Each side can have at most 8 pawns and 16 pieces."),
        ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBN1", "w", "K", "Castling rights need the king and that rook on their starting squares."),
        ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQ1KNR", "w", "K", "Castling rights need the king and that rook on their starting squares."),
        ("1nbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR", "w", "q", "Castling rights need the king and that rook on their starting squares."),
        ("4k3/8/8/8/8/8/8/4RK2", "w", "-", "The side that just moved cannot be left in check: is the side to move right?"),
        ("8/8/8/3Kk3/8/8/8/8", "w", "-", "The side that just moved cannot be left in check: is the side to move right?"),
        ("8/8/8/4k3/8/3N4/7B/K3R3", "b", "-", "The side to move cannot be in check from more than two pieces."),
    ],
)
def test_refusals(placement, turn, castling, message):
    assert check_position(placement, turn, castling) == message


def test_check_on_the_side_to_move_is_fine():
    assert ok("4k3/8/8/8/8/8/8/4RK2", "b")  # in check from one piece
    assert ok("8/8/8/4k3/8/3N4/8/K3R3", "b")  # double check


def test_blocked_rook_is_not_check():
    blocked = board("4k3/8/8/4p3/8/8/8/K3R3")
    assert attackers(blocked, (4, 7), by_white=True) == 0
    assert ok("4k3/8/8/4p3/8/8/8/K3R3", "w")
    assert attackers(board("4k3/8/8/8/8/8/8/K3R3"), (4, 7), by_white=True) == 1


def test_pawn_attack_directions():
    white = board("4k3/8/8/8/3P4/8/8/4K3")  # white pawn d4
    assert attackers(white, (2, 4), True) == attackers(white, (4, 4), True) == 1  # c5, e5
    assert attackers(white, (2, 2), True) == attackers(white, (4, 2), True) == 0  # c3, e3
    black = board("4k3/8/8/3p4/8/8/8/4K3")  # black pawn d5
    assert attackers(black, (2, 3), False) == attackers(black, (4, 3), False) == 1  # c4, e4
    assert attackers(black, (2, 5), False) == attackers(black, (4, 5), False) == 0  # c6, e6
    assert attackers(white, (4, 4), False) == 0  # colour matters


def test_knight_king_and_bishop_attacks():
    b = board("4k3/8/8/8/8/3N4/7B/K3R3")
    assert attackers(b, (4, 4), True) == 3  # e5: knight d3, bishop h2, rook e1
    assert attackers(b, (0, 1), True) == 1  # a2: the king on a1
    assert attackers(b, (1, 1), True) == 2  # b2: the king on a1 and the knight on d3


# --- the real packaged engine ---

REAL = os.environ.get("STOCKFISH_PATH", engine.DEFAULT_PATH)
real_engine = pytest.mark.skipif(not os.access(REAL, os.X_OK), reason="no stockfish binary")
FIRST_MOVES = {f + "2" + f + r for f in "abcdefgh" for r in "34"} | {"b1a3", "b1c3", "g1f3", "g1h3"}


@real_engine
def test_real_start_position():
    r = analyse(START, "w", "KQkq")
    assert r["score"]["kind"] == "cp" and r["depth"] >= 1
    assert r["best"]["from"] + r["best"]["to"] in FIRST_MOVES and r["best"]["promotion"] is None


@real_engine
@pytest.mark.parametrize("turn", ["w", "b"])
def test_real_score_is_from_whites_view(turn):
    assert analyse("7k/8/8/8/8/8/8/K2Q4", turn, "-")["score"]["value"] > 0  # White has the queen
    assert analyse("k2q4/8/8/8/8/8/8/7K", turn, "-")["score"]["value"] < 0  # Black has it


@real_engine
def test_real_mate_in_one():
    r = analyse("6k1/5ppp/8/8/8/8/8/K3R3", "w", "-")
    assert r["score"] == {"kind": "mate", "value": 1}
    assert r["best"] == {"from": "e1", "to": "e8", "promotion": None}


@real_engine
def test_real_terminal_positions():
    assert analyse("6k1/8/8/8/8/8/5PPP/4r1K1", "w", "-") == {"terminal": "checkmate", "winner": "black", "best": None}
    assert analyse("4R1k1/5ppp/8/8/8/8/8/6K1", "b", "-") == {"terminal": "checkmate", "winner": "white", "best": None}
    assert analyse("7k/5Q2/6K1/8/8/8/8/8", "b", "-") == {"terminal": "stalemate", "best": None}


@real_engine
def test_real_promotion():
    assert analyse("8/P6k/8/8/8/8/8/K7", "w", "-")["best"] == {"from": "a7", "to": "a8", "promotion": "q"}


# --- fake engines: the deadline and the kill path ---

# Fakes follow the UCI protocol (Meyer-Kahlen, "Description of the universal chess interface", April 2006,
# engine-interface.txt; Stockfish wiki "UCI & Commands"): after `go` an engine sends `info ... score cp|mate <n>`
# lines and one `bestmove <move>` or `bestmove (none)`. They skip uciok/readyok because _run never waits for them.
FAKES = {
    "silent": "exec sleep 60\n",
    "exits": "exit 0\n",
    "garbage": 'while read -r l; do case "$l" in go*) echo "info depth x score cp y"; echo "bestmove e2e4"; exec sleep 60;; esac; done\n',
    "bad_move": 'while read -r l; do case "$l" in go*) echo "bestmove zz"; exec sleep 60;; esac; done\n',
    "bad_token": 'while read -r l; do case "$l" in go*) echo "bestmove_error (none)"; exec sleep 60;; esac; done\n',
    "flood": "exec yes info depth 1 score cp 1\n",
    "answers": 'while read -r l; do case "$l" in go*) echo "info depth 7 score cp 30 pv e7e5"; echo "bestmove e7e5"; exec sleep 60;; esac; done\n',
}


@pytest.fixture
def fake(tmp_path, monkeypatch):
    procs = []

    class Recorded(subprocess.Popen):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            procs.append(self)

    monkeypatch.setattr(engine.subprocess, "Popen", Recorded)

    def use(name):
        path = tmp_path / name
        path.write_text("#!/bin/sh\n" + FAKES[name])
        path.chmod(0o755)
        monkeypatch.setenv("STOCKFISH_PATH", str(path))
        return procs

    return use


def assert_reaped(procs):
    assert len(procs) == 1
    assert procs[0].returncode is not None and not os.path.exists(f"/proc/{procs[0].pid}")  # no zombie, no orphan


@pytest.mark.parametrize("name", ["silent", "exits", "garbage", "bad_move", "bad_token", "flood"])
def test_fake_engine_fails_within_the_deadline(fake, name):
    procs = fake(name)
    t = time.monotonic()
    with pytest.raises(EngineFailed):
        analyse(START, "b", "KQkq", deadline=1.0)
    assert time.monotonic() - t < 2.0
    assert_reaped(procs)


def test_missing_binary_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("STOCKFISH_PATH", str(tmp_path / "nope"))
    with pytest.raises(EngineFailed):
        analyse(START, "w", "-")


def test_success_reaps_the_child_and_converts_the_score(fake):
    procs = fake("answers")
    assert analyse(START, "b", "KQkq") == {"score": {"kind": "cp", "value": -30}, "best": {"from": "e7", "to": "e5", "promotion": None}, "depth": 7}
    assert_reaped(procs)


def test_unchecked_position_never_reaches_the_engine(fake):
    procs = fake("answers")
    with pytest.raises(ValueError):
        analyse(START + " w - - 0 1\nquit", "w", "-")
    with pytest.raises(ValueError):
        analyse(START, "w", "-\ngo infinite")
    assert procs == []


# --- the endpoint ---

SECRET = "r1bqkbnr/pppppppp/n7/8/8/5N2/PPPPPPPP/RNBQKB1R"  # a placement that must never be echoed


def req(placement=SECRET, turn="w", castling="KQkq"):
    return {"placement": placement, "turn": turn, "castling": castling}


def test_endpoint_answers(make_client, fake):
    fake("answers")
    r = make_client().post("/api/analyze", json=req(), headers=AUTH)
    assert r.status_code == 200
    assert r.json() == {"score": {"kind": "cp", "value": 30}, "best": {"from": "e7", "to": "e5", "promotion": None}, "depth": 7}


def test_endpoint_refusals_and_failures_never_echo_the_position(make_client, fake, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    client = make_client()
    assert client.post("/api/analyze", json=req()).status_code == 401
    extra = json.dumps({**req(), "fen": SECRET + " w KQkq - 0 1"})
    for body in ["", "{", "[]", "{}", '{"placement": 1, "turn": "w", "castling": "-"}', "[" * 1000, extra]:
        r = client.post("/api/analyze", content=body, headers=AUTH)
        assert r.json() == {"detail": "Send placement, turn and castling as strings."} and r.status_code == 422
    assert client.post("/api/analyze", content="{" + " " * 1100 + "}", headers=AUTH).status_code == 413
    r = client.post("/api/analyze", json=req(SECRET.replace("k", "q")), headers=AUTH)
    assert r.status_code == 422 and r.json() == {"detail": "Each side needs exactly one king."}
    monkeypatch.setattr(engine, "DEADLINE", 0.5)
    for name in ["silent", "silent", "garbage", "bad_token"]:  # the lock is released after a failure: the next one is 503 too, not 429
        fake(name)
        r = client.post("/api/analyze", json=req(), headers=AUTH)
        assert r.status_code == 503 and r.json() == {"detail": "The engine could not analyse this position."}
    assert SECRET not in caplog.text and "/pppp" not in caplog.text


def test_endpoint_busy(make_client, monkeypatch):
    client = make_client()
    inner = []

    def nested(*fields):  # runs in the threadpool while holding the analysis lock
        inner.append(client.post("/api/analyze", json=req(), headers=AUTH))
        return {"nested": True}

    monkeypatch.setattr(app_module, "analyse", nested)
    assert client.post("/api/analyze", json=req(), headers=AUTH).json() == {"nested": True}
    assert inner[0].status_code == 429
    assert inner[0].json() == {"detail": "The server is busy. Try again in a moment."}
    assert client.post("/api/analyze", json=req(), headers=AUTH).json() == {"nested": True}  # released


def test_analysis_is_refused_while_a_recognition_runs(make_client, monkeypatch):
    client = make_client()
    inner = []
    real = app_module.preprocess

    def nested(img):  # runs in the threadpool while recognition holds the shared lock
        inner.append(client.post("/api/analyze", json=req(), headers=AUTH))
        return real(img)

    monkeypatch.setattr(app_module, "preprocess", nested)
    r = client.post("/api/recognize", files={"photo": ("a.jpg", jpeg(asymmetric_image()), "image/jpeg")}, headers=AUTH)
    assert r.status_code == 200 and inner[0].status_code == 429
