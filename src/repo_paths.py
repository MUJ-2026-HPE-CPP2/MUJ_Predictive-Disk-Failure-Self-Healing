
"""Write paths inside this repository as repo-relative paths.

Logs and reports are committed, and a path that starts at the filesystem root
names the machine and user that produced it. This module rewrites repository
paths in text and provides a helper for converting paths to repo-relative form.

Standard library only, so scripts and git hooks can use it without the
project's environment.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _root_spellings() -> list[str]:
    """Return possible spellings of the repository root, longest first."""
    spellings = {
        str(REPO_ROOT),
        os.path.abspath(Path(__file__).parents[1]),
    }

    pwd = os.environ.get("PWD")
    if pwd and os.path.isabs(pwd):
        try:
            if Path(pwd).resolve() == REPO_ROOT:
                spellings.add(pwd.rstrip("/\\"))
        except OSError:
            pass

    return sorted(
        (s for s in spellings if s not in ("", "/", "\\")),
        key=len,
        reverse=True,
    )


def _pattern(spellings: list[str]) -> re.Pattern[str]:
    """Match the repository root followed by a separator or valid boundary."""
    roots = "|".join(re.escape(s) for s in spellings)

    return re.compile(
        rf"(?:{roots})(?:[/\\](?=[^\s/\\])|(?![\w/\\\-]|\.[\w\-]))"
    )


_PATTERN = _pattern(_root_spellings())


def relativize_text(text: str) -> str:
    """Rewrite repository-root mentions as repo-relative paths."""
    return _PATTERN.sub(
        lambda match: (
            "" if match.group(0).endswith(("/", "\\")) else "./"
        ),
        text,
    )


def repo_relative(path: str | os.PathLike[str]) -> str:
    """Return a repo-relative path when the path is inside the repository."""
    candidate = Path(path)

    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(REPO_ROOT).as_posix() or "."
        except ValueError:
            return relativize_text(str(path))

    if isinstance(path, os.PathLike):
        return candidate.as_posix()

    return str(path)
