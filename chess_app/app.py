"""The web app: one page, one recognition endpoint, HTTP Basic auth on every route."""

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .engine import EngineFailed, analyse, check_position
from .hashpw import parse_hash, verify
from .model import (
    FORMATS,
    MODEL_RELEASE,
    PREPROCESSING,
    Recognizer,
    Refused,
    load_image,
    orientation,
    placement,
    preprocess,
    valid_placement,
)

MAX_BODY = 15 * 1024 * 1024
MAX_REVIEW_BODY = 1024
CAPTURE_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}")  # [0-9], not \d: \d also matches non-ASCII digits
MIN_FREE_BYTES = 5 * 1024**3
PIECES = {p.stem: p.read_text("utf-8") for p in sorted((Path(__file__).parent / "pieces" / "staunty").glob("*.svg"))}
# the pieces go into the page, not a route: every request pays a password check; "</" escaped so no SVG ends the <script>
PAGE = (
    (Path(__file__).parent / "index.html")
    .read_text("utf-8")
    .replace("__PIECES__", json.dumps(PIECES).replace("</", "<\\/"))
    .encode()
)
logging.getLogger("python_multipart").setLevel(logging.CRITICAL + 1)  # its warnings quote request bytes


def _password(header: str | None) -> str | None:
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return None
    try:
        user_pass = base64.b64decode(token, validate=True).decode()
    except (binascii.Error, UnicodeDecodeError):
        return None
    return user_pass.partition(":")[2] if ":" in user_pass else None  # no ":" = no credentials


