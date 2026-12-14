#!/bin/sh
# Copy a built relate-wasm package (needs openBundle, ADR-0836) into wasm/ (gitignored). Usage: sync_wasm.sh [pkg dir]
PKG="${1:-$HOME/d/llm/relate/surfaces/relate-wasm/pkg}"; D="$(dirname "$0")/../wasm"; mkdir -p "$D"
cp "$PKG"/relate.js "$PKG"/relate_bg.wasm "$PKG"/envelope.js "$PKG"/trap.js "$D"/ && cp -r "$PKG"/snippets "$D"/ && echo "synced $PKG -> $D"
