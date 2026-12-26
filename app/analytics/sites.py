"""Known websites, recognized by the title of a browser window.

The title is only compared in memory. Only the name of a matching site is kept.

A title pattern that begins with a separator, such as "- YouTube", matches a page title that
ends with it, and also the page title "YouTube" alone. One that ends with a separator, such
as "Spotify -", matches a page title that begins with it, and "Spotify" alone. Any other
pattern, such as "ChatGPT", matches only the whole page title. Case does not matter.
The browser's name at the end of the window title and a leading count of unread items,
such as "(3) ", are removed first.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.analytics.categories import CATEGORIES, CategoryError, CategoryProblem, current_name

SITES_FILE_NAME = "sites.yaml"
DEFAULT_SITES_PATH = Path(__file__).resolve().parent.parent.parent / "config" / SITES_FILE_NAME
SEPARATORS = "-|/•·–—:"

_COUNT = re.compile(r"^\(\d+\+?\) ")
_BROWSER_SEPARATOR = " - "


@dataclass(frozen=True)
class SiteMap:
    """patterns: (site name, pattern in lower case), longest pattern first."""

    categories: dict[str, str] = field(default_factory=dict)
    patterns: tuple[tuple[str, str], ...] = ()

    def site_of(self, window_title: str, with_profile: bool = False) -> str | None:
        """The site of a browser window, or None for any other page.

        with_profile: the browser may put the name of its profile between the page and its
        own name, as Edge does. Only then is that part tried as well, because in other
        browsers it is part of the page title, such as in "ChatGPT - Google Search".
        """
        page, separator, _ = window_title.rpartition(_BROWSER_SEPARATOR)
        if not separator:
            return None  # Not a page: browsers end the title of every tab with their name.
        page = _COUNT.sub("", page.strip())
        found = self._match(page)
        if found is None and with_profile:
            rest, separator, _ = page.rpartition(_BROWSER_SEPARATOR)
            found = self._match(_COUNT.sub("", rest.strip())) if separator else None
        return found

    def _match(self, page: str) -> str | None:
        page = page.strip().casefold()
        for site, pattern in self.patterns:
            if pattern[0] in SEPARATORS:
                if page.endswith(" " + pattern) or page == pattern[1:].strip():
                    return site
            elif pattern[-1] in SEPARATORS:
                if page.startswith(pattern + " ") or page == pattern[:-1].strip():
                    return site
            elif page == pattern:
                return site
        return None


def load_sites(
    defaults: Path, user_file: Path | None
) -> tuple[SiteMap, tuple[CategoryProblem, ...]]:
    """Return the sites and the reason for each file that was ignored.

    A site in the user file replaces the default one with the same name.
    """
    problems = []
    sites: dict[str, tuple[str, list[str]]] = {}
    for path in (defaults, user_file):
        if path is None:
            continue
        try:
            sites |= _read(path)
        except CategoryError as error:
            problems.append(CategoryProblem(path.name, error.code, error.values))
    return build_site_map(sites), tuple(problems)


def build_site_map(sites: dict[str, tuple[str, list[str]]]) -> SiteMap:
    patterns = [
        (name, pattern.strip().casefold())
        for name, (_, titles) in sites.items()
        for pattern in titles
    ]
    patterns.sort(key=lambda item: -len(item[1]))
    categories = {name: category for name, (category, _) in sites.items()}
    return SiteMap(categories, tuple(patterns))


def parse_sites(raw: object) -> dict[str, tuple[str, list[str]]]:
    """Site name to its category and title patterns."""
    if raw is None:  # An empty file, or one with comments only.
        return {}
    if not isinstance(raw, dict):
        raise CategoryError("no_sites_section")
    if unknown := [str(key) for key in raw if key != "sites"]:
        raise CategoryError("unknown_sites_section", found=", ".join(unknown))
    section = raw.get("sites")
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise CategoryError("no_entries", section="sites")

    sites = {}
    for name, entry in section.items():
        if not isinstance(name, str) or not isinstance(entry, dict):
            raise CategoryError("site_not_a_mapping", site=name)
        category, titles = current_name(entry.get("category")), entry.get("titles")
        if category not in CATEGORIES:
            raise CategoryError(
                "unknown_site_category", site=name, category=category, allowed=", ".join(CATEGORIES)
            )
        is_list = isinstance(titles, list) and titles
        if not is_list or not all(isinstance(title, str) and title.strip() for title in titles):
            raise CategoryError("site_titles", site=name)
        sites[name] = (category, titles)
    return sites


def _read(path: Path) -> dict[str, tuple[str, list[str]]]:
    try:
        return parse_sites(yaml.safe_load(path.read_text(encoding="utf-8-sig")))
    except OSError as error:
        raise CategoryError("cannot_be_read", number=error.errno) from error
    except UnicodeDecodeError as error:
        raise CategoryError("not_utf_8") from error
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        if mark is None:
            raise CategoryError("not_yaml") from error
        raise CategoryError("not_yaml_in_line", line=mark.line + 1) from error
