"""Start the app: python -m chess_app (env APP_PASSWORD_HASH, DATA_DIR, MODEL_PATH, PORT)."""

import os
import sys

import uvicorn

from .app import create_app
from .hashpw import parse_hash

password_hash = os.environ.get("APP_PASSWORD_HASH", "")
try:
    parse_hash(password_hash)
except ValueError:
    sys.exit("APP_PASSWORD_HASH is unset or malformed; set it to the output of `python -m chess_app.hashpw`. Not starting.")

app = create_app(password_hash, os.environ.get("DATA_DIR", "/data"), os.environ.get("MODEL_PATH", "/app/model.onnx"))
# one process, one worker; no access log: it would record client-supplied paths and query strings
uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), access_log=False)
