"""Maps process names to categories and display names. Compared without case."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.analytics.usage import SYSTEM_PROCESSES

OTHER = "Other"
SYSTEM = "System"
SOCIAL_MEDIA = "Social media"
# The order is fixed, because each category keeps its place in every chart. Its colour
# belongs to the name, not to the place: see charts.CATEGORY_COLORS.
CATEGORIES = (
    "Development",
    "Browser",
    "AI",
    "Meeting",
    SOCIAL_MEDIA,
    "Music",
    OTHER,
    SYSTEM,
)
# Names of earlier versions that files may still use. They are accepted without a warning.
OLD_NAMES = {"Chat and AI": "AI"}


def current_name(category: object) -> object:
    """The category under its current name. Anything else is returned unchanged."""
    return OLD_NAMES.get(category, category) if isinstance(category, str) else category

_SYSTEM_CATEGORIES = {name.lower(): SYSTEM for name in SYSTEM_PROCESSES}


class CategoryError(Exception):
    """The category file cannot be read or contains invalid values.

    The dashboard has a text for every code, with the values filled in.
    """

    def __init__(self, code: str, **values: object) -> None:
        super().__init__(code)
        self.code = code
        self.values = values


@dataclass(frozen=True)
class CategoryProblem:
    """Why a file was ignored."""

    file: str
    code: str
    values: dict[str, object] = field(default_factory=dict)

    def __str__(self) -> str:
        """For the log, which contains no process names. The values are therefore left out."""
        return f"{self.file}: {self.code.replace('_', ' ')}"


@dataclass(frozen=True)
class CategoryMap:
    """The keys are process names in lower case. site_categories: site name to category."""

    categories: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    site_categories: dict[str, str] = field(default_factory=dict)

    def category_of(self, process: str, site: str | None = None) -> str:
        """A known site decides the category. Without one, the process does."""
        if site is not None and site in self.site_categories:
            return self.site_categories[site]
        key = process.lower()
        return self.categories.get(key) or _SYSTEM_CATEGORIES.get(key, OTHER)

    def name_of(self, process: str) -> str:
        return self.names.get(process.lower()) or process.removesuffix(".exe")


def load_categories(
    defaults: Path, user_file: Path | None
) -> tuple[CategoryMap, tuple[CategoryProblem, ...]]:
    """Return the mapping and the reason for each file that was ignored.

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
            problems.append(CategoryProblem(path.name, error.code, error.values))
            continue
        mapping = CategoryMap(
            mapping.categories | added.categories, mapping.names | added.names
        )
    return mapping, tuple(problems)


def parse_categories(raw: object) -> CategoryMap:
    if raw is None:  # An empty file, or one with comments only.
        return CategoryMap()
    if not isinstance(raw, dict):
        raise CategoryError("no_sections")
    if unknown := [str(key) for key in raw if key not in ("categories", "names")]:
        raise CategoryError("unknown_section", found=", ".join(unknown))

    categories: dict[str, str] = {}
    for category, processes in _section(raw, "categories").items():
        category = current_name(category)
        if category not in CATEGORIES:
            raise CategoryError(
                "unknown_category", category=category, allowed=", ".join(CATEGORIES)
            )
        if not isinstance(processes, list | None):
            raise CategoryError("not_a_list", category=category)
        for process in processes or []:
            if not isinstance(process, str):
                raise CategoryError("not_a_process_name", value=process, category=category)
            if categories.setdefault(process.lower(), category) != category:
                raise CategoryError("duplicate_process", process=process)

    names = {}
    for process, name in _section(raw, "names").items():
        if not (isinstance(process, str) and isinstance(name, str)):
            raise CategoryError("name_is_not_text", process=process)
        names[process.lower()] = name
    return CategoryMap(categories, names)


def _section(raw: dict, key: str) -> dict:
    section = raw.get(key)
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise CategoryError("no_entries", section=key)
    return section


def _read(path: Path) -> CategoryMap:
    try:
        return parse_categories(yaml.safe_load(path.read_text(encoding="utf-8-sig")))
    except OSError as error:
        raise CategoryError("cannot_be_read", number=error.errno) from error
    except UnicodeDecodeError as error:
        raise CategoryError("not_utf_8") from error
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        if mark is None:
            raise CategoryError("not_yaml") from error
        raise CategoryError("not_yaml_in_line", line=mark.line + 1) from error
