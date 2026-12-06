FROM python:3.12-slim-trixie

ARG MODEL_URL=https://huggingface.co/joelseytre/chessq-lite/resolve/a0393fdd5a7dfafd1a6d91e0d9b7c50aeacff025/cq-vit-s-644-v6-seed1-onnx-int8-r1.onnx
ARG MODEL_SHA256=b5469a816bbc0c0574c4c02da6aff95286b1e3c90cb233e4e3d8750e1eed6e51

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 DATA_DIR=/data MODEL_PATH=/app/model.onnx
WORKDIR /app

# Stockfish 17 from Debian trixie, run as a separate process (/usr/games/stockfish; env STOCKFISH_PATH overrides it).
RUN apt-get update \
 && apt-get install -y --no-install-recommends stockfish \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The weights are downloaded at build time, never committed; the build fails on a checksum mismatch.
RUN python -c "import urllib.request; urllib.request.urlretrieve('${MODEL_URL}', '/app/model.onnx')" \
 && echo "${MODEL_SHA256}  /app/model.onnx" | sha256sum -c -

COPY chess_app ./chess_app

RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
USER app
VOLUME /data
EXPOSE 8080
CMD ["python", "-m", "chess_app"]
