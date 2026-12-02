#!/usr/bin/env bash
# Baut Lastenheft.pdf und Pflichtenheft.pdf (zwei Durchläufe je Dokument).
set -euo pipefail
cd "$(dirname "$0")"
python3 gen_testverzeichnis.py >/dev/null
for doc in Lastenheft Pflichtenheft; do
  [ -f "$doc.tex" ] || continue
  for pass in 1 2 3; do
    pdflatex -interaction=nonstopmode -halt-on-error "$doc.tex" >/dev/null
  done
  echo "gebaut: $doc.pdf"
done
