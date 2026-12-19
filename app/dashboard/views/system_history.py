"""System history page: what the computer, the user and the tracker did on one local day.

The values are those of run.py --sessions. Only the event log is not imported here.
"""

from datetime import date
from html import escape

import streamlit as st

from app.analytics.sessions import DayReport, Span, report_day
from app.analytics.trends import period_coverage
from app.analytics.usage import summarize_day
from app.dashboard import components, data
from app.dashboard.data import Context
from app.dashboard.layout import (
    date_controls,
    empty,
    problems,
    setting_controls,
    show,
    strip_card,
    title,
    viewed_day,
)
from app.dashboard.localization import NO_VALUE
from app.database.connection import DATABASE_ERRORS, database_error_text
from app.tracker.instance import is_running
from app.tracker.intervals import ESTIMATED
from app.utils.time_utils import local_day_bounds


def render(context: Context, opened: bool) -> None:
    """opened: the page was just opened, not only run again."""
    today = date.today()
    day = viewed_day(opened, today)
    with st.container(key="header", horizontal=True, vertical_alignment="center"):
        title(context, "nav_system")
        date_controls(context, day, today)
        with st.container(
            key="controls", horizontal=True, vertical_alignment="center", width="content"
        ):
            setting_controls(context)
    problems(context)
    try:
        _content(context, day, today)
    except DATABASE_ERRORS as error:
        heading = context.locale.text("database_error")
        show(context, components.banner(heading, database_error_text(error)))


def _content(context: Context, day: date, today: date) -> None:
    intervals = data.read_period(context.config, day, day)
    history = data.read_history(context.config, day)
    report = report_day(day, history)
    if report.is_empty and not summarize_day(intervals, *local_day_bounds(day)).has_record:
        empty(context, "empty_day", day == today)
        return

    strip_card(context, "states", "states_title", day, intervals, history, is_running())
    tiles = _tiles(context, report, context.locale.tracked(period_coverage([day], history)), today)
    show(context, components.stat_tiles(tiles, context.locale))
    with st.container(key="pair_spans", horizontal=True):
        _runs(context, report)
        _sessions(context, report)
    with st.container(key="pair_events", horizontal=True):
        _sleeps(context, report)
        _stops(context, report)


def _tiles(
    context: Context, report: DayReport, tracked: str, today: date
) -> list[tuple[str, str, str]]:
    locale = context.locale
    signed_in, note = NO_VALUE, locale.text("no_sessions")
    if report.sessions:
        signed_in = locale.at_least(report.session_seconds, report.session_uncertain)
        last = report.sessions[-1]
        if report.day == today and last.end_reason is None:
            note = locale.text("signed_in_since", time=locale.moment(last.first_known, today))
        else:
            note = locale.text("session_count", count=len(report.sessions))
    slept = locale.at_least(report.sleep_seconds, report.sleep_uncertain)
    if report.sleep_uncertain:
        slept = locale.text("sleep_uncertain", duration=slept)
    locked = locale.text("in_total", duration=locale.duration(report.locked_seconds))
    return [
        (locale.text("signed_in"), signed_in, note),
        (locale.text("sleep"), locale.times(report.sleep_count), slept),
        (locale.text("state_locked"), locale.times(report.lock_count), locked),
        (locale.text("tracked"), tracked, locale.text("tracked_note")),
    ]


def _runs(context: Context, report: DayReport) -> None:
    locale = context.locale
    rows = [
        [
            escape(locale.span(run.start, run.end, run.end_reason is None, report.day)),
            escape(locale.reason(run.start_detail)),
            _end(context, run, report.day, "still_running"),
        ]
        for run in report.os_runs
    ]
    _card(context, "runs", ("period", "start", "end"), rows)


def _sessions(context: Context, report: DayReport) -> None:
    locale = context.locale
    rows = [
        [
            escape(locale.span(item.start, item.end, item.end_reason is None, report.day)),
            escape(locale.at_least(item.seconds, item.is_uncertain)),
            _end(context, item, report.day, "still_signed_in"),
        ]
        for item in report.sessions
    ]
    _card(context, "sessions", ("period", "duration", "end"), rows)


def _end(context: Context, span: Span, day: date, still: str) -> str:
    """How it ended. If the time is unknown, the last sign of activity is shown with it."""
    locale = context.locale
    if span.end_reason is None:
        return escape(locale.text(still))
    if span.end:
        return escape(locale.reason(span.end_reason))
    last = locale.text("last_sign", time=locale.moment(span.last_known, day))
    return components.with_detail(locale.reason(span.end_reason), last)


def _sleeps(context: Context, report: DayReport) -> None:
    locale = context.locale
    rows = []
    for sleep in report.sleeps:
        seconds = (sleep.end - sleep.start).total_seconds() if sleep.end else None
        rows.append(
            [
                escape(locale.moment(sleep.start, report.day)),
                escape(locale.moment(sleep.end, report.day) if sleep.end else "?"),
                escape(locale.duration(seconds)),
            ]
        )
    _card(context, "sleeps", ("suspend", "resume", "duration"), rows)


def _stops(context: Context, report: DayReport) -> None:
    locale = context.locale
    rows = []
    for stop in report.stops:
        estimated = stop.recorded_as == ESTIMATED
        reason = escape(locale.reason(stop.reason))
        if not estimated and stop.recorded_as != stop.reason:
            recorded = locale.text("recorded_as", event=locale.reason(stop.recorded_as))
            reason = components.with_detail(locale.reason(stop.reason), recorded)
        record = components.last_record(estimated, locale)
        rows.append([escape(locale.moment(stop.time, report.day)), reason, record])
    _card(context, "stops", ("when", "reason", "record"), rows)


def _card(
    context: Context, name: str, columns: tuple[str, ...], rows: list[list[str]]
) -> None:
    """rows: cells as HTML."""
    locale = context.locale
    with st.container(key=f"card_{name}"):
        show(context, f"<h2>{escape(locale.text(f'{name}_title'))}</h2>")
        if rows:
            head = [locale.text(f"column_{column}") for column in columns]
            show(context, components.cell_table(head, rows))
        else:
            show(context, f'<p class="stt-note">{escape(locale.text(f"no_{name}"))}</p>')
