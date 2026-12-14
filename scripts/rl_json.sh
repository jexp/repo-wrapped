#!/bin/sh
# Make the browser-readable copy of the SDLC graph for index-rl.html's in-page (WASM) mode.
# The wasm32 build reads only JSON/Markdown checkpoints; relate clone takes no writer lock. Output stays in private/ (gitignored).
SRC="${1:-$HOME/d/llm/tickets/tickets.rl}"; DST="$(dirname "$0")/../private/tickets-json.rl"
relate clone --to-snapshot-format json "$SRC" "$DST.new" && rm -rf "$DST" && mv "$DST.new" "$DST" && echo "wrote $DST"
