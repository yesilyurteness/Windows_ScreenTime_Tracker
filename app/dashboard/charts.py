"""Charts as HTML. Every mark can be reached with Tab and then shows its values.

Plotly is not used, because its marks cannot get the keyboard focus. The functions return
text and do not need Streamlit.
"""

import math
from collections.abc import Iterable
from datetime import date, datetime
from html import escape

from app.analytics.activity import STATES, StateRun
from app.analytics.categories import CATEGORIES
from app.dashboard.localization import Locale

_HOUR_HEIGHT = 168  # Pixels for 60 minutes.
_WEEK_HEIGHT = 200
_MIN_WEEK_HOURS = 10
_GAP = 2
_TOP_CATEGORIES = 3

Hours = list[dict[str, float]]
WeekRow = tuple[date, float, float]  # Day, active seconds and idle seconds.


def category_color(category: str) -> str:
    return f"var(--cat-{CATEGORIES.index(category)})"


def category_chip(category: str) -> str:
    return _chip(f"background:{category_color(category)}")


# State strip


def state_strip(runs: list[StateRun], start: datetime, end: datetime, locale: Locale) -> str:
    """Blocks are placed at their time, so that they match the hour labels below."""
    total = (end - start).total_seconds()
    blocks = []
    for run in runs:
        left = (run.start - start).total_seconds() / total * 100
        width = run.seconds / total * 100
        name, span = locale.text(f"state_{run.state}"), _span(run, end, locale)
        blocks.append(
            _mark(
                f"{name} {span} ({locale.duration(run.seconds)})",
                _side(left + width / 2) + _state_class(run.state),
                f"left:{left:.3f}%;width:calc({width:.3f}% - {_GAP}px);{_state_color(run.state)}",
            )
        )
    hours = "".join(
        f'<span style="left:{hour / 24:.0%}">{hour:02}</span>' for hour in range(0, 25, 6)
    )
    return (
        f'<div class="stt-strip" role="group" aria-label="{escape(locale.text("strip_title"))}">'
        f'{"".join(blocks)}</div><div class="stt-hours stt-num" aria-hidden="true">{hours}</div>'
    )


def strip_legend(runs: list[StateRun], locale: Locale) -> str:
    return _legend(
        (
            _chip(_state_color(state), _state_class(state)),
            locale.text(f"state_{state}"),
            locale.duration(sum(run.seconds for run in runs if run.state == state)),
        )
        for state in STATES
    )


def strip_table(runs: list[StateRun], end: datetime, locale: Locale) -> str:
    return table(
        _columns(locale, "time", "state", "duration"),
        [
            (
                _span(run, end, locale),
                locale.text(f"state_{run.state}"),
                locale.duration(run.seconds),
            )
            for run in runs
        ],
    )


# Active time by hour


def hour_chart(hours: Hours, locale: Locale) -> str:
    bars = []
    for hour, categories in enumerate(hours):
        used = [(name, categories[name]) for name in CATEGORIES if categories.get(name)]
        segments = []
        for index, (name, seconds) in enumerate(used):
            # The gap is taken from the segment, so that a full hour reaches exactly 60.
            height = max(1, seconds / 3600 * _HOUR_HEIGHT - (_GAP if index else 0))
            segments.append(
                _segment(
                    f"height:{height:.1f}px;background:{category_color(name)}",
                    is_top=index == len(used) - 1,
                )
            )
        text = locale.duration(sum(categories.values()))
        if categories:
            text += f" ({_top_categories(categories, locale)})"
        side = _side((hour + 0.5) / 24 * 100)
        bars.append(_mark(f"{_hour(hour)}: {text}", side, "", "".join(segments)))
    return _plot(
        bars,
        "stt-stack",
        _HOUR_HEIGHT,
        [
            (0, f"0 {locale.text('minutes_unit')}"),
            *((minutes / 60, str(minutes)) for minutes in (15, 30, 45, 60)),
        ],
        [f"{hour:02}" if hour % 4 == 0 else "" for hour in range(24)],
        locale.text("by_hour"),
    )


def category_legend(categories: Iterable[str], locale: Locale) -> str:
    used = set(categories)
    return _legend(
        (category_chip(name), locale.category(name), None) for name in CATEGORIES if name in used
    )


def hour_table(hours: Hours, locale: Locale) -> str:
    return table(
        _columns(locale, "hour", "top", "active"),
        [
            (
                _hour(hour),
                _top_categories(categories, locale),
                locale.duration(sum(categories.values())),
            )
            for hour, categories in enumerate(hours)
            if categories
        ],
    )


# Active and idle time of a week


def week_axis_hours(longest_seconds: float) -> int:
    return max(_MIN_WEEK_HOURS, math.ceil(longest_seconds / 7200) * 2)


def week_chart(rows: list[WeekRow], locale: Locale) -> str:
    top = week_axis_hours(max(max(active, idle) for _, active, idle in rows))
    active_name, idle_name = locale.text("state_active"), locale.text("state_idle")
    bars = []
    for index, (day, active, idle) in enumerate(rows):
        segments = [
            _segment(
                f"width:{width}%;height:{max(1, seconds / (top * 3600) * _WEEK_HEIGHT):.1f}px;"
                + _state_color(state),
                is_top=True,
            )
            for state, seconds, width in (("active", active, 40), ("idle", idle, 20))
            if seconds
        ]
        text = (
            f"{locale.weekday(day)}: {active_name} {locale.duration(active)}, "
            f"{idle_name} {locale.duration(idle)}"
        )
        bars.append(_mark(text, _side((index + 0.5) / len(rows) * 100), "", "".join(segments)))
    return _plot(
        bars,
        "stt-week",
        _WEEK_HEIGHT,
        [
            *((hours / top, str(hours)) for hours in range(0, top, 2)),
            (1, f"{top} {locale.text('hours_unit')}"),
        ],
        [locale.weekday(day) for day, _, _ in rows],
        f"{active_name}, {idle_name}",
    )


