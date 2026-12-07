#!/usr/bin/env python3
"""Prepare the Hugo site: sync the Markdown documentation, render the slides, copy the PDFs.

Run from the repository root or from site/. Needs pdftoppm and pdftotext (poppler).
Usage: python3 site/prepare.py [--pdf-dir DIR]
"""
import argparse
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
REPO_URL = "https://github.com/eskopp/IMMS-PackageManager"

# Documentation pages in sidebar order: (English source, German source, URL name, German title).
# The English sources are the documents in docs/ and examples/, the German ones are in docs/de/.
DOCS = [
    ("docs/quickstart.md", "docs/de/quickstart.md", "quickstart", "Schnellstart"),
    ("docs/architecture.md", "docs/de/architecture.md", "architecture", "Aufbau"),
    ("docs/package-format.md", "docs/de/package-format.md", "package-format", "Paketformat"),
    ("docs/dependency-resolution.md", "docs/de/dependency-resolution.md", "dependency-resolution",
     "Auflösung von Abhängigkeiten"),
    ("docs/cli.md", "docs/de/cli.md", "cli", "Befehle"),
    ("docs/configuration.md", "docs/de/configuration.md", "configuration", "Konfiguration"),
    ("docs/api.md", "docs/de/api.md", "api", "REST-Schnittstelle"),
    ("docs/security.md", "docs/de/security.md", "security", "Sicherheit"),
    ("docs/docker.md", "docs/de/docker.md", "docker", "Docker"),
    ("docs/development.md", "docs/de/development.md", "development", "Entwicklung"),
    ("examples/README.md", "docs/de/examples.md", "examples", "Beispielpakete"),
]

# German is the default language of the site and lives at the root, English lives under /en/
LANGUAGES = {
    "de": {"prefix": "", "content": SITE / "content" / "de" / "docs"},
    "en": {"prefix": "/en", "content": SITE / "content" / "en" / "docs"},
}

# Presentations: (name of the folder under static/slides, PDF in the repository build output)
PRESENTATIONS = [("imms-rion-inor", "Praesentation/imms-rion-inor.pdf")]

# PDFs that are offered for download: (file name, where the build leaves it). They are German.
PDFS = [
    ("Lastenheft.pdf", "docs/spezifikation/Lastenheft.pdf"),
    ("Pflichtenheft.pdf", "docs/spezifikation/Pflichtenheft.pdf"),
    ("Testprotokoll.pdf", "docs/testprotokoll/Testprotokoll.pdf"),
    ("Vergleich.pdf", "docs/vergleich/Vergleich.pdf"),
    ("imms-rion-inor.pdf", "Praesentation/imms-rion-inor.pdf"),
]

SLIDE_WIDTH = 1600
LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)\)")
PROBLEMS: list[str] = []


def route(source: str, target: str, lang: str) -> str:
    """Rewrite a link of a documentation file so that it works on the site, in the language of the page."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
        return target
    path, _, anchor = target.partition("#")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    prefix = LANGUAGES[lang]["prefix"]
    for english, german, name, _ in DOCS:
        if resolved in (english, german):
            return f"{prefix}/docs/{name}/" + (f"#{anchor}" if anchor else "")
    if resolved in (".", ""):
        return prefix + "/"
    if not (ROOT / resolved).exists():
        PROBLEMS.append(f"{source}: the link {target} leads to {resolved}, which does not exist")
    kind = "tree" if (ROOT / resolved).is_dir() else "blob"
    return f"{REPO_URL}/{kind}/main/{resolved}"


def write_fallback(target: Path, weight: int, name: str, title: str, english: str) -> None:
    """A German page for a document that is not translated yet: the English text under a short note."""
    text = (ROOT / english).read_text(encoding="utf-8")
    match = re.match(r"#\s+(.+?)\s*\n", text)
    body = LINK.sub(lambda m: f"[{m.group(1)}]({route(english, m.group(2), 'de')})", text[match.end():] if match else text)
    note = ('{{< callout type="info" >}}\nDiese Seite ist noch nicht ins Deutsche übersetzt, hier steht die '
            'englische Fassung.\n{{< /callout >}}\n\n')
    front = f'---\ntitle: "{title}"\nweight: {weight}\n---\n'
    (target / f"{name}.md").write_text(front + note + body.lstrip("\n"), encoding="utf-8")


def sync_docs() -> None:
    stubs = []
    for lang, config in LANGUAGES.items():
        target_dir = config["content"]
        target_dir.mkdir(parents=True, exist_ok=True)
        for old in target_dir.glob("*.md"):
            if old.name != "_index.md":
                old.unlink()
        for weight, (english, german, name, german_title) in enumerate(DOCS, start=1):
            source = english if lang == "en" else german
            if not (ROOT / source).is_file():
                if lang == "en":
                    sys.exit(f"{source}: not found")
                write_fallback(target_dir, weight, name, german_title, english)
                stubs.append(name)
                continue
            text = (ROOT / source).read_text(encoding="utf-8")
            match = re.match(r"#\s+(.+?)\s*\n", text)
            if not match:
                sys.exit(f"{source}: no title on the first line")
            title = match.group(1).replace('"', '\\"')
            body = LINK.sub(lambda m: f"[{m.group(1)}]({route(source, m.group(2), lang)})", text[match.end():])
            front = f'---\ntitle: "{title}"\nweight: {weight}\n---\n'
            (target_dir / f"{name}.md").write_text(front + body.lstrip("\n"), encoding="utf-8")
    print(f"docs: {len(DOCS)} pages in two languages, {len(stubs)} German pages are not translated yet")
    if PROBLEMS:
        sys.exit("broken links:\n  " + "\n  ".join(PROBLEMS))


def find(relative: str, pdf_dir: Path | None) -> Path | None:
    candidates = [ROOT / relative]
    if pdf_dir:
        candidates.insert(0, pdf_dir / Path(relative).name)
    return next((c for c in candidates if c.is_file()), None)


def render_slides(pdf_dir: Path | None) -> None:
    for name, relative in PRESENTATIONS:
        pdf = find(relative, pdf_dir)
        out = SITE / "static" / "slides" / name
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        if not pdf:
            sys.exit(f"slides: {relative} not found, build the PDFs first")
        subprocess.run(["pdftoppm", "-png", "-scale-to-x", str(SLIDE_WIDTH), "-scale-to-y", "-1",
                        str(pdf), str(out / "slide")], check=True)
        pages = sorted(out.glob("slide-*.png"))
        for index, image in enumerate(pages, start=1):
            number = f"{index:02d}"
            image.rename(out / f"slide-{number}.png")
            subprocess.run(["pdftotext", "-f", str(index), "-l", str(index), "-layout", str(pdf),
                            str(out / f"slide-{number}.txt")], check=True)
        print(f"slides: {name}, {len(pages)} slides")


def copy_pdfs(pdf_dir: Path | None) -> None:
    out = SITE / "static" / "pdf"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for name, relative in PDFS:
        pdf = find(relative, pdf_dir)
        if not pdf:
            sys.exit(f"pdf: {relative} not found, build the PDFs first")
        shutil.copy2(pdf, out / name)
    print(f"pdf: {len(PDFS)} files")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, help="folder with the built PDFs (default: where the build leaves them)")
    parser.add_argument("--docs-only", action="store_true", help="only sync the documentation, skip slides and PDFs")
    args = parser.parse_args()
    sync_docs()
    if not args.docs_only:
        render_slides(args.pdf_dir)
        copy_pdfs(args.pdf_dir)


if __name__ == "__main__":
    main()
