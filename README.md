# Chess Analyzer

Point your phone at a chess board and get the position in digital form, ready for analysis.

Chess Analyzer is a mobile web app. It opens the phone's camera, takes a photo or a video stream
of a real board, recognizes which piece stands on which square, and turns that into a digital
position. Later it will also evaluate that position with a chess engine.

## Status

Early stage. A first web app turns an uploaded board photo into a piece placement with an
off-the-shelf model (ChessQ Lite); fine-tuning on our own photos comes next.

## How it works

1. **Capture.** The app asks for camera access in the phone's browser and takes a photo of the
   board or reads a live video stream.
2. **Recognize.** Computer-vision models find the board and identify the piece on every square.
3. **Position.** The result becomes a standard chess position (FEN).
4. **Evaluate** *(planned).* A chess engine scores the position and suggests the best moves.

## Roadmap

We build it in small steps:

1. Research and pick piece-recognition models; fine-tune them on board photos.
2. Recognize a position from a single photo.
3. Mobile web app: camera access, photo capture, show the recognized position.
4. Live video stream instead of single photos.
5. Position evaluation with a chess engine.
6. Let the user check and fix a recognized position.
7. Maybe later: a native Android app.

## Run locally

Python 3.12. The app wants a password hash, a data directory and the model file:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest                      # the tests; the first run downloads the model to .cache/
export APP_PASSWORD_HASH="$(echo 'a password' | python -m chess_app.hashpw)"
DATA_DIR=./data MODEL_PATH=.cache/cq-vit-s-644-v6-seed1-onnx-int8-r1.onnx PORT=8080 python -m chess_app
```

Open http://localhost:8080 and sign in with any user name and that password. Each upload is kept
in `DATA_DIR`: the original photo and a `.json` with the model's output.

With Docker: `docker build -t chess .` then
`docker run -m 1g -p 8080:8080 -e APP_PASSWORD_HASH -v chess-data:/data chess`.

## Model and license

Recognition uses ChessQ Lite (`cq-vit-s-644-v6-seed1-onnx-int8-r1`) by Joël Seytre, licensed under
the PolyForm Noncommercial License 1.0.0. The weights are downloaded from Hugging Face when the
Docker image is built (or by the tests) and are not redistributed in this repository.

## Platforms

- **Now:** mobile web app, running in the phone's browser.
- **Later, maybe:** Android app.

## Not now, maybe later

- Native iOS or Android apps.
- Playing games, accounts, saving game history.
