#!/usr/bin/env python3
"""Erzeugt aus den echten Testdateien testverzeichnis.tex (Anhang B des Pflichtenhefts), testgruppen.tex (die
Tabelle der Testgruppen) und testzahlen.tex (die Anzahlen als LaTeX-Makros für Pflichtenheft und Präsentation) und stand.tex (das Datum des
letzten Commits als Makro \\stand). Dateien werden nur neu geschrieben, wenn sich der Inhalt ändert."""
import ast
import datetime
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GROUPS = [
    ("T1", "rion/tests/test_archive.py", "Archivprüfung und Entpacken (RION)"),
    ("T2", "rion/tests/test_resolver.py", "Auflösung der Abhängigkeiten (RION)"),
    ("T3", "rion/tests/test_installer.py", "Installieren, Entfernen, Prüfen, Lockfile, Aktualisieren, Aufräumen nach Abbruch (RION)"),
    ("T4", ["rion/tests/test_config.py", "rion/tests/test_cli_config.py"],
     "Konfigurationsdatei, Befehle rion config, Token-Datei, Migration, Übertragungsregeln (RION)"),
    ("T5", "rion/tests/test_api.py", "HTTP-Client gegen einen lokalen Server (RION)"),
    ("T6", "inor/tests/test_auth.py", "Hashing, Eingabeprüfung und Datenbank (INOR)"),
    ("T7", "inor/tests/test_auth_api.py", "Anmeldung, Token, Sperrung, Rollen, Audit (INOR)"),
    ("T8", "inor/tests/test_packages.py", "Pakete, Rechte, Archive, Betrieb (INOR)"),
    ("T9", "inor/tests/test_cli.py", "Verwaltungs-Kommandozeile (INOR)"),
    ("T10", "tests/e2e/test_end_to_end.py", "End-to-End mit echtem Server"),
    ("T11", "rion/tests/test_interrupt.py", "Abbruch mit Strg-C: kurze Meldung, Rückgabewert 130, Aufräumen (RION)"),
    ("T12", "inor/tests/test_login_load.py", "Begrenzung gleichzeitiger Passwortprüfungen (INOR)"),
]


def tests_of(path: Path) -> list[tuple[str, list[str]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            names = [item.name for item in node.body
                     if isinstance(item, ast.FunctionDef) and item.name.startswith("test_")]
            if names:
                found.append((node.name, names))
    return found


def write_if_changed(path: Path, text: str) -> None:
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def commit_date() -> str:
    """Date of the last commit as DD.MM.YYYY, or today if git is not available."""
    try:
        out = subprocess.run(["git", "log", "-1", "--no-show-signature", "--format=%cd",
                              "--date=format:%d.%m.%Y"], cwd=ROOT, capture_output=True, text=True, check=True)
        if re.fullmatch(r"\d\d\.\d\d\.\d{4}", out.stdout.strip()):
            return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    return datetime.date.today().strftime("%d.%m.%Y")


def package_of(file: str) -> str:
    return {"rion": "RION", "inor": "INOR"}.get(file.split("/")[0], "beide")


def tex(text: str) -> str:
    return re.sub(r"([&%$#_{}])", r"\\\1", text)


def check_all_test_files_are_listed() -> None:
    listed = set()
    for _, file, _ in GROUPS:
        listed.update([file] if isinstance(file, str) else file)
    found = {path.relative_to(ROOT).as_posix()
             for folder in ("rion/tests", "inor/tests", "tests/e2e")
             for path in (ROOT / folder).glob("test_*.py")}
    missing = sorted(found - listed)
    if missing:
        sys.exit("Testdateien ohne Gruppe in GROUPS (gen_testverzeichnis.py), sie würden nicht gezählt: "
                 + ", ".join(missing))


def main() -> None:
    check_all_test_files_are_listed()
    folder = Path(__file__).parent
    lines = ["% Automatisch erzeugt von gen_testverzeichnis.py, nicht von Hand ändern."]
    total = 0
    counts = []
    rows = []
    per_package = {"RION": 0, "INOR": 0, "beide": 0}
    for ident, file, title in GROUPS:
        files = [file] if isinstance(file, str) else list(file)
        per_file = [(name, tests_of(ROOT / name)) for name in files]
        count = sum(len(names) for _, classes in per_file for _, names in classes)
        total += count
        counts.append((ident, count))
        package = package_of(files[0])
        per_package[package] += count
        subject = tex(re.sub(r" \((RION|INOR)\)$", "", title))
        rows.append(f"{ident} & {subject} & {count} & {package}\\\\")
        lines.append(f"\\subsection*{{{ident}: {title}, {count} Tests}}")
        for name, classes in per_file:
            lines.append(f"\\texttt{{\\detokenize{{{name}}}}}\\par")
            lines.append("{\\footnotesize\\begin{verbatim}")
            for cls, names in classes:
                lines.append(cls)
                lines.extend(f"  {test}" for test in names)
            lines.append("\\end{verbatim}}")
    lines.append(f"\\textbf{{Summe: {total} Tests}}")
    write_if_changed(folder / "testverzeichnis.tex", "\n".join(lines) + "\n")
    groups = ["% Automatisch erzeugt von gen_testverzeichnis.py, nicht von Hand ändern.",
              "\\begin{longtable}{@{}p{1.6cm}p{8.1cm}p{1.7cm}p{2.4cm}@{}}",
              "\\toprule \\textbf{Gruppe} & \\textbf{Gegenstand} & \\textbf{Anzahl} & \\textbf{Paket}\\\\ \\midrule \\endhead",
              *rows, "\\midrule",
              f"\\multicolumn{{2}}{{@{{}}l}}{{\\textbf{{Summe}}}} & \\textbf{{{total}}} & \\\\",
              "\\bottomrule", "\\end{longtable}"]
    write_if_changed(folder / "testgruppen.tex", "\n".join(groups) + "\n")
    numbers = ["% Automatisch erzeugt von gen_testverzeichnis.py, nicht von Hand ändern.",
               f"\\newcommand{{\\ztGesamt}}{{{total}}}",
               f"\\newcommand{{\\ztRion}}{{{per_package['RION']}}}",
               f"\\newcommand{{\\ztInor}}{{{per_package['INOR']}}}",
               f"\\newcommand{{\\ztEnde}}{{{per_package['beide']}}}",
               f"\\newcommand{{\\ztGruppen}}{{{len(GROUPS)}}}"]
    write_if_changed(folder / "testzahlen.tex", "\n".join(numbers) + "\n")
    stand = ["% Automatisch erzeugt von gen_testverzeichnis.py, nicht von Hand ändern.",
             f"\\newcommand{{\\stand}}{{{commit_date()}}}"]
    write_if_changed(folder / "stand.tex", "\n".join(stand) + "\n")
    print(total, " ".join(f"{i}={c}" for i, c in counts))


if __name__ == "__main__":
    main()
