# Lastenheft und Pflichtenheft

Beide Dokumente sind auf Deutsch und als Entwurf zur Durchsicht gedacht.

| Datei | Inhalt |
|---|---|
| `Lastenheft.tex` / `.pdf` | Was RION und INOR leisten sollen, mit Herkunft jeder Anforderung |
| `Pflichtenheft.tex` / `.pdf` | Wie jede Anforderung umgesetzt ist, mit Status und Nachweis |
| `vorspann.tex` | Gemeinsamer Vorspann und Titelseite |
| `testverzeichnis.tex` | Anhang B des Pflichtenhefts, erzeugt aus dem Quelltext |
| `gen_testverzeichnis.py` | Erzeugt `testverzeichnis.tex` aus den Testdateien |
| `images/` | Logo der TU Ilmenau (aus der Vorlage der Universität) und Logo des IMMS (von der Webseite des Instituts) |
| `build.sh` | Baut beide PDFs (drei Durchläufe je Dokument) |

Bauen: `python3 gen_testverzeichnis.py && ./build.sh` (benötigt `pdflatex` mit KOMA-Script).
Nach jeder Änderung an den Tests zuerst `gen_testverzeichnis.py` laufen lassen, damit Anhang B
und die Testzahlen stimmen.

Die PDFs und die erzeugten `.tex`-Dateien baut GitHub Actions (Workflow `docs-pdf`) bei jeder Änderung an den Quellen
und committet sie auf `main`. Das lokale Bauen ist nur zum Ausprobieren nötig.

Beide Dokumente wurden mit KI-Unterstützung erstellt (Claude, Anthropic), auf Anweisung von Erik Skopp.
