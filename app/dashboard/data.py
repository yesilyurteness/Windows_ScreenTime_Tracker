"""Everything the pages read: configuration, settings, category file and database.

The database is opened read-only. Only the settings file and an empty category file are
ever written.
"""

import logging
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st

from app.analytics.categories import CategoryMap, CategoryProblem, load_categories
from app.analytics.sessions import History, build_history
from app.analytics.sites import DEFAULT_SITES_PATH, SITES_FILE_NAME, load_sites
from app.dashboard.localization import Locale
from app.dashboard.settings import Settings, load_settings, save_settings
from app.database.connection import DB_FILE_NAME, open_readonly, readonly_schema_version
from app.database.migrations import SCHEMA_VERSION
from app.database.repository import (
    first_record_time,
    last_interval,
    read_intervals,
    read_system_events,
)
from app.tracker.intervals import Interval
from app.utils.config import Config, load_config
from app.utils.time_utils import local_day_bounds, utc_now

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = PROJECT_DIR / "config.yaml"
DEFAULT_CATEGORIES_PATH = PROJECT_DIR / "config" / "categories.yaml"
CATEGORIES_FILE_NAME = "categories.yaml"
CACHE_SECONDS = 15

logger = logging.getLogger(__name__)

_UNSAVED = "unsaved_settings"
_CATEGORIES_TEMPLATE = """\
# Your categories and display names for the dashboard.
# They win over the default ones in config/categories.yaml of the project.
# Categories: Development, Browser, AI, Meeting, Social media, Music, Other, System
# Process names are compared without case. Reload the page after a change.
#
# categories:
#   Development:
#     - example.exe
# names:
#   example.exe: Example
"""


@dataclass(frozen=True)
class Context:
    """What every page needs. Created again for each run."""

    config: Config
    settings: Settings
    locale: Locale
    categories: CategoryMap  # With the categories of the known sites.
    category_problems: tuple[CategoryProblem, ...]
    site_problems: tuple[CategoryProblem, ...] = ()

    @property
    def settings_unsaved(self) -> bool:
        return _UNSAVED in st.session_state


def load_context() -> Context:
    """Raises ConfigError."""
    config = load_config(CONFIG_PATH)
    settings = st.session_state.get(_UNSAVED) or load_settings(config.data_dir)
    user_file = config.data_dir / CATEGORIES_FILE_NAME
    categories, problems = load_categories(
        DEFAULT_CATEGORIES_PATH, user_file if user_file.exists() else None
    )
    sites_file = config.data_dir / SITES_FILE_NAME
    sites, site_problems = load_sites(
        DEFAULT_SITES_PATH, sites_file if sites_file.exists() else None
    )
    _log_new_problems(problems, site_problems)
    categories = replace(categories, site_categories=sites.categories)
    return Context(
        config, settings, Locale(settings.language), categories, problems, site_problems
    )


_logged: tuple[tuple[CategoryProblem, ...], ...] = ((), ())


def _log_new_problems(
    problems: tuple[CategoryProblem, ...], site_problems: tuple[CategoryProblem, ...]
) -> None:
    """Every click runs the page again, so the same problem is logged only once."""
    global _logged
    if (problems, site_problems) != _logged:
        for problem in problems:
            logger.warning("Category file ignored: %s", problem)
        for problem in site_problems:
            logger.warning("Site file ignored: %s", problem)
        _logged = (problems, site_problems)


def change_settings(context: Context, **changes: str) -> None:
    """Save the settings. If that fails, they apply to the current tab only."""
    settings = replace(context.settings, **changes)
    try:
        save_settings(context.config.data_dir, settings)
    except OSError:
        st.session_state[_UNSAVED] = settings
    else:
        st.session_state.pop(_UNSAVED, None)


def create_category_file(data_dir: Path) -> None:
    """Create the user's category file with comments only, if there is none."""
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        with open(data_dir / CATEGORIES_FILE_NAME, "x", encoding="utf-8") as file:
            file.write(_CATEGORIES_TEMPLATE)
    except FileExistsError:
        pass


def read_period(config: Config, first: date, last: date) -> list[Interval]:
    """Intervals that overlap the local days from first to last. Raises DATABASE_ERRORS."""
    start, end = local_day_bounds(first)[0], local_day_bounds(last)[1]
    return _intervals(str(config.data_dir), start, end)


def read_history(config: Config, day: date) -> History:
    """Computer runs and sessions, as in run.py --sessions, but without a new import.

    Events after the last start of the tracker can therefore be missing.
    """
    # Intervals after the day show whether the tracker was started again.
    return _history(str(config.data_dir), local_day_bounds(day)[0] - timedelta(days=1))


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def schema_outdated(data_dir: str) -> bool:
    """The database is older than this version, because the tracker was not restarted."""
    version = readonly_schema_version(Path(data_dir))
    return version is not None and version < SCHEMA_VERSION


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def read_last_record(data_dir: str) -> tuple[datetime, datetime, str] | None:
    return _read(data_dir, last_interval, None)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _intervals(data_dir: str, start: datetime, end: datetime) -> list[Interval]:
    return _read(data_dir, lambda connection: read_intervals(connection, start, end), [])


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _history(data_dir: str, start: datetime) -> History:
    now = utc_now()
    events, intervals, first_record = _read(
        data_dir,
        lambda connection: (
            read_system_events(connection),
            read_intervals(connection, start, now + timedelta(days=1)),
            first_record_time(connection),
        ),
        ([], [], None),
    )
    return build_history(events, intervals, now, first_record)


def _read(data_dir: str, query, without_database):
    if not (Path(data_dir) / DB_FILE_NAME).exists():
        return without_database
    engine = open_readonly(Path(data_dir))
    try:
        with engine.connect() as connection:
            return query(connection)
    finally:
        engine.dispose()
