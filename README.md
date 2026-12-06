# Chess Analyzer

Point your phone at a chess board and get the position in digital form, ready for analysis.

Chess Analyzer is a mobile web app. It opens the phone's camera, takes a photo or a video stream
of a real board, recognizes which piece stands on which square, and turns that into a digital
position. Later it will also evaluate that position with a chess engine.

## Status

Early stage. Nothing is built yet. We are choosing and evaluating the models that recognize
pieces on a board; their fine-tuning comes next.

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

## Platforms

- **Now:** mobile web app, running in the phone's browser.
- **Later, maybe:** Android app.

## Not now, maybe later

- Native iOS or Android apps.
- Playing games, accounts, saving game history.
