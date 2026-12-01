#!/usr/bin/env python3
"""Erzeugt testverzeichnis.tex aus den echten Testdateien (Anhang B des Pflichtenhefts)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GROUPS = [
    ("T1", "rion/tests/test_archive.py", "Archivprüfung und Entpacken (RION)"),
    ("T2", "rion/tests/test_resolver.py", "Auflösung der Abhängigkeiten (RION)"),
    ("T3", "rion/tests/test_installer.py", "Installieren, Entfernen, Prüfen, Lockfile, Aktualisieren (RION)"),
    ("T4", ["rion/tests/test_config.py", "rion/tests/test_cli_config.py"],
     "Konfigurationsdatei, Befehle rion config, Token-Datei, Migration, Übertragungsregeln (RION)"),
    ("T5", "rion/tests/test_api.py", "HTTP-Client gegen einen lokalen Server (RION)"),
    ("T6", "inor/tests/test_auth.py", "Hashing, Eingabeprüfung und Datenbank (INOR)"),
    ("T7", "inor/tests/test_auth_api.py", "Anmeldung, Token, Sperrung, Rollen, Audit (INOR)"),
    ("T8", "inor/tests/test_packages.py", "Pakete, Rechte, Archive, Betrieb (INOR)"),
    ("T9", "inor/tests/test_cli.py", "Verwaltungs-Kommandozeile (INOR)"),
    ("T10", "tests/e2e/test_end_to_end.py", "End-to-End mit echtem Server"),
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


def main() -> None:
    lines = ["% Automatisch erzeugt von gen_testverzeichnis.py, nicht von Hand ändern."]
    total = 0
    counts = []
    for ident, file, title in GROUPS:
        files = [file] if isinstance(file, str) else list(file)
        per_file = [(name, tests_of(ROOT / name)) for name in files]
        count = sum(len(names) for _, classes in per_file for _, names in classes)
        total += count
        counts.append((ident, count))
        lines.append(f"\\subsection*{{{ident}: {title}, {count} Tests}}")
        for name, classes in per_file:
            lines.append(f"\\texttt{{\\detokenize{{{name}}}}}\\par")
            lines.append("{\\footnotesize\\begin{verbatim}")
            for cls, names in classes:
                lines.append(cls)
                lines.extend(f"  {test}" for test in names)
            lines.append("\\end{verbatim}}")
    lines.append(f"\\textbf{{Summe: {total} Tests}}")
    (Path(__file__).parent / "testverzeichnis.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(total, " ".join(f"{i}={c}" for i, c in counts))


if __name__ == "__main__":
    main()
