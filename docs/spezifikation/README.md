# Lastenheft und Pflichtenheft

Beide Dokumente sind auf Deutsch und als Entwurf zur Durchsicht gedacht.

| Datei | Inhalt |
|---|---|
| `Lastenheft.tex` | Was RION und INOR leisten sollen, mit Herkunft jeder Anforderung |
| `Pflichtenheft.tex` | Wie jede Anforderung umgesetzt ist, mit Status und Nachweis |
| `vorspann.tex` | Gemeinsamer Vorspann und Titelseite |
| `testverzeichnis.tex` | Anhang B des Pflichtenhefts, wird beim Bauen aus dem Quelltext erzeugt (nicht im Repository) |
| `stand.tex` | Das Datum (Makro `\stand`) ist das Datum des letzten Commits, ebenfalls erzeugt |
| `testgruppen.tex`, `testzahlen.tex` | Tabelle der Testgruppen und die Anzahlen der Tests als LaTeX-Makros, ebenfalls erzeugt. Das Pflichtenheft und die Präsentation nennen die Zahlen daraus, sie stehen nirgends von Hand |
| `gen_testverzeichnis.py` | Erzeugt `testverzeichnis.tex`, `testgruppen.tex` und `testzahlen.tex` aus den Testdateien. Neue Testdatei? Dann in `GROUPS` eintragen |
| `images/` | Logo der TU Ilmenau (aus der Vorlage der Universität) und Logo des IMMS (von der Webseite des Instituts) |
| `build.sh` | Baut beide PDFs (drei Durchläufe je Dokument) |

Bauen: `python3 gen_testverzeichnis.py && ./build.sh` (benötigt `pdflatex` mit KOMA-Script).
Nach jeder Änderung an den Tests zuerst `gen_testverzeichnis.py` laufen lassen, damit Anhang B
und die Testzahlen stimmen.

Die PDFs liegen nicht im Repository. GitHub Actions (Workflow `docs-pdf`) baut sie bei jeder Änderung an den
Quellen und hält sie als Artefakt bereit.

Beide Dokumente wurden mit KI-Unterstützung erstellt (Claude, Anthropic), auf Anweisung von Erik Skopp.
