"""Check repository-relative Markdown links and keep learner files off main."""

from __future__ import annotations

import os
import posixpath
import subprocess
import unicodedata
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from catalog import EXERCISES
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[2]
NONPUBLIC = (
    ".claude/commands/client-plt02.md",
    ".opencode/command/client-plt02.md",
    "checks/plt02_fixtures/",
    "platform/plt02/cmms/",
)
# Existing fixtures can sit under an exercise's owned paths. Review individual
# additions to this list when a new module genuinely needs one.
STARTER_FILES = {
    ".gitignore",
    "legacy/report/README.md",
    "legacy/report/__init__.py",
    "legacy/report/__main__.py",
    "legacy/report/report.py",
    "legacy/report/tests/test_report.py",
    "observability/otel-collector.yaml",
    "observability/prometheus.yml",
    "notes/00_logbook.md",
    "notes/decisions.md",
}


class HTMLLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors = set()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        for field in ("id", "name") if tag == "a" else ("id",):
            if value := attributes.get(field):
                self.anchors.add(value)
        attr = {"a": "href", "img": "src"}.get(tag)
        if value := attributes.get(attr):
            self.links.append(value)


def paths(root: Path) -> set[str]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root, check=True, capture_output=True,
    )
    return {os.fsdecode(name) for name in result.stdout.split(b"\0") if name}


def is_nonpublic(name: str) -> bool:
    return any(name.startswith(item) if item.endswith("/") else name == item for item in NONPUBLIC)


def solution_paths(names: set[str]) -> list[str]:
    return sorted(
        name for name in names - STARTER_FILES
        if (PurePosixPath(name).name != ".gitkeep"
            and (any(exercise.owns(name) for exercise in EXERCISES.values())
                 or name.startswith(("notes/", "capstones/"))
                 or name in {"learning.json", "modes.json"}))
    )


def heading_slug(text: str) -> str:
    return "".join(
        "-" if char.isspace() else char for char in text.lower()
        if char in "-_" or char.isspace() or unicodedata.category(char)[0] in "LMN"
    )


def markdown(path: Path) -> tuple[list[tuple[int, str]], set[str]]:
    tokens = MarkdownIt("commonmark").enable("table").parse(path.read_text(encoding="utf-8"))
    links = []
    headings = set()
    anchors = set()
    for index, block in enumerate(tokens):
        line = block.map[0] + 1 if block.map else 1
        if block.type == "inline" and tokens[index - 1].type == "heading_open":
            text = "".join(child.content for child in block.children or []
                           if child.type in {"text", "code_inline", "image"})
            slug = heading_slug(text)
            unique = slug
            suffix = 1
            while unique in headings:
                unique = f"{slug}-{suffix}"
                suffix += 1
            headings.add(unique)
        for token in (block, *(block.children or [])):
            if token.type in {"link_open", "image"}:
                links.append((line, token.attrGet("href" if token.type == "link_open" else "src")))
            elif token.type in {"html_block", "html_inline"}:
                html = HTMLLinks()
                html.feed(token.content)
                links.extend((line, link) for link in html.links)
                anchors.update(html.anchors)
    return links, headings | anchors


def link_errors(root: Path, names: set[str]) -> list[str]:
    links_by_file = {
        name: markdown(root / name) for name in sorted(names)
        if name.lower().endswith(".md") and not is_nonpublic(name)
        and (root / name).is_file() and not (root / name).is_symlink()
    }
    directories = {str(parent) for name in names for parent in PurePosixPath(name).parents}
    errors = []
    for source, (links, _) in links_by_file.items():
        for line, href in links:
            if not href:
                continue
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            path = unquote(url.path)
            target = posixpath.normpath(
                path.lstrip("/") if path.startswith("/") else posixpath.join(posixpath.dirname(source), path)
            ) if path else source
            fragment = unquote(url.fragment)
            on_disk = target in names and (root / target).exists()
            if not on_disk and target not in directories:
                errors.append(f"{source}:{line}: missing relative target {href}")
            elif fragment and target in links_by_file and fragment not in links_by_file[target][1]:
                errors.append(f"{source}:{line}: missing Markdown anchor {href}")
    return errors


def main() -> int:
    names = paths(ROOT)
    problems = link_errors(ROOT, names)
    problems.extend(f"Learner-owned file: {name}" for name in solution_paths(names))
    if problems:
        print("\n".join(problems))
        return 1
    print("Relative Markdown links are valid and no learner files found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
