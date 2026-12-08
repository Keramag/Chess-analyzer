// Kit helper: draws every <div class="board" data-fen="…"> as 64 squares with Staunty pieces.
// data-flip: black at the bottom. data-mark="e2 e4": best-move squares. data-sel="d4": selected square.
// data-coords="off": no coordinates.
(() => {
  const files = "abcdefgh";
  for (const el of document.querySelectorAll(".board[data-fen]")) {
    const rows = el.dataset.fen.split(" ")[0].split("/").map((r) => r.replace(/\d/g, (n) => ".".repeat(n)));
    const flip = el.hasAttribute("data-flip");
    const mark = (el.dataset.mark || "").split(" ");
    const sel = el.dataset.sel || "";
    const coords = el.dataset.coords !== "off";
    for (let i = 0; i < 64; i++) {
      const r = flip ? 7 - Math.floor(i / 8) : Math.floor(i / 8), f = flip ? 7 - (i % 8) : i % 8;
      const name = files[f] + (8 - r), p = rows[r][f];
      const sq = document.createElement("div");
      sq.className = `sq ${(r + f) % 2 ? "d" : "l"}${mark.includes(name) ? " mark" : ""}${sel === name ? " sel" : ""}`;
      if (p !== ".") {
        const img = document.createElement("img");
        img.src = `pieces/staunty/${p === p.toUpperCase() ? "w" : "b"}${p.toUpperCase()}.svg`;
        img.alt = "";
        sq.append(img);
      }
      if (coords && i % 8 === 0) sq.insertAdjacentHTML("beforeend", `<span class="co rk">${8 - r}</span>`);
      if (coords && i >= 56) sq.insertAdjacentHTML("beforeend", `<span class="co fl">${files[f]}</span>`);
      el.append(sq);
    }
  }
})();
