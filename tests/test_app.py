import base64
import io
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

import chess_app.app as app_module
from chess_app.hashpw import make_hash
from chess_app.model import MODEL_RELEASE, PREPROCESSING
from conftest import AUTH, MODEL_SHA256, PASSWORD
from test_model import START, asymmetric_image, exif_pair, jpeg

ROOT = Path(__file__).parent.parent


def encode(img: Image.Image, fmt: str) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def post(client, data: bytes, headers=AUTH):
    return client.post("/api/recognize", files={"photo": ("board.bin", data, "image/jpeg")}, headers=headers)


def test_scrypt_checks_are_capped_at_two(make_client, monkeypatch):
    import asyncio
    import threading
    import time

    import httpx

    lock, state = threading.Lock(), {"now": 0, "max": 0}

    def slow_verify(*args):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        time.sleep(0.02)
        with lock:
            state["now"] -= 1
        return False

    monkeypatch.setattr(app_module, "verify", slow_verify)
    wrong = {"Authorization": "Basic " + base64.b64encode(b"x:wrong").decode()}

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=make_client().app), base_url="http://t") as c:
            return await asyncio.gather(*[c.get("/", headers=wrong) for _ in range(40)])

    assert {r.status_code for r in asyncio.run(run())} == {401}
    assert state["max"] == 2


def test_basic_header_without_colon_skips_verify(make_client, monkeypatch):
    def boom(*args):
        raise AssertionError("verify must not run")

    monkeypatch.setattr(app_module, "verify", boom)
    r = make_client().get("/", headers={"Authorization": "Basic " + base64.b64encode(b"nocolon").decode()})
    assert r.status_code == 401


def test_page_needs_password(make_client):
    client = make_client()
    assert client.get("/").status_code == 401
    assert client.get("/", headers={"Authorization": "Basic Ym9ndXM="}).status_code == 401
    page = client.get("/", headers=AUTH)
    assert page.status_code == 200 and 'accept="image/*"' in page.text


def test_page_inlines_the_staunty_pieces(make_client):
    page = make_client().get("/", headers=AUTH).text
    assert "__PIECES__" not in page
    pieces = [c + p for c in "wb" for p in "KQRBNP"]
    assert all(f'"{k}": "<svg' in page for k in pieces)
    assert "Pieces: Staunty by sadsnake1, CC BY-NC-SA 4.0" in page
    app_copy, kit_copy = ROOT / "chess_app/pieces/staunty", ROOT / "docs/design/kit/pieces/staunty"
    names = sorted([f"{k}.svg" for k in pieces] + ["LICENSE.md"])
    assert sorted(os.listdir(app_copy)) == sorted(os.listdir(kit_copy)) == names
    assert all((app_copy / n).read_bytes() == (kit_copy / n).read_bytes() for n in names)


def test_recognize_jpeg_and_store(make_client, data_dir):
    upload = jpeg(asymmetric_image())
    res = post(make_client(), upload)
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"id", "placement", "orientation", "direction"}
    assert len(body["placement"].split("/")) == 8
    assert body["orientation"] in ("white", "black")
    assert (data_dir / f"{body['id']}.jpg").read_bytes() == upload
    record = json.loads((data_dir / f"{body['id']}.json").read_text())
    assert record["id"] == body["id"]
    assert record["model_release"] == MODEL_RELEASE and record["model_sha256"] == MODEL_SHA256
    assert record["preprocessing"] == PREPROCESSING
    assert record["created"].endswith("+00:00")
    assert {k: record[k] for k in ("placement", "orientation", "direction")} == {
        k: body[k] for k in ("placement", "orientation", "direction")
    }
    assert len(record["logits"]) == 64 and all(len(row) == 13 for row in record["logits"])
    assert sorted(os.listdir(data_dir)) == sorted([f"{body['id']}.jpg", f"{body['id']}.json"])


def test_png_is_stored_as_png(make_client, data_dir):
    upload = encode(asymmetric_image(), "PNG")
    res = post(make_client(), upload)  # the client claims image/jpeg: the stored extension ignores it
    assert res.status_code == 200
    assert (data_dir / f"{res.json()['id']}.png").read_bytes() == upload


