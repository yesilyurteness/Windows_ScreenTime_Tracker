"""Screen Time page: one local day or one week, from Monday to Sunday."""

from datetime import date, timedelta
from functools import partial
from html import escape

import streamlit as st

from app.analytics.activity import (
    StateRun,
    app_switches,
    day_states,
    hourly_categories,
    period_usage,
    week_days,
)
from app.analytics.sessions import DayReport, off_periods, report_day
from app.analytics.usage import summarize_day
from app.dashboard import charts, components, data
from app.dashboard.data import Context
from app.dashboard.layout import chart_card, problems, setting_controls, show, title
from app.database.connection import DATABASE_ERRORS, database_error_text
from app.tracker.instance import is_running
from app.tracker.intervals import OPEN, Interval
from app.utils.time_utils import local_day_bounds, utc_now

START_COMMAND = r"scripts\start_tracker.ps1"
STATUS_COMMAND = r".venv\Scripts\python run.py --status"

_DAY = "screen_time_day"  # Survives a visit to another page.


def render(context: Context, opened: bool) -> None:
    """opened: the page was just opened, not only run again."""
    today = date.today()
    _restore_day(opened)
    day = _parse_day(st.query_params.get("date"), today)
    is_week = st.query_params.get("view") == "week"
    running = is_running()
    st.session_state[_DAY] = None if day == today else day.isoformat()

    with st.container(key="header", horizontal=True, vertical_alignment="center"):
        title(context, "nav_screen")
        _date_controls(context, day, today, is_week)
        with st.container(
            key="controls", horizontal=True, vertical_alignment="center", width="content"
        ):
            show(context, components.status_pill(running, context.locale))
            _view_control(context, is_week)
            setting_controls(context)
    problems(context)
    _content(context, day, today, is_week, running)


def _restore_day(opened: bool) -> None:
    """The links of the menu have no date, so it is taken over from the last visit.

    Without a date in any other case, such as after "Back", today is meant.
    """
    remembered = st.session_state.get(_DAY)
    if opened and remembered and "date" not in st.query_params:
        st.query_params["date"] = remembered


def _parse_day(value: str | None, today: date) -> date:
    """Today for a missing, invalid or future day."""
    try:
        day = date.fromisoformat(value or "")
        local_day_bounds(day - timedelta(days=7))  # Windows cannot convert very early days.
    except (ValueError, OverflowError, OSError):
        return today
    return min(day, today)


def _go_to(day: date) -> None:
    today = date.today()
    if day >= today:
        st.query_params.pop("date", None)
    else:
        st.query_params["date"] = day.isoformat()


def _date_controls(context: Context, day: date, today: date, is_week: bool) -> None:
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


def _view_control(context: Context, is_week: bool) -> None:
    def change() -> None:
        if st.session_state["view"] == "week":
            st.query_params["view"] = "week"
        else:
            st.query_params.pop("view", None)

    st.session_state["view"] = "week" if is_week else "day"
    st.segmented_control(
        context.locale.text("view"),
        ("day", "week"),
        format_func=context.locale.text,
        key="view",
        required=True,
        label_visibility="collapsed",
        on_change=change,
    )


def _content(context: Context, day: date, today: date, is_week: bool, running: bool) -> None:
    # There is no automatic refresh: it replaces the charts, and the keyboard focus is lost.
    locale = context.locale
    try:
        if not running:
            _stopped_banner(context, today)
        if is_week:
            _week(context, day, today)
        else:
            _day(context, day, today, running)
    except DATABASE_ERRORS as error:
        text = components.banner(locale.text("database_error"), database_error_text(error))
        show(context, text)


def _stopped_banner(context: Context, today: date) -> None:
    locale = context.locale
    last = data.read_last_record(str(context.config.data_dir))
    if last:
        text = locale.text("stopped_last", time=locale.moment(last[1], today))
    else:
        text = locale.text("stopped_none")
    body = f"{text} {locale.text('stopped_start')}"
    show(context, components.banner(locale.text("stopped_title"), body, START_COMMAND))


def _empty(context: Context, key: str, is_current: bool) -> None:
    locale = context.locale
    guidance = locale.text("empty_current" if is_current else "empty_past")
    show(context, components.empty_state(locale.text(key), guidance, STATUS_COMMAND))


