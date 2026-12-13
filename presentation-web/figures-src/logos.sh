#!/bin/sh
# Turns the logo PDFs of the Beamer presentation into SVG files in ../src/images (needs pdftocairo from poppler).
# The drawing is not changed, only the file format. Text in the logos becomes paths.
set -eu
cd "$(dirname "$0")"
for pdf in ../../Praesentation/images/tuil-logo.pdf ../../Praesentation/images/imms-logo.pdf; do
  name=$(basename "$pdf" .pdf)
  pdftocairo -svg "$pdf" "../src/images/$name.svg"
  echo "src/images/$name.svg"
done