def _write(path: str, data: bytes) -> None:
    with open(path, "xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


async def _read_body(request: Request, limit: int, too_large: HTTPException) -> bytes:
    length = request.headers.get("content-length")
    if length is not None and (not length.isdigit() or int(length) > limit):
        raise too_large
    body = bytearray()
    async for chunk in request.stream():  # counted, so a chunked upload is capped too
        body += chunk
        if len(body) > limit:
            raise too_large
    return bytes(body)


def create_app(password_hash: str, data_dir: str, model_path: str, min_free_bytes: int = MIN_FREE_BYTES) -> FastAPI:
    salt, key = parse_hash(password_hash)
    os.makedirs(data_dir, exist_ok=True)
    recognizer = Recognizer(model_path)
    with open(model_path, "rb") as f:
        model_sha256 = hashlib.file_digest(f, "sha256").hexdigest()
    # one decode + inference OR one engine at a time: memory is the scarce resource (a 48 MP photo beside Stockfish
    # peaked near the 1 GiB limit); recognition waits for it, an analysis takes it without waiting, busy -> 429
    lock = threading.Lock()
    scrypt_slots = asyncio.Semaphore(2)  # each check takes ~16 MB before any auth succeeded: at most 2 at once, the rest wait
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    async def password_ok(password: str) -> bool:
        async with scrypt_slots:
            return await run_in_threadpool(verify, password, salt, key)

    @app.middleware("http")
    async def basic_auth(request: Request, call_next):
        password = _password(request.headers.get("authorization"))
        if password is None or not await password_ok(password):
            return PlainTextResponse(
                "Password required.", 401, headers={"WWW-Authenticate": 'Basic realm="chess", charset="UTF-8"'}
            )
        return await call_next(request)

    @app.get("/")
    def page():
        return HTMLResponse(PAGE)

    def recognize_and_store(data: bytes) -> dict:
        with lock:
            img, fmt = load_image(data)
            tensor = preprocess(img)
            del img
            logits, (cos, sin) = recognizer.run(tensor)
        now = datetime.now(timezone.utc)
        rid = f"{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex}"
        result = {"id": rid, "placement": placement(logits), "orientation": orientation(cos, sin), "direction": {"cos": cos, "sin": sin}}
        _write(os.path.join(data_dir, f"{rid}.{FORMATS[fmt]}"), data)
        record = {
            "id": rid,
            "created": now.isoformat(),
            "model_release": MODEL_RELEASE,
            "model_sha256": model_sha256,
            "preprocessing": PREPROCESSING,
            **{k: result[k] for k in ("placement", "orientation", "direction")},
            "logits": logits.tolist(),
        }
        tmp = os.path.join(data_dir, f".{rid}.json.tmp")
        _write(tmp, json.dumps(record).encode())
        try:
            # the .json is the completion marker, written last; link() is atomic and never replaces one
            os.link(tmp, os.path.join(data_dir, f"{rid}.json"))
        finally:
            os.unlink(tmp)
        return result

    @app.post("/api/recognize")
    async def recognize(request: Request):
        body = await _read_body(request, MAX_BODY, HTTPException(413, "Upload too large: at most 15 MB."))
        if shutil.disk_usage(data_dir).free < min_free_bytes:
            raise HTTPException(507, "The server is out of storage space. Try again later.")

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        form = await Request(request.scope, receive).form()
        photo = form.get("photo")
        if not isinstance(photo, UploadFile):
            raise HTTPException(400, "No photo in the upload.")
        data = await photo.read()
        try:
            return await run_in_threadpool(recognize_and_store, data)
        except Refused as e:
            raise HTTPException(e.status, str(e)) from None

    def store_review(rid: str, reviewed: str) -> bool:
        with open(os.path.join(data_dir, f"{rid}.json"), "rb") as f:  # the model's record: read only, never rewritten
            model_placement = json.load(f)["placement"]
        correct = reviewed == model_placement
        record = {
            "id": rid,
            "reviewed": datetime.now(timezone.utc).isoformat(),
            "placement": reviewed,
            "model_placement": model_placement,
            "correct": correct,
        }
        tmp = os.path.join(data_dir, f".{rid}.review.{uuid.uuid4().hex}.tmp")  # unique: two saves may overlap
        try:
            _write(tmp, json.dumps(record).encode())
            os.replace(tmp, os.path.join(data_dir, f"{rid}.review.json"))  # last save wins
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return correct

    @app.put("/api/captures/{rid}/review")
    async def review(rid: str, request: Request):
        # the regex gates every path built from rid; errors never echo the id or the body
        if not CAPTURE_ID.fullmatch(rid) or not os.path.isfile(os.path.join(data_dir, f"{rid}.json")):
            raise HTTPException(404, "No such capture.")
        body = await _read_body(request, MAX_REVIEW_BODY, HTTPException(413, "Request too large."))
        try:
            reviewed = json.loads(body)["placement"]
        except (ValueError, TypeError, KeyError, RecursionError):  # RecursionError: ~1 KB of nested brackets
            reviewed = None
        if not valid_placement(reviewed):
            raise HTTPException(422, "Invalid piece placement.")
        return {"id": rid, "correct": await run_in_threadpool(store_review, rid, reviewed)}

    @app.post("/api/analyze")
    async def analyze(request: Request):
        # replies and logs carry fixed strings only, never the position or engine output
        body = await _read_body(request, MAX_REVIEW_BODY, HTTPException(413, "Request too large."))
        try:
            req = json.loads(body)
        except (ValueError, RecursionError):
            req = None
        keys = ("placement", "turn", "castling")
        fields = [req[k] for k in keys] if isinstance(req, dict) and req.keys() == set(keys) else None
        if fields is None or not all(isinstance(f, str) for f in fields):
            raise HTTPException(422, "Send placement, turn and castling as strings.")
        refusal = check_position(*fields)
        if refusal:
            raise HTTPException(422, refusal)
        if not lock.acquire(blocking=False):  # before the threadpool: a busy server answers at once
            raise HTTPException(429, "The server is busy. Try again in a moment.")
        try:
            return await run_in_threadpool(analyse, *fields)
        except EngineFailed:
            raise HTTPException(503, "The engine could not analyse this position.") from None
        finally:
            lock.release()

    @app.get("/api/stats")
    def stats():
        # shortcut: reads every review file per call, add an index past a few thousand captures
        saved = correct = 0
        for p in Path(data_dir).glob("*.review.json"):
            saved += 1
            correct += json.loads(p.read_bytes())["correct"] is True
        return {"saved": saved, "correct": correct}

    return app
