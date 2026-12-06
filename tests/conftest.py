import base64
import hashlib
import os
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chess_app.app import create_app
from chess_app.hashpw import make_hash

MODEL_URL = (
    "https://huggingface.co/joelseytre/chessq-lite/resolve/"
    "a0393fdd5a7dfafd1a6d91e0d9b7c50aeacff025/cq-vit-s-644-v6-seed1-onnx-int8-r1.onnx"
)
MODEL_SHA256 = "b5469a816bbc0c0574c4c02da6aff95286b1e3c90cb233e4e3d8750e1eed6e51"
PASSWORD = "test password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"any:{PASSWORD}".encode()).decode()}


@pytest.fixture(scope="session")
def model_path() -> str:
    """MODEL_PATH, else the model cached in .cache/ (downloaded and checked on first use)."""
    if os.environ.get("MODEL_PATH"):
        return os.environ["MODEL_PATH"]
    path = Path(__file__).parent.parent / ".cache" / "cq-vit-s-644-v6-seed1-onnx-int8-r1.onnx"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL, tmp)
        with open(tmp, "rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == MODEL_SHA256, "model download: sha256 mismatch"
        tmp.rename(path)
    return str(path)


@pytest.fixture(scope="session")
def password_hash() -> str:
    return make_hash(PASSWORD)


@pytest.fixture
def make_client(tmp_path, model_path, password_hash):
    def make(**kwargs):
        return TestClient(create_app(password_hash, str(tmp_path / "data"), model_path, **kwargs))

    return make


@pytest.fixture
def data_dir(tmp_path) -> Path:
    return tmp_path / "data"
