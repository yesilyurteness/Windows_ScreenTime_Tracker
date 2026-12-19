"""Maps process names to categories and display names. Compared without case."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.analytics.usage import SYSTEM_PROCESSES

OTHER = "Other"
SYSTEM = "System"
# The order is fixed, because each category keeps its colour and place in every chart.
CATEGORIES = ("Development", "Browser", "Chat and AI", "Media", OTHER, SYSTEM)

_SYSTEM_CATEGORIES = {name.lower(): SYSTEM for name in SYSTEM_PROCESSES}


class CategoryError(Exception):
    """The category file cannot be read or contains invalid values."""


@dataclass(frozen=True)
class CategoryMap:
    """The keys are process names in lower case."""

    categories: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)

    def category_of(self, process: str) -> str:
        key = process.lower()
        return self.categories.get(key) or _SYSTEM_CATEGORIES.get(key, OTHER)

    def name_of(self, process: str) -> str:
        return self.names.get(process.lower()) or process.removesuffix(".exe")


def load_categories(defaults: Path, user_file: Path | None) -> tuple[CategoryMap, str | None]:
    """Return the mapping and, if a file was ignored, the reason.

    The entries of the user file are added to the default ones and win over them.
    """
    problems = []
    mapping = CategoryMap()
    for path in (defaults, user_file):
        if path is None:
            continue
        try:
            added = _read(path)
        except CategoryError as error:
            problems.append(f"{path.name}: {error}")
            continue
        mapping = CategoryMap(
            mapping.categories | added.categories, mapping.names | added.names
        )
    return mapping, "\n".join(problems) or None


def parse_categories(raw: object) -> CategoryMap:
    if raw is None:  # An empty file, or one with comments only.
        return CategoryMap()
    if not isinstance(raw, dict) or not set(raw) <= {"categories", "names"}:
        found = f", found {', '.join(map(str, raw))}" if isinstance(raw, dict) else ""
        raise CategoryError(f"only the sections categories and names are allowed{found}")

    categories: dict[str, str] = {}
    for category, processes in _section(raw, "categories").items():
        if category not in CATEGORIES:
            raise CategoryError(f"unknown category {category!r}, use {', '.join(CATEGORIES)}")
        if not isinstance(processes, list | None):
            raise CategoryError(f"{category} must be a list of process names")
        for process in processes or []:
            if not isinstance(process, str):
                raise CategoryError(f"{process!r} in {category} is not a process name")
            if categories.setdefault(process.lower(), category) != category:
                raise CategoryError(f"{process} is in more than one category")

    names = {}
    for process, name in _section(raw, "names").items():
        if not (isinstance(process, str) and isinstance(name, str)):
            raise CategoryError(f"the name of {process} must be text")
        names[process.lower()] = name
    return CategoryMap(categories, names)


def _section(raw: dict, key: str) -> dict:
    section = raw.get(key)
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise CategoryError(f"{key} must contain entries such as 'name: value'")
    return section


def _read(path: Path) -> CategoryMap:
    try:
        return parse_categories(yaml.safe_load(path.read_text(encoding="utf-8-sig")))
    except OSError as error:
        raise CategoryError(f"cannot be read ({error.strerror})") from error
    except UnicodeDecodeError as error:
        raise CategoryError("is not saved as UTF-8") from error
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise CategoryError(f"is not valid YAML{where}") from error
