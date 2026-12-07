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

# Documentation pages in sidebar order: (source file, URL name). The technical documentation is kept in English
# only, the German site links to it and the old German addresses redirect to the English pages.
DOCS = [
    ("docs/quickstart.md", "quickstart"),
    ("docs/architecture.md", "architecture"),
    ("docs/package-format.md", "package-format"),
    ("docs/dependency-resolution.md", "dependency-resolution"),
    ("docs/cli.md", "cli"),
    ("docs/configuration.md", "configuration"),
    ("docs/api.md", "api"),
    ("docs/security.md", "security"),
    ("docs/docker.md", "docker"),
    ("docs/development.md", "development"),
    ("examples/README.md", "examples"),
]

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


def route(source: str, target: str) -> str:
    """Rewrite a link of a documentation file so that it works on the site."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
        return target
    path, _, anchor = target.partition("#")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    for src, name in DOCS:
        if resolved == src:
            return f"/en/docs/{name}/" + (f"#{anchor}" if anchor else "")
    if resolved in (".", ""):
        return "/en/"
    if not (ROOT / resolved).exists():
        PROBLEMS.append(f"{source}: the link {target} leads to {resolved}, which does not exist")
    kind = "tree" if (ROOT / resolved).is_dir() else "blob"
    return f"{REPO_URL}/{kind}/main/{resolved}"


def sync_docs() -> None:
    target_dir = SITE / "content" / "en" / "docs"
    target_dir.mkdir(parents=True, exist_ok=True)
    for old in target_dir.glob("*.md"):
        if old.name != "_index.md":
            old.unlink()
    titles: dict[str, str] = {}
    for weight, (source, name) in enumerate(DOCS, start=1):
        text = (ROOT / source).read_text(encoding="utf-8")
        match = re.match(r"#\s+(.+?)\s*\n", text)
        if not match:
            sys.exit(f"{source}: no title on the first line")
        title = match.group(1).replace('"', '\\"')
        body = LINK.sub(lambda m: f"[{m.group(1)}]({route(source, m.group(2))})", text[match.end():])
        front = f'---\ntitle: "{title}"\nweight: {weight}\n---\n'
        (target_dir / f"{name}.md").write_text(front + body.lstrip("\n"), encoding="utf-8")
        titles[name] = title
    # The old German addresses of the documentation forward to the English pages, so existing links keep working.
    # The pages are kept apart from the English ones, so the language switch does not pair them.
    forward_dir = SITE / "content" / "de" / "forward"
    shutil.rmtree(forward_dir, ignore_errors=True)
    forward_dir.mkdir(parents=True)
    for _, name in DOCS:
        front = (f'---\ntitle: "{titles[name]}"\ntype: redirect\nurl: /docs/{name}/\ntarget: /en/docs/{name}/\n'
                 f'sitemap:\n  disable: true\nbuild:\n  list: never\n---\n')
        (forward_dir / f"{name}.md").write_text(front, encoding="utf-8")
    print(f"docs: {len(DOCS)} pages, {len(DOCS)} forwards from the German addresses")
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