def week_legend(locale: Locale) -> str:
    return _legend(
        (_chip(_state_color(state)), locale.text(f"state_{state}"), None)
        for state in ("active", "idle")
    )


def week_table(rows: list[WeekRow], today: date, locale: Locale) -> str:
    return table(
        _columns(locale, "day", "active", "idle"),
        [
            (locale.short_day(day, today), locale.duration(active), locale.duration(idle))
            for day, active, idle in rows
        ],
        value_columns=2,
    )


# Categories


def category_bars(categories: dict[str, float], locale: Locale) -> str:
    longest = max(categories.values())
    return "".join(
        f'<div class="stt-share"><div><span class="stt-name">{category_chip(name)}'
        f"{escape(locale.category(name))}</span>"
        f'<strong class="stt-num">{escape(locale.duration(seconds))}</strong></div>'
        f'<div class="stt-bar" aria-hidden="true"><div style="width:{seconds / longest:.1%};'
        f'background:{category_color(name)}"></div></div></div>'
        for name, seconds in categories.items()
    )


def category_table(categories: dict[str, float], locale: Locale) -> str:
    return table(
        _columns(locale, "category", "active"),
        [(locale.category(name), locale.duration(seconds)) for name, seconds in categories.items()],
    )


# Shared parts


def table(head: list[str], rows: Iterable[tuple[str, ...]], value_columns: int = 1) -> str:
    """A table of plain text. The last columns contain values and are aligned right."""
    first_value = len(head) - value_columns

    def cell(index: int, text: str, tag: str, scope: str = "") -> str:
        css = ' class="stt-value"' if index >= first_value else ' class="stt-num"'
        return f"<{tag}{scope}{css}>{escape(text)}</{tag}>"

    def row(texts: tuple[str, ...]) -> str:
        first, *others = texts
        cells = [cell(0, first, "th", ' scope="row"')]
        cells += [cell(index, text, "td") for index, text in enumerate(others, start=1)]
        return f"<tr>{''.join(cells)}</tr>"

    columns = "".join(cell(index, text, "th", ' scope="col"') for index, text in enumerate(head))
    return (
        f'<div class="stt-scroll"><table class="stt-table"><thead><tr>{columns}</tr></thead>'
        f"<tbody>{''.join(map(row, rows))}</tbody></table></div>"
    )


def _columns(locale: Locale, *names: str) -> list[str]:
    return [locale.text(f"column_{name}") for name in names]


def _mark(text: str, classes: str, style: str, content: str = "") -> str:
    label = escape(text)
    return (
        f'<div class="stt-mark{classes}" tabindex="0" role="img" aria-label="{label}" '
        f'style="{style}">{content}<span class="stt-tip">{label}</span></div>'
    )


def _segment(style: str, is_top: bool) -> str:
    return f'<span class="stt-seg{" stt-top" if is_top else ""}" style="{style}"></span>'


def _plot(
    bars: list[str],
    layout: str,
    height: int,
    ticks: list[tuple[float, str]],
    labels: list[str],
    name: str,
) -> str:
    """ticks: (share of the height, text), beginning with the base line."""
    axis = "".join(f'<span style="bottom:{at:.2%}">{text}</span>' for at, text in ticks)
    grid = "".join(f'<div class="stt-grid" style="bottom:{at:.2%}"></div>' for at, _ in ticks)
    below = "".join(f"<span>{label}</span>" for label in labels)
    return (
        f'<div class="stt-plot" style="height:{height}px">'
        f'<div class="stt-axis stt-num" aria-hidden="true">{axis}</div>'
        f'<div class="stt-area"><div aria-hidden="true">{grid}</div>'
        f'<div class="stt-bars {layout}" role="group" aria-label="{escape(name)}">'
        f"{''.join(bars)}</div></div></div>"
        f'<div class="stt-labels stt-num {layout}" aria-hidden="true">{below}</div>'
    )


def _legend(items: Iterable[tuple[str, str, str | None]]) -> str:
    """items: (chip, name, value or None)."""
    entries = []
    for chip, name, value in items:
        strong = f' <strong class="stt-num">{escape(value)}</strong>' if value is not None else ""
        entries.append(f"<li>{chip}<span>{escape(name)}{strong}</span></li>")
    return f'<ul class="stt-legend">{"".join(entries)}</ul>'


def _chip(style: str, classes: str = "") -> str:
    return f'<span class="stt-chip{classes}" aria-hidden="true" style="{style}"></span>'


def _state_color(state: str) -> str:
    return f"background:var(--{state})" if state in ("active", "idle", "asleep") else ""


def _state_class(state: str) -> str:
    return f" stt-{state}" if state in ("locked", "none") else ""


def _side(percent: float) -> str:
    """Keeps the tooltips of the outer marks inside the card."""
    return " stt-left" if percent < 25 else " stt-right" if percent > 75 else ""


def _span(run: StateRun, day_end: datetime, locale: Locale) -> str:
    end = "24:00" if run.end == day_end else locale.clock(run.end)
    return f"{locale.clock(run.start)}–{end}"


def _hour(hour: int) -> str:
    return f"{hour:02}:00–{hour + 1:02}:00"


def _top_categories(categories: dict[str, float], locale: Locale) -> str:
    top = sorted(categories.items(), key=lambda item: -item[1])[:_TOP_CATEGORIES]
    return ", ".join(f"{locale.category(name)} {locale.duration(seconds)}" for name, seconds in top)
