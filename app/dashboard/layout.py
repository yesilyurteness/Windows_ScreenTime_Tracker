"""Streamlit parts shared by the pages: date controls, chart cards and problems."""

from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import partial
from html import escape

import streamlit as st

from app.analytics.activity import StateRun, day_states, week_days
from app.analytics.sessions import History, off_periods
from app.analytics.usage import summarize_day
from app.dashboard import charts, components, data
from app.dashboard.data import Context
from app.database.connection import DATABASE_ERRORS
from app.tracker.intervals import OPEN, Interval
from app.utils.time_utils import local_day_bounds, utc_now

STATUS_COMMAND = r".venv\Scripts\python run.py --status"
RESTART_COMMAND = r"scripts\stop_tracker.ps1; scripts\start_tracker.ps1"

_DAY = "viewed_day"  # Shared by the pages with a date, and survives a visit to another page.


def show(context: Context, html: str) -> None:
    """The document language cannot be changed, so every part names its own."""
    st.html(f'<div lang="{context.locale.language}">{html}</div>')


def title(context: Context, key: str) -> None:
    show(context, f"<h1>{escape(context.locale.text(key))}</h1>")


def viewed_day(opened: bool, today: date) -> date:
    """The day in the address. Today if it is missing, invalid or in the future.

    The links of the menu have no date, so it is taken over when the page is opened.
    Without a date in any other case, such as after "Back", today is meant.
    """
    remembered = st.session_state.get(_DAY)
    if opened and remembered and "date" not in st.query_params:
        st.query_params["date"] = remembered
    try:
        day = date.fromisoformat(st.query_params.get("date", ""))
        local_day_bounds(day - timedelta(days=7))  # Windows cannot convert very early days.
    except (ValueError, OverflowError, OSError):
        day = today
    day = min(day, today)
    st.session_state[_DAY] = None if day == today else day.isoformat()
    return day


def _go_to(day: date) -> None:
    if day >= date.today():
        st.query_params.pop("date", None)
    else:
        st.query_params["date"] = day.isoformat()


def date_controls(context: Context, day: date, today: date, is_week: bool = False) -> None:
    locale = context.locale
    unit, step = ("week", timedelta(days=7)) if is_week else ("day", timedelta(days=1))
    days = week_days(day)
    label = locale.week(days[0], days[-1]) if is_week else locale.day(day, today)
    with st.container(key="date", horizontal=True, vertical_alignment="center", width="content"):
        st.button(
            locale.text(f"previous_{unit}"),
            key="icon_previous",
            on_click=partial(_go_to, day - step),
        )
        show(context, f'<div class="stt-date stt-num">{escape(label)}</div>')
        st.button(
            locale.text(f"next_{unit}"),
            key="icon_next",
            on_click=partial(_go_to, day + step),
            disabled=today in days if is_week else day == today,
        )


def problems(context: Context) -> None:
    locale = context.locale
    if context.settings_unsaved:
        show(context, components.banner(locale.text("settings_error"), ""))
    if context.category_problems:
        details = "\n".join(map(locale.problem, context.category_problems))
        show(context, components.banner(locale.text("categories_error"), details))
    if context.site_problems:
        details = "\n".join(map(locale.problem, context.site_problems))
        show(context, components.banner(locale.text("sites_error"), details))
    try:
        outdated = data.schema_outdated(str(context.config.data_dir))
    except DATABASE_ERRORS:
        outdated = False  # The page shows the error.
    if outdated:
        body = locale.text("outdated_body")
        show(context, components.banner(locale.text("outdated_title"), body, RESTART_COMMAND))


def empty(context: Context, key: str, is_current: bool) -> None:
    """Replaces the page if there is no record. is_current: the period contains today."""
    locale = context.locale
    guidance = locale.text("empty_current" if is_current else "empty_past")
    show(context, components.empty_state(locale.text(key), guidance, STATUS_COMMAND))


def hint(context: Context, key: str) -> str:
    return f'<p class="stt-note">{escape(context.locale.text(key))}</p>'


def chart_card(
    context: Context,
    name: str,
    heading: str,
    chart: Callable[[], str],
    table: Callable[[], str],
    note: str | None = None,
) -> None:
    """A card with a button that replaces the chart by a table with the same values."""
    locale = context.locale
    state = f"shows_table_{name}"
    as_table = st.session_state.get(state, False)

    def toggle() -> None:
        st.session_state[state] = not as_table

    with st.container(key=f"card_{name}"):
        with st.container(key=f"head_{name}", horizontal=True, vertical_alignment="center"):
            below = f'<div class="stt-note">{escape(note)}</div>' if note else ""
            show(context, f"<h2>{escape(heading)}</h2>{below}")
            st.button(
                locale.text("show_chart" if as_table else "show_table"),
                key=f"table_{name}",
                on_click=toggle,
            )
        show(context, table() if as_table else chart())


def strip_card(
    context: Context,
    name: str,
    heading: str,
    day: date,
    intervals: list[Interval],
    history: History,
    running: bool,
    note: str | None = None,
) -> None:
    """The states of the computer during the day."""
    locale = context.locale
    start, end = local_day_bounds(day)
    runs = known_states(day, intervals, history, running)
    estimated = summarize_day(intervals, start, end).estimated_count

    def chart() -> str:
        html = hint(context, "hint_block") + charts.state_strip(runs, start, end, locale)
        html += charts.strip_legend(runs, start, end, locale)
        if estimated:
            text = escape(locale.text("estimated", count=estimated))
            html += f'<div class="stt-note">{text}</div>'
        return html

    chart_card(
        context,
        name,
        locale.text(heading),
        chart,
        lambda: charts.strip_table(runs, end, locale),
        note,
    )


def known_states(
    day: date, intervals: list[Interval], history: History, running: bool
) -> list[StateRun]:
    """The states of the day, up to now if it is today."""
    start, end = local_day_bounds(day)
    known_until = min(end, _known_until(intervals, running))
    return day_states(intervals, off_periods(history), start, known_until)


def _known_until(intervals: list[Interval], running: bool) -> datetime:
    """A running tracker saves its open interval once a minute.

    The time since then is neither lost nor recorded yet, so the strip ends there.
    """
    if running and intervals and intervals[-1].status == OPEN:
        return intervals[-1].end_time_utc
    return utc_now()
