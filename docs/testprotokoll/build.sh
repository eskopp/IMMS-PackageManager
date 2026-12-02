#!/usr/bin/env bash
# Baut Testprotokoll.pdf (drei Durchläufe). Die datengetriebenen Teile erzeugt gen_protokoll.py.
set -euo pipefail
cd "$(dirname "$0")"
python3 ../spezifikation/gen_testverzeichnis.py >/dev/null
python3 gen_protokoll.py "$@" >/dev/null
for pass in 1 2 3; do pdflatex -interaction=nonstopmode -halt-on-error Testprotokoll.tex >/dev/null; done
echo "gebaut: Testprotokoll.pdf"
