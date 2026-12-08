# Design index

Kit: `docs/design/kit/` — `kit.css` (tokens + components), `kit.js` (draws `.board[data-fen]`),
`pieces/staunty/` (piece SVGs, see its LICENSE.md). Open a `screens-*.html` page in a browser at 390 wide.

Kit rules: mobile web only; only kit components; no inline styles except CSS custom properties
(e.g. `--white` on `.evalbar`); no native form controls (switches are `<button role="switch">`,
the photo picker is a styled button over a hidden file input); status colours only from `--ok/--warn/--err`.

| Screen | Spec | Code |
|---|---|---|
| NL1 Start | kit/screens-nice-look.html | chess_app/index.html (photo, stats) |
| NL2 Position read | kit/screens-nice-look.html | chess_app/index.html (#result, #board, #turn, #castling, #fen, #analyse) |
| NL3 Castling open | kit/screens-nice-look.html | chess_app/index.html (#turn, #castling) |
| NL5 Analysed | kit/screens-nice-look.html | chess_app/index.html (#analysis, best-move marks) |
| NL4 Correct position | kit/screens-nice-look.html | chess_app/index.html (#tools, #palette) |

## Changelog
- 2026-12-08 · nice look (brief `briefs/nice-look.md`): Staunty pieces, green/white board
  (#eeeed2/#769656), white/black turn switch, folded castling switches, analysis card with eval bar,
  amber best-move squares. Decisions by Keramag in the "design: nice look" topic.
- 2026-12-08 · board tap size (chess-52m): board cards run edge to edge and `.main` has 4px side padding
  at ≤400px wide, so squares stay ≥44px (47.75px at 390, 44px at 360) as in today's app. `.sw:disabled`
  is half opacity. Arthur's open-point decisions in chess-52m.1 accepted as spec.
- 2026-12-08 · NL4 keeps the board head (status + Flip) above the hint, as built in PR #13.