def test_exif_uploads_are_stored_byte_identical(make_client, data_dir):
    client = make_client()
    for upload in exif_pair():
        res = post(client, upload)
        assert res.status_code == 200
        assert (data_dir / f"{res.json()['id']}.jpg").read_bytes() == upload


def test_refusals_write_nothing(make_client, data_dir):
    client = make_client()
    whole = jpeg(asymmetric_image())
    huge = encode(Image.new("1", (8000, 6300)), "PNG")  # 50.4 MP, a few kB
    cases = [
        (b"hello, this is text", 415),
        (whole[: len(whole) // 2], 415),
        (encode(asymmetric_image(), "GIF"), 415),
        (huge, 413),
        (os.urandom(15 * 1024 * 1024 + 1), 413),
    ]
    for data, status in cases:
        assert post(client, data).status_code == status
    wrong = {"Authorization": "Basic " + base64.b64encode(b"x:not it").decode()}
    assert post(client, whole, headers=wrong).status_code == 401
    assert post(client, whole, headers={}).status_code == 401
    assert os.listdir(data_dir) == []


def post_chunked(client, data: bytes):
    """Multipart without Content-Length (Transfer-Encoding: chunked)."""
    body = (
        b'--xyz\r\nContent-Disposition: form-data; name="photo"; filename="p"\r\n'
        b"Content-Type: application/octet-stream\r\n\r\n" + data + b"\r\n--xyz--\r\n"
    )
    headers = {**AUTH, "Content-Type": "multipart/form-data; boundary=xyz"}
    return client.post("/api/recognize", content=iter([body[:1000], body[1000:]]), headers=headers)


def test_chunked_upload_is_accepted_and_capped(make_client, data_dir):
    client = make_client()
    upload = jpeg(asymmetric_image())
    res = post_chunked(client, upload)
    assert res.status_code == 200
    assert (data_dir / f"{res.json()['id']}.jpg").read_bytes() == upload
    assert post_chunked(client, os.urandom(15 * 1024 * 1024)).status_code == 413
    assert len(os.listdir(data_dir)) == 2


def test_existing_record_is_never_rewritten(make_client, data_dir, monkeypatch):
    client = make_client()
    first = post(client, jpeg(asymmetric_image()))
    assert first.status_code == 200
    rid = first.json()["id"]
    marker = data_dir / f"{rid}.json"
    before = marker.read_bytes()

    class FixedClock:
        @staticmethod
        def now(tz):
            return datetime.strptime(rid[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=tz)

    monkeypatch.setattr(app_module, "datetime", FixedClock)
    monkeypatch.setattr(app_module.uuid, "uuid4", lambda: uuid.UUID(rid[17:]))
    with pytest.raises(FileExistsError):  # same id, other extension: the photo lands, the marker must not
        post(client, encode(asymmetric_image(), "PNG"))
    assert marker.read_bytes() == before
    assert not [n for n in os.listdir(data_dir) if n.endswith(".tmp")]


def test_free_space_floor(make_client, data_dir):
    res = post(make_client(min_free_bytes=10**18), jpeg(asymmetric_image()))
    assert res.status_code == 507
    assert "storage" in res.json()["detail"]
    assert os.listdir(data_dir) == []


def one_square_changed(p: str) -> str:
    rank = re.sub("[1-8]", lambda m: "." * int(m[0]), p.split("/")[0])
    rank = ("Q" if rank[0] != "Q" else ".") + rank[1:]
    return "/".join([re.sub(r"\.+", lambda m: str(len(m[0])), rank)] + p.split("/")[1:])


def save(client, rid: str, placement, headers=AUTH):
    return client.put(f"/api/captures/{rid}/review", json={"placement": placement}, headers=headers)


def snapshot(data_dir) -> dict:
    return {n: (data_dir / n).read_bytes() for n in os.listdir(data_dir)}


def test_review_saves_and_scores(make_client, data_dir):
    client = make_client()
    res = post(client, jpeg(asymmetric_image()))
    rid, model = res.json()["id"], res.json()["placement"]
    before = snapshot(data_dir)
    review = data_dir / f"{rid}.review.json"

    res = save(client, rid, model)
    assert res.status_code == 200 and res.json() == {"id": rid, "correct": True}
    record = json.loads(review.read_text())
    assert set(record) == {"id", "reviewed", "placement", "model_placement", "correct"}
    assert record["id"] == rid and record["placement"] == record["model_placement"] == model
    assert record["correct"] is True and record["reviewed"].endswith("+00:00")

    fixed = one_square_changed(model)
    assert save(client, rid, fixed).json() == {"id": rid, "correct": False}
    record = json.loads(review.read_text())
    assert record["placement"] == fixed and record["model_placement"] == model and record["correct"] is False
    # client-sent correct is ignored
    res = client.put(f"/api/captures/{rid}/review", json={"placement": fixed, "correct": True}, headers=AUTH)
    assert res.json()["correct"] is False

    assert save(client, rid, model).json()["correct"] is True  # last save wins
    assert json.loads(review.read_text())["correct"] is True
    after = snapshot(data_dir)
    assert after.pop(f"{rid}.review.json") and after == before  # photo and model record byte-identical


def test_review_refusals_write_nothing(make_client, data_dir):
    client = make_client()
    rid = post(client, jpeg(asymmetric_image())).json()["id"]
    before = snapshot(data_dir)
    other = "20260101T000000Z-" + "0" * 32  # well-formed, never captured
    for bad in [other, rid.upper(), rid + "x", "..", "../" + rid, "..%2F..%2Fetc", rid[:-1] + "%2F", "%2e%2e"]:
        res = save(client, bad, START)
        assert res.status_code == 404, bad
        assert bad not in res.text
    for body in ["", "{", "[]", '"x"', "{}", '{"placement": 1}', '{"placement": "8/8"}', "[" * 1000, '{"placement": "' + START + ' "}']:
        res = client.put(f"/api/captures/{rid}/review", content=body, headers=AUTH)
        assert res.status_code == 422, body
        assert res.json() == {"detail": "Invalid piece placement."}
    assert save(client, rid, START + " " * 1100).status_code == 413
    chunked = client.put(f"/api/captures/{rid}/review", content=iter([b"{" + b" " * 800, b" " * 800 + b"}"]), headers=AUTH)
    assert chunked.status_code == 413
    assert save(client, rid, START, headers={}).status_code == 401
    assert snapshot(data_dir) == before


def test_stats(make_client):
    client = make_client()
    assert client.get("/api/stats", headers=AUTH).json() == {"saved": 0, "correct": 0}
    a, b = (post(client, jpeg(asymmetric_image())).json() for _ in range(2))
    for p in (one_square_changed(a["placement"]), a["placement"], one_square_changed(a["placement"])):
        assert save(client, a["id"], p).status_code == 200
    assert save(client, b["id"], b["placement"]).status_code == 200
    assert client.get("/api/stats", headers=AUTH).json() == {"saved": 2, "correct": 1}
    assert client.get("/api/stats").status_code == 401


def test_startup_without_password_hash_exits(tmp_path, model_path):
    env = {k: v for k, v in os.environ.items() if k != "APP_PASSWORD_HASH"}
    env.update(DATA_DIR=str(tmp_path), MODEL_PATH=model_path)
    good = make_hash(PASSWORD)
    for value in (None, "scrypt$zz$00", good.replace("$", "$ ", 1), good + " ", good.upper()):
        if value:
            env["APP_PASSWORD_HASH"] = value
        proc = subprocess.run(
            [sys.executable, "-m", "chess_app"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60
        )
        assert proc.returncode != 0
        assert "APP_PASSWORD_HASH" in proc.stderr


def test_hashpw_cli_round_trip():
    from chess_app.hashpw import parse_hash, verify

    out = subprocess.run(
        [sys.executable, "-m", "chess_app.hashpw"], cwd=ROOT, input=PASSWORD + "\n", capture_output=True, text=True, check=True
    ).stdout.strip()
    assert verify(PASSWORD, *parse_hash(out)) and not verify("other", *parse_hash(out))
