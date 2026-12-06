# Chess Analyzer

Point your phone at a chess board and get the position in digital form, ready for analysis.

Chess Analyzer is a mobile web app. You upload or take a photo of a real board and it recognizes
which piece stands on which square. Later it will also evaluate that position with a chess engine.

## Status

Early stage. The web app turns a board photo into a piece placement with an off-the-shelf model
(ChessQ Lite). You can correct wrong squares and save the corrected position, and the page shows
how many saved positions the model got right.

## How it works

1. **Photo.** Choose or take a photo of the board in the phone's browser.
2. **Recognize.** The model identifies the piece on every square and returns the placement.
3. **Correct and save.** Fix any wrong square, then Save. The page shows the saved count and how
   many the model had right.

## Roadmap

1. Photo to piece placement (done).
2. Correct the position and analyse it: side to move, castling rights, then a Stockfish
   evaluation and best move.
3. Maybe later: live camera or video, a native Android app.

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
in `DATA_DIR`: the original photo and a `.json` with the model's output, plus a `.review.json`
once you Save a correction.

With Docker: `docker build -t chess .` then
`docker run -m 1g -p 8080:8080 -e APP_PASSWORD_HASH -v chess-data:/data chess`.

## Model and license

Recognition uses ChessQ Lite (`cq-vit-s-644-v6-seed1-onnx-int8-r1`) by Joël Seytre, licensed under
the PolyForm Noncommercial License 1.0.0. The weights are downloaded from Hugging Face when the
Docker image is built (or by the tests) and are not redistributed in this repository.

Analysis uses Stockfish 17, licensed under the GNU GPL v3. It is installed from Debian's
`stockfish` package when the Docker image is built and runs as a separate program, one process per
analysis; no Stockfish code is part of this repository. Outside Docker, point `STOCKFISH_PATH` at a
Stockfish binary (default `/usr/games/stockfish`); the tests that need the real engine are skipped
when there is none.

## Platforms

- **Now:** mobile web app, running in the phone's browser.
- **Later, maybe:** Android app.

## Not now, maybe later

- Native iOS or Android apps.
- Playing games, accounts, saving game history.
