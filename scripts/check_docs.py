#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
CODE_FENCE_RE = re.compile(r"^```")
JUNK_RE = re.compile(r"\b(todo|tbd|lorem ipsum|coming soon)\b", re.IGNORECASE)
REMOTE_PREFIXES = ("http://", "https://", "mailto:", "tel:", "data:")


@dataclass
class Issue:
    path: Path
    line: int
    message: str


def default_targets() -> list[Path]:
    docs_dir = Path("docs")
    targets = [Path("README.md")]
    if docs_dir.exists():
        targets.extend(sorted(docs_dir.glob("*.md")))
    return targets


def split_link_target(target: str) -> tuple[str, str]:
    base, _, anchor = target.partition("#")
    base, _, _query = base.partition("?")
    return unquote(base.strip()), anchor.strip()


def check_file(path: Path) -> list[Issue]:
    issues: list[Issue] = []
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if sum(1 for line in lines if CODE_FENCE_RE.match(line.strip())) % 2 != 0:
        issues.append(Issue(path, 1, "Unbalanced fenced code blocks."))

    h1_lines = [index for index, line in enumerate(lines, start=1) if line.startswith("# ")]
    if len(h1_lines) != 1:
        issues.append(Issue(path, 1, f"Expected exactly one H1, found {len(h1_lines)}."))

    in_code_block = False
    current_heading_line = 0
    current_heading_level = 0
    current_heading_has_content = False

    for index, line in enumerate(lines, start=1):
        stripped = line.strip()

        if CODE_FENCE_RE.match(stripped):
            current_heading_has_content = True
            in_code_block = not in_code_block
            continue

        if in_code_block:
            continue

        heading = HEADING_RE.match(line)
        if heading:
            next_level = len(heading.group(1))
            if (
                current_heading_line
                and not current_heading_has_content
                and next_level <= current_heading_level
            ):
                issues.append(
                    Issue(
                        path,
                        current_heading_line,
                        "Heading has no body content before the next peer section.",
                    )
                )
            current_heading_line = index
            current_heading_level = next_level
            current_heading_has_content = False
            continue

        if stripped:
            current_heading_has_content = True
            if JUNK_RE.search(stripped):
                issues.append(Issue(path, index, "Potential placeholder or junk text found."))

        for match in LINK_RE.finditer(line):
            target = match.group(1).strip()
            if not target or target.startswith("#") or target.startswith(REMOTE_PREFIXES):
                continue
            if target.startswith("/"):
                issues.append(
                    Issue(
                        path,
                        index,
                        f"Absolute local path link is not allowed: {target}",
                    )
                )
                continue

            relative_target, _anchor = split_link_target(target)
            if not relative_target:
                continue

            resolved = (path.parent / relative_target).resolve()
            if not resolved.exists():
                issues.append(
                    Issue(
                        path,
                        index,
                        f"Relative link target does not exist: {target}",
                    )
                )

    if current_heading_line and not current_heading_has_content:
        issues.append(
            Issue(
                path,
                current_heading_line,
                "Heading has no body content at end of file.",
            )
        )

    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Markdown docs for common release issues.")
    parser.add_argument("paths", nargs="*", help="Markdown files to check.")
    args = parser.parse_args(argv)

    targets = [Path(item) for item in args.paths] if args.paths else default_targets()
    if not targets:
        print("No markdown files found to check.", file=sys.stderr)
        return 1

    issues: list[Issue] = []
    for target in targets:
        if not target.exists():
            issues.append(Issue(target, 1, "File does not exist."))
            continue
        issues.extend(check_file(target))

    if issues:
        for issue in issues:
            print(f"{issue.path}:{issue.line}: {issue.message}")
        return 1

    print(f"Markdown QA passed for {len(targets)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
