"""Reports page: the last 7, 30 or 90 days up to today."""

from datetime import date
from html import escape

import streamlit as st

from app.analytics.trends import last_days, period_coverage, report_period, summarize_days
from app.dashboard import charts, components, data
from app.dashboard.data import Context
from app.dashboard.layout import (
    chart_card,
    empty,
    hint,
    problems,
    setting_controls,
    show,
    title,
)
from app.dashboard.localization import NO_VALUE
from app.database.connection import DATABASE_ERRORS, database_error_text

RANGES = (7, 30, 90)
DEFAULT_RANGE = 30

_RANGE = "reports_range"  # Survives a visit to another page.


def render(context: Context, opened: bool) -> None:
    """opened: the page was just opened, not only run again."""
    remembered = st.session_state.get(_RANGE)
    if opened and remembered and "range" not in st.query_params:
        st.query_params["range"] = str(remembered)
    count = _parse_range(st.query_params.get("range"))
    st.session_state[_RANGE] = count

    with st.container(key="header", horizontal=True, vertical_alignment="center"):
        title(context, "nav_reports")
        _range_control(context, count)
        with st.container(
            key="controls", horizontal=True, vertical_alignment="center", width="content"
        ):
            setting_controls(context)
    problems(context)
    try:
        _content(context, count, date.today())
    except DATABASE_ERRORS as error:
        heading = context.locale.text("database_error")
        show(context, components.banner(heading, database_error_text(error)))


def _parse_range(value: str | None) -> int:
    return next((days for days in RANGES if str(days) == value), DEFAULT_RANGE)


def _range_control(context: Context, count: int) -> None:
    def change() -> None:
        st.query_params["range"] = str(st.session_state["range"])

    st.session_state["range"] = count
    st.segmented_control(
        context.locale.text("period"),
        RANGES,
        format_func=lambda days: context.locale.text("days", count=days),
        key="range",
        required=True,
        label_visibility="collapsed",
        on_change=change,
    )


def _content(context: Context, count: int, today: date) -> None:
    locale = context.locale
    both = last_days(today, 2 * count)  # The previous period and this one.
    summaries = summarize_days(data.read_period(context.config, both[0], today), both)
    days, current = both[count:], summaries[count:]
    report = report_period(days, current, summaries[:count], today)
    if not report.has_record:
        empty(context, "empty_period", is_current=True)
        return

    coverage = period_coverage(days, data.read_history(context.config, days[0]))
    if report.change is None:
        change = locale.text("no_comparison")
    else:
        change = locale.text("change", change=locale.change(report.change), count=count)
    busiest, busiest_note = NO_VALUE, ""
    if report.busiest:
        day, seconds = report.busiest
        busiest = locale.plain_day(day, today)
        busiest_note = locale.text("busiest_note", duration=locale.duration(seconds))
    idle = NO_VALUE if report.idle_share is None else locale.percent(report.idle_share)
    average_note = locale.text("no_average")
    if report.completed_days:
        average_note = locale.text("average_note", count=report.completed_days)
    tiles = [
        (locale.text("total_active"), locale.duration(report.active_seconds), change),
        (locale.text("daily_average"), locale.duration(report.average_seconds), average_note),
        (locale.text("tracked"), locale.tracked(coverage), locale.text("tracked_note")),
        (locale.text("busiest_day"), busiest, busiest_note),
        (locale.text("idle_share"), idle, locale.text("idle_note")),
    ]
    show(context, components.stat_tiles(tiles, locale))

    rows = [
        (day, summary.active_seconds if summary.has_record else None)
        for day, summary in zip(days, current)
    ]
    chart_card(
        context,
        "trend",
        locale.text("per_day"),
        lambda: (
            charts.trend_legend(report.average_seconds, locale)
            + hint(context, "hint_bar")
            + charts.trend_chart(rows, report.average_seconds, today, locale)
        ),
        lambda: charts.trend_table(rows, today, locale),
    )
    with st.container(key="card_recent"):
        show(context, f"<h2>{escape(locale.text('last_7_days'))}</h2>")
        show(context, charts.recent_table(rows[-7:], today, locale))
