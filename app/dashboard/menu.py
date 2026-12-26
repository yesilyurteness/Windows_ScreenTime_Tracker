"""The parts of the menu around the links of the pages: brand, state of today and settings.

It is the same on every page, and it always shows today, whatever day the page shows.
"""

from datetime import date

import streamlit as st

from app.analytics.sessions import History, current_status
from app.analytics.usage import summarize_day
from app.dashboard import components, data
from app.dashboard.data import Context, change_settings
from app.dashboard.layout import show
from app.dashboard.localization import NO_VALUE
from app.dashboard.settings import LANGUAGES
from app.database.connection import DATABASE_ERRORS
from app.tracker.instance import is_running
from app.utils.time_utils import local_day_bounds, utc_now


def render(context: Context) -> None:
    """The style sheet places the links of Streamlit between the brand and the state."""
    with st.container(key="menu_brand"):
        show(context, components.brand(context.locale))
    with st.container(key="menu_state"):
        _state(context)
    with st.container(key="menu_settings"):
        _settings(context)
        show(context, components.version(context.locale))


def _state(context: Context) -> None:
    locale, today, running = context.locale, date.today(), is_running()
    last, active, lines = NO_VALUE, NO_VALUE, ""
    try:
        record = data.read_last_record(str(context.config.data_dir))
        if record:
            last = locale.moment(record[1], today)
        start, end = local_day_bounds(today)
        intervals = data.read_period(context.config, today, today)
        summary = summarize_day(intervals, start, end)
        if summary.has_record:
            active = locale.duration(summary.active_seconds)
        history = data.read_history(context.config, today)
        lines = components.menu_lines(status_lines(history, context, today))
    except DATABASE_ERRORS:
        pass  # The page shows the error.
    show(
        context,
        components.tracker_state(running, last, locale)
        + lines
        + components.today(active, locale),
    )


def status_lines(history: History, context: Context, today: date) -> list[tuple[str, str]]:
    """The session in progress, or nothing if its start is unknown."""
    locale = context.locale
    status = current_status(history)
    if not status.session_start:
        return []
    title = locale.text("session_locked" if status.session_locked else "session_open")
    detail = locale.text(
        "session_started",
        time=locale.moment(status.session_start, today),
        duration=locale.duration((utc_now() - status.session_start).total_seconds()),
    )
    return [(title, detail)]


def _settings(context: Context) -> None:
    """Language and theme. They apply to the whole app."""
    locale = context.locale
    with st.container(key="settings", horizontal=True, vertical_alignment="center"):
        st.session_state["language"] = context.settings.language
        st.segmented_control(
            locale.text("language"),
            LANGUAGES,
            format_func=str.upper,
            key="language",
            required=True,
            label_visibility="collapsed",
            on_change=lambda: change_settings(context, language=st.session_state["language"]),
        )
        other = "light" if context.settings.theme == "dark" else "dark"
        st.button(
            locale.text(f"to_{other}"),
            key="icon_theme",
            on_click=lambda: change_settings(context, theme=other),
        )
