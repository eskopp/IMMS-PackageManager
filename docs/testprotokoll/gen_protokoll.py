#!/usr/bin/env python3
"""Erzeugt die datengetriebenen Teile des Testprotokolls.

Aufruf:  python3 gen_protokoll.py [ORDNER_MIT_ROHDATEIEN]

Aus ergebnisse.tsv entstehen immer:
  ergebnisse.tex   Anhang A, die bereinigte Ergebnisliste
  abdeckung.tex    welche Anforderungen des Lastenhefts ein Praxistest berührt hat
  zahlen.tex       Zählwerte für den Fließtext

Nur wenn der Ordner mit den Rohdateien angegeben wird, entsteht außerdem
  rohauszuege.tex  Anhang B, maskierte Auszüge aus den Rohprotokollen

Die Rohdateien selbst gehören nicht ins Repository: Sie enthalten die IP-Adresse des
Servers und lokale Pfade. In den Auszügen sind beide maskiert.
"""
import csv
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LASTENHEFT = HERE.parent / "spezifikation" / "Lastenheft.tex"

STATUS = {"bestanden": r"\sB", "teilweise": r"\sT", "fehlgeschlagen": r"\sF", "info": r"\sI"}

# Auszüge für Anhang B: (Kennung, Zeilenlimit)
EXCERPTS = [
    ("PT-00a", 22), ("PT-02b", 30), ("PT-06", 34), ("PT-11a", 12), ("PT-12b", 14),
    ("PT-13a", 10), ("PT-17c", 8), ("PT-17e", 8), ("PT-18i", 8), ("PT-20h", 8),
    ("PT-21d", 12), ("PT-21g", 8), ("PT-22b", 14), ("PT-22d", 14), ("PT-22e", 14),
    ("PT-23a", 26), ("PT-23d", 22), ("PT-23f", 12), ("PT-24b-1", 8), ("PT-26a", 6),
    ("PT-26c", 12), ("PT-27b-traversal", 8), ("PT-27d", 10), ("PT-28b", 8),
    ("PT-28d", 8), ("PT-30c", 8),
]

MASKS = [
    (re.compile(r"62\.83\.131\.95"), "<Server-IPv4>"),
    (re.compile(r"2a03:4000:[0-9a-f:]+"), "<Server-IPv6>"),
    (re.compile(r"/tmp/claude-1000/[^ \n]*?/scratchpad/pt/?"), "<Testordner>/"),
    (re.compile(r"/home/erik"), "~"),
    (re.compile(r"\berik erik\b"), "nutzer nutzer"),
    (re.compile(r"(Bearer )[A-Za-z0-9_-]{20,}"), r"\1<maskiert>"),
]


def mask(text: str) -> str:
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    return text


def tex(text: str) -> str:
    """Maskiert Sonderzeichen für LaTeX."""
    text = text.replace("--", "-{}-")
    text = text.replace("\\", "\\textbackslash{}")
    for char in "{}":
        text = text.replace(char, "\\" + char)
    for char, repl in (("&", "\\&"), ("%", "\\%"), ("$", "\\$"), ("#", "\\#"), ("_", "\\_"),
                       ("~", "\\textasciitilde{}"), ("^", "\\textasciicircum{}")):
        text = text.replace(char, repl)
    return text.replace("->", "$\\rightarrow$").replace("<", "\\textless{}").replace(">", "\\textgreater{}")