def _day(context: Context, day: date, today: date, running: bool) -> None:
    locale = context.locale
    start, end = local_day_bounds(day)
    intervals = data.read_period(context.config, day, day)
    summary = summarize_day(intervals, start, end)
    if not _total(summary):
        _empty(context, "empty_day", day == today)
        return

    history = data.read_history(context.config, day)
    report = report_day(day, history)
    period = "today" if day == today else "day"
    show(
        context,
        components.summary(
            locale.text(f"active_{period}"),
            locale.duration(summary.active_seconds),
            [
                (locale.text("state_idle"), locale.duration(summary.idle_seconds)),
                (locale.text("state_locked"), locale.duration(summary.locked_seconds)),
                (locale.text("switches"), locale.number(app_switches(intervals, start, end))),
                (locale.text("tracked"), _tracked(context, report)),
            ],
            locale,
        ),
    )

    known_until = _known_until(intervals, running)
    runs = day_states(intervals, off_periods(history), start, min(end, known_until))
    chart_card(
        context,
        "strip",
        locale.text("strip_title"),
        lambda: _strip(context, runs, day, summary.estimated_count),
        lambda: charts.strip_table(runs, end, locale),
        locale.text("strip_note"),
    )

    hours = hourly_categories(intervals, day, context.categories.category_of)
    if summary.active_seconds:
        chart_card(
            context,
            "hours",
            locale.text("by_hour"),
            lambda: (
                charts.category_legend((name for hour in hours for name in hour), locale)
                + _hint(context, "hint_bar")
                + charts.hour_chart(hours, locale)
            ),
            lambda: charts.hour_table(hours, locale),
        )
    _usage_cards(context, intervals, day, day, period)


def _strip(context: Context, runs: list[StateRun], day: date, estimated: int) -> str:
    locale = context.locale
    html = _hint(context, "hint_block") + charts.state_strip(runs, *local_day_bounds(day), locale)
    html += charts.strip_legend(runs, locale)
    if estimated:
        note = escape(locale.text("estimated", count=estimated))
        html += f'<div class="stt-note">{note}</div>'
    return html


def _known_until(intervals: list[Interval], running: bool):
    """A running tracker saves its open interval once a minute.

    The time since then is neither lost nor recorded yet, so the strip ends there.
    """
    if running and intervals[-1].status == OPEN:
        return intervals[-1].end_time_utc
    return utc_now()


def _tracked(context: Context, report: DayReport) -> str:
    """Share of the signed-in time in which the tracker ran, as in run.py --sessions."""
    if not report.session_seconds:
        return "–"
    share = report.covered_seconds / report.session_seconds
    return context.locale.percent(share, at_most=report.session_uncertain)


def _week(context: Context, day: date, today: date) -> None:
    locale = context.locale
    days = week_days(day)
    intervals = data.read_period(context.config, days[0], days[-1])
    bounds = [local_day_bounds(item) for item in days]
    summaries = [summarize_day(intervals, *item) for item in bounds]
    recorded = sum(1 for summary in summaries if _total(summary))
    if not recorded:
        _empty(context, "empty_week", today in days)
        return

    active = sum(summary.active_seconds for summary in summaries)
    idle = sum(summary.idle_seconds for summary in summaries)
    switches = sum(app_switches(intervals, *item) for item in bounds)
    period = "this_week" if today in days else "week"
    show(
        context,
        components.summary(
            locale.text(f"active_{period}"),
            locale.duration(active),
            [
                (locale.text("daily_average"), locale.duration(active / recorded)),
                (locale.text("state_idle"), locale.duration(idle)),
                (locale.text("switches"), locale.number(switches)),
            ],
            locale,
        ),
    )
    rows = [
        (item, summary.active_seconds, summary.idle_seconds)
        for item, summary in zip(days, summaries)
    ]
    chart_card(
        context,
        "week",
        locale.text(f"bars_{period}"),
        lambda: (
            charts.week_legend(locale)
            + _hint(context, "hint_bar")
            + charts.week_chart(rows, locale)
        ),
        lambda: charts.week_table(rows, today, locale),
    )
    _usage_cards(context, intervals, days[0], days[-1], period)


def _usage_cards(
    context: Context, intervals: list[Interval], first: date, last: date, period: str
) -> None:
    locale, mapping = context.locale, context.categories
    start, end = local_day_bounds(first)[0], local_day_bounds(last)[1]
    usage = period_usage(intervals, start, end, mapping.category_of)
    if not usage.categories:
        show(context, f'<p class="stt-muted">{escape(locale.text("no_active"))}</p>')
        return

    rows = [
        (process, mapping.name_of(process), category, seconds)
        for process, category, seconds in usage.applications
    ]
    table = components.app_table(
        rows, usage.system_seconds, usage.short_count, usage.short_seconds, locale
    )
    with st.container(key="pair", horizontal=True):
        chart_card(
            context,
            "categories",
            locale.text(f"categories_{period}"),
            lambda: charts.category_bars(usage.categories, locale),
            lambda: charts.category_table(usage.categories, locale),
        )
        with st.container(key="card_apps"):
            show(context, f"<h2>{escape(locale.text(f'apps_{period}'))}</h2>")
            show(context, table)
            if usage.short_count:
                note = escape(locale.text("other_apps_note"))
                show(context, f'<div class="stt-note">{note}</div>')


def _hint(context: Context, key: str) -> str:
    return f'<p class="stt-note">{escape(context.locale.text(key))}</p>'


def _total(summary) -> float:
    return (
        summary.active_seconds
        + summary.idle_seconds
        + summary.passive_seconds
        + summary.locked_seconds
    )
