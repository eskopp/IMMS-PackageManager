# Testprotokoll des Praxistests

Das Protokoll des Praxistests von RION und INOR auf einem echten Server (1. Dezember 2026), gesetzt in LaTeX.

| Datei | Inhalt |
|---|---|
| `Testprotokoll.tex` / `.pdf` | Das Protokoll mit Umgebung, Durchführung, Messwerten, Befunden und Empfehlungen |
| `ergebnisse.tsv` | Die erfassten Ergebnisse, eine Zeile je Prüfgruppe. Quelle für Anhang A und die Abdeckung |
| `gen_protokoll.py` | Erzeugt `ergebnisse.tex`, `abdeckung.tex`, `zahlen.tex` und, mit angegebenem Rohdatenordner, `rohauszuege.tex` |
| `build.sh` | Baut das PDF (drei Durchläufe) |

Die vollständigen Rohprotokolle (jeder Befehl mit Zeitpunkt, Dauer und Ausgabe) liegen beim Tester und sind nicht im
Repository, weil sie die IP-Adresse des Servers und lokale Pfade enthalten. Die Auszüge in Anhang B sind maskiert.

Bauen: `./build.sh` (ohne Rohdaten bleibt `rohauszuege.tex` unverändert) oder `./build.sh ORDNER_MIT_ROHDATEIEN`.
Die Abdeckung wird gegen `../spezifikation/Lastenheft.tex` gerechnet.

Die PDFs und die erzeugten `.tex`-Dateien baut GitHub Actions (Workflow `docs-pdf`) bei jeder Änderung an den Quellen
und committet sie auf `main`. Das lokale Bauen ist nur zum Ausprobieren nötig.

Das Protokoll wurde mit KI-Unterstützung erstellt (Claude, Anthropic), auf Anweisung von Erik Skopp.
