"""Screen Time page: one local day or one week, from Monday to Sunday."""

from datetime import date
from html import escape

import streamlit as st

from app.analytics.activity import (
    UsageRow,
    app_switches,
    hourly_categories,
    period_usage,
    week_days,
)
from app.analytics.trends import average_active, period_coverage, summarize_days
from app.analytics.usage import summarize_day
from app.dashboard import charts, components, data, icons
from app.dashboard.data import Context
from app.dashboard.layout import (
    chart_card,
    date_controls,
    empty,
    hint,
    problems,
    show,
    strip_card,
    title,
    viewed_day,
)
from app.database.connection import DATABASE_ERRORS, database_error_text
from app.tracker.instance import is_running
from app.tracker.intervals import Interval
from app.utils.time_utils import local_day_bounds

START_COMMAND = r"scripts\start_tracker.ps1"


def render(context: Context, opened: bool) -> None:
    """opened: the page was just opened, not only run again."""
    today = date.today()
    day = viewed_day(opened, today)
    is_week = st.query_params.get("view") == "week"
    running = is_running()

    with st.container(key="header", horizontal=True, vertical_alignment="center"):
        title(context, "nav_screen")
        date_controls(context, day, today, is_week)
        _view_control(context, is_week)
    problems(context)
    _content(context, day, today, is_week, running)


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


def _day(context: Context, day: date, today: date, running: bool) -> None:
    locale = context.locale
    start, end = local_day_bounds(day)
    intervals = data.read_period(context.config, day, day)
    summary = summarize_day(intervals, start, end)
    if not summary.has_record:
        empty(context, "empty_day", day == today)
        return

    history = data.read_history(context.config, day)
    tracked = locale.tracked(period_coverage([day], history))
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
                (locale.text("tracked"), tracked),
            ],
            locale,
        ),
    )

    strip_card(
        context, "strip", "strip_title", day, intervals, history, running, locale.text("strip_note")
    )

    hours = hourly_categories(intervals, day, context.categories.category_of)
    if summary.active_seconds:
        chart_card(
            context,
            "hours",
            locale.text("by_hour"),
            lambda: (
                charts.category_legend((name for hour in hours for name in hour), locale)
                + hint(context, "hint_bar")
                + charts.hour_chart(hours, locale)
            ),
            lambda: charts.hour_table(hours, locale),
        )
    _usage_cards(context, intervals, day, day, period)


def _week(context: Context, day: date, today: date) -> None:
    locale = context.locale
    days = week_days(day)
    intervals = data.read_period(context.config, days[0], days[-1])
    bounds = [local_day_bounds(item) for item in days]
    summaries = summarize_days(intervals, days)
    if not any(summary.has_record for summary in summaries):
        empty(context, "empty_week", today in days)
        return

    average, _ = average_active(days, summaries, today)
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
                (locale.text("daily_average"), locale.duration(average)),
                (locale.text("state_idle"), locale.duration(idle)),
                (locale.text("switches"), locale.number(switches)),
            ],
            locale,
        ),
    )
    rows = [
        (item, summary.active_seconds, summary.idle_seconds)
        if summary.has_record
        else (item, None, None)
        for item, summary in zip(days, summaries)
    ]
    chart_card(
        context,
        "week",
        locale.text(f"bars_{period}"),
        lambda: (
            charts.week_legend(locale)
            + hint(context, "hint_bar")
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

    def row(item: UsageRow) -> components.Row:
        """A site is named with its browser below it, as an application with its process.

        A site row has the icon of the site, every other row the icon of its application.
        """
        browser = mapping.name_of(item.process)
        if item.site:
            icon = icons.site_icon(item.site, context.settings.theme, context.config.data_dir)
            return (item.site, browser, item.category, item.seconds, icon)
        detail = item.process
        if item.process in usage.site_processes:
            detail += f" · {locale.text('other_sites')}"
        icon = icons.app_icon(context.config.data_dir, item.process) if item.process else None
        return (browser, detail, item.category, item.seconds, icon)

    table = components.app_table(
        [row(item) for item in usage.applications],
        usage.system_seconds,
        [row(item) for item in usage.short_applications],
        locale,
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
