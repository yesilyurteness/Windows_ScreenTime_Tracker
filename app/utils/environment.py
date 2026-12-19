"""Checks at startup that the tracker runs in the project's .venv with its packages.

Uses only the standard library, because it must work when the packages are missing.
"""

import importlib
import os
import sys
from pathlib import Path

# What the tracker needs. The dashboard packages are not checked.
REQUIRED_MODULES = (
    "win32api",
    "win32event",
    "win32evtlog",
    "win32gui",
    "win32process",
    "win32ts",
    "psutil",
    "comtypes",
    "pycaw",
    "sqlalchemy",
    "yaml",
)


def find_problems(project: Path) -> list[str]:
    """Return one line per problem. Empty if the environment is complete."""
    problems = []
    expected = project / ".venv"
    if _normalized(sys.prefix) != _normalized(expected):
        problems.append(f"Python runs in {sys.prefix} instead of {expected}")
    for name in REQUIRED_MODULES:
        try:
            importlib.import_module(name)
        except Exception as error:  # A damaged package can raise anything.
            problems.append(f"Package cannot be imported: {name} ({type(error).__name__})")
    return problems


def _normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(path))
