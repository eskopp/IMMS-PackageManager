# Vergleich 2022 und heute

Eine Übersicht, was sich zwischen dem Studierendenprojekt von 2022 (Ordner `client/` und `server/`, Tag `uni-2022`)
und dem heutigen Stand von RION und INOR (Ordner `rion/` und `inor/`) geändert hat.

| Datei | Inhalt |
|---|---|
| `Vergleich.tex` | Das Dokument: Zahlen, Vergleichstabelle, ausprobierte Befunde zum Stand 2022, was fehlt |
| `build.sh` | Baut das PDF (drei Durchläufe) |

Das PDF liegt nicht im Repository. GitHub Actions (Workflow `docs-pdf`) baut es bei jeder Änderung an den
Quellen und hält es als Artefakt bereit. Lokal: `make vergleich`.

Die Befunde zum Stand 2022 sind in einem leeren Ordner mit eigenem Home-Verzeichnis ausprobiert worden. Im Dokument
steht bei jedem Befund, ob er ausgeführt oder nur im Code gelesen wurde.

Das Dokument wurde mit KI-Unterstützung erstellt (Claude, Anthropic), auf Anweisung von Erik Skopp.
