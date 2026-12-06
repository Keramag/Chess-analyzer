"""The web app: one page, one recognition endpoint, HTTP Basic auth on every route."""

import base64
import binascii
import hashlib
import json
import logging
import os
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .hashpw import parse_hash, verify
from .model import FORMATS, MODEL_RELEASE, PREPROCESSING, Recognizer, Refused, load_image, orientation, placement, preprocess

MAX_BODY = 15 * 1024 * 1024
MIN_FREE_BYTES = 5 * 1024**3
PAGE = (Path(__file__).parent / "index.html").read_bytes()
logging.getLogger("python_multipart").setLevel(logging.CRITICAL + 1)  # its warnings quote request bytes


def _password(header: str | None) -> str | None:
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return None
    try:
        return base64.b64decode(token, validate=True).decode().partition(":")[2]
    except (binascii.Error, UnicodeDecodeError):
        return None


def _write(path: str, data: bytes) -> None:
    with open(path, "xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def create_app(password_hash: str, data_dir: str, model_path: str, min_free_bytes: int = MIN_FREE_BYTES) -> FastAPI:
    salt, key = parse_hash(password_hash)
    os.makedirs(data_dir, exist_ok=True)
    recognizer = Recognizer(model_path)
    with open(model_path, "rb") as f:
        model_sha256 = hashlib.file_digest(f, "sha256").hexdigest()
    lock = threading.Lock()  # one decode + inference at a time: memory is the scarce resource
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def basic_auth(request: Request, call_next):
        password = _password(request.headers.get("authorization"))
        if password is None or not await run_in_threadpool(verify, password, salt, key):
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
        too_large = HTTPException(413, "Upload too large: at most 15 MB.")
        length = request.headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY):
            raise too_large
        body = bytearray()
        async for chunk in request.stream():  # counted, so a chunked upload is capped too
            body += chunk
            if len(body) > MAX_BODY:
                raise too_large
        if shutil.disk_usage(data_dir).free < min_free_bytes:
            raise HTTPException(507, "The server is out of storage space. Try again later.")

        async def receive():
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        form = await Request(request.scope, receive).form()
        photo = form.get("photo")
        if not isinstance(photo, UploadFile):
            raise HTTPException(400, "No photo in the upload.")
        data = await photo.read()
        try:
            return await run_in_threadpool(recognize_and_store, data)
        except Refused as e:
            raise HTTPException(e.status, str(e)) from None

    return app
