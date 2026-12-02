#!/usr/bin/env bash
# Baut Vergleich.pdf (drei Durchläufe).
set -euo pipefail
cd "$(dirname "$0")"
for pass in 1 2 3; do pdflatex -interaction=nonstopmode -halt-on-error Vergleich.tex >/dev/null; done
echo "gebaut: Vergleich.pdf"