def natural(ident: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", ident)]


def load_results():
    latest = {}
    with (HERE / "ergebnisse.tsv").open(encoding="utf-8") as handle:
        for ident, title, status, requirements, note, stamp in csv.reader(handle, delimiter="\t"):
            latest[ident] = (title, status, requirements, note, stamp)  # der letzte Eintrag gilt
    return dict(sorted(latest.items(), key=lambda item: natural(item[0])))


def requirement_ids(field: str) -> set[str]:
    return {f"LH-{letter}{number}" for letter, number in re.findall(r"(?<![A-Za-z])([A-Z])(\d{2})\b",
                                                                 field.replace("LH-", ""))}


def write_results(results) -> None:
    lines = [r"\begin{longtable}{@{}p{1.5cm}p{2.0cm}p{7.6cm}>{\raggedright\arraybackslash}p{2.9cm}@{}}",
             r"\toprule \textbf{Nr.} & \textbf{Ergebnis} & \textbf{Gegenstand und Bemerkung} & \textbf{Anforderungen}\\ "
             r"\midrule \endhead"]
    for ident, (title, status, requirements, note, _) in results.items():
        body = tex(title) + (r"\par{\footnotesize " + tex(note) + "}" if note and note != "-" else "")
        lines.append(f"{tex(ident)} & {STATUS[status]} & {body} & {{\\footnotesize {tex(requirements)}}}\\\\")
    lines += [r"\bottomrule", r"\end{longtable}"]
    (HERE / "ergebnisse.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_coverage(results) -> tuple[int, int]:
    all_ids = re.findall(r"^(LH-[A-Z]\d{2}) &", LASTENHEFT.read_text(encoding="utf-8"), re.M)
    covered = set()
    for _title, _status, requirements, _note, _stamp in results.values():
        covered |= requirement_ids(requirements)
    covered &= set(all_ids)
    groups = {"F": "Pakete nutzen", "V": "Veröffentlichen", "N": "Benutzer und Rechte", "S": "Sicherheit",
              "B": "Betrieb", "D": "Bedienung und Dokumentation", "U": "Umgebung", "Q": "Qualität",
              "E": "Entwicklung", "R": "Recht"}
    lines = [rf"Von {len(all_ids)} Anforderungen des Lastenhefts hat der Praxistest {len(covered)} berührt "
             rf"({len(covered) * 100 // len(all_ids)}~\%). Berührt heißt: Mindestens ein Testfall in "
             "Anhang A nennt die Anforderung. Es heißt nicht, dass jede Teilaussage der Anforderung "
             "geprüft wurde.\\par\\medskip"]
    lines.append(r"\begin{longtable}{@{}p{3.6cm}p{5.4cm}p{5.4cm}@{}}")
    lines.append(r"\toprule \textbf{Gruppe} & \textbf{berührt} & \textbf{nicht berührt}\\ \midrule \endhead")
    for letter, name in groups.items():
        ids = [i for i in all_ids if i.startswith(f"LH-{letter}")]
        if not ids:
            continue
        done = " ".join(i[3:] for i in ids if i in covered) or "keine"
        left = " ".join(i[3:] for i in ids if i not in covered) or "keine"
        lines.append(f"{tex(name)} & {{\\footnotesize\\texttt{{{done}}}}} & {{\\footnotesize\\texttt{{{left}}}}}\\\\")
    lines += [r"\bottomrule", r"\end{longtable}"]
    (HERE / "abdeckung.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(covered), len(all_ids)


def write_numbers(results, covered: int, total: int) -> None:
    counts = Counter(status for _, status, *_ in results.values())
    stamps = sorted(v[4] for v in results.values())
    macros = {"nGruppen": len(results) - counts.get("info", 0), "nBestanden": counts.get("bestanden", 0),
              "nTeilweise": counts.get("teilweise", 0), "nFehlgeschlagen": counts.get("fehlgeschlagen", 0),
              "nHinweise": counts.get("info", 0), "nAbgedeckt": covered, "nAnforderungen": total,
              "testEnde": stamps[-1][11:16]}
    text = "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items())
    (HERE / "zahlen.tex").write_text(text, encoding="utf-8")


def write_excerpts(raw: Path, results) -> None:
    lines = []
    for ident, limit in EXCERPTS:
        path = raw / f"{ident}.txt"
        if not path.exists():
            continue
        body = [mask(line.rstrip()) for line in path.read_text(encoding="utf-8", errors="replace").splitlines()]
        body = [line for line in body if not re.match(r"^(\{ \[\d+ bytes data\]|\* TLSv1\.3 \((IN|OUT)\))", line)]
        shown = [(line if len(line) <= 92 else line[:91] + "~") for line in body[:limit]]
        if len(body) > limit:
            shown.append(f"... ({len(body) - limit} weitere Zeilen im Rohprotokoll)")
        title = (results.get(ident) or results.get(re.match(r"PT-\d+", ident).group(0)) or ("",))[0]
        lines.append(f"\\subsection*{{{tex(ident)}: {tex(title)}}}")
        lines.append("{\\footnotesize\\begin{verbatim}")
        lines.extend(shown)
        lines.append("\\end{verbatim}}")
    (HERE / "rohauszuege.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    results = load_results()
    write_results(results)
    covered, total = write_coverage(results)
    write_numbers(results, covered, total)
    if len(sys.argv) > 1:
        write_excerpts(Path(sys.argv[1]), results)
    print(f"{len(results)} Einträge, Abdeckung {covered}/{total}")


if __name__ == "__main__":
    main()
