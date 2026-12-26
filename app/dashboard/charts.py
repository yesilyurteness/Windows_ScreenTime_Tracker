"""Charts as HTML. Every mark can be reached with Tab and then shows its values.

Plotly is not used, because its marks cannot get the keyboard focus. The functions return
text and do not need Streamlit.
"""

from collections.abc import Iterable
from datetime import date, datetime
from html import escape

from app.analytics.activity import NO_RECORD, STATES, StateRun, StripBlock, strip_blocks
from app.analytics.categories import CATEGORIES
from app.dashboard.localization import Locale

_HOUR_HEIGHT = 168  # Pixels for 60 minutes.
_DAY_HEIGHT = 200  # Pixels of the charts with the totals of days.
_AXIS_HOURS = (2, 4, 6, 8, 10, 12, 16, 24)
_AXIS_STEPS = (1, 2, 3, 4, 6)
_MAX_STEPS = 5
_GAP = 2
_TOP_CATEGORIES = 3
# The server does not know how wide a strip is drawn. Blocks are sized for this width in
# pixels, which is at the narrow end of the usual layouts, so they are wide enough there.
STRIP_WIDTH = 800
MIN_BLOCK_PIXELS = 3
# "No record" is left out of the legend below this many seconds.
MIN_LEGEND_SECONDS = 60

# Each category keeps its colour wherever it stands in CATEGORIES. A new category gets a
# new variable, so that no other one changes its colour. Meeting took the variable of
# Media, which v1.1 removed.
CATEGORY_COLORS = {
    "Development": "cat-0",
    "Browser": "cat-1",
    "AI": "cat-2",
    "Meeting": "cat-3",
    "Other": "cat-4",
    "System": "cat-5",
    "Social media": "cat-social",
    "Music": "cat-music",
}

Hours = list[dict[str, float]]
# Day, active seconds and idle seconds. None for a day without a record.
WeekRow = tuple[date, float | None, float | None]
DayRow = tuple[date, float | None]  # Day and active seconds.


def category_color(category: str) -> str:
    return f"var(--{CATEGORY_COLORS[category]})"


def category_chip(category: str) -> str:
    return _chip(f"background:{category_color(category)}")


# State strip


def state_strip(runs: list[StateRun], start: datetime, end: datetime, locale: Locale) -> str:
    """Blocks are placed at their time, so that they match the hour labels below.

    Only the drawing is simplified, see strip_blocks. The legend and the table show the runs.
    """
    total = (end - start).total_seconds()
    blocks = []
    for block in _blocks(runs, total, STRIP_WIDTH):
        left = (block.start - start).total_seconds() / total * 100
        width = block.seconds / total * 100
        blocks.append(
            _mark(
                _block_text(block, end, locale),
                _side(left + width / 2) + _state_class(block.state),
                f"left:{left:.3f}%;width:calc({width:.3f}% - {_GAP}px);"
                f"{_state_color(block.state)}",
            )
        )
    hours = "".join(
        f'<span style="left:{hour / 24:.0%}">{hour:02}</span>' for hour in range(0, 25, 6)
    )
    return (
        f'<div class="stt-strip" role="group" aria-label="{escape(locale.text("strip_title"))}">'
        f'{"".join(blocks)}</div><div class="stt-hours stt-num" aria-hidden="true">{hours}</div>'
    )


def strip_legend(runs: list[StateRun], start: datetime, end: datetime, locale: Locale) -> str:
    """The states that are drawn as at least one block, with their exact totals.

    States that were only merged into other blocks follow in one line below. "No record"
    is left out of it below MIN_LEGEND_SECONDS.
    """
    totals = {state: sum(run.seconds for run in runs if run.state == state) for state in STATES}
    drawn = {block.state for block in _blocks(runs, (end - start).total_seconds(), STRIP_WIDTH)}
    legend = _legend(
        (
            _chip(_state_color(state), _state_class(state)),
            locale.text(f"state_{state}"),
            locale.duration(totals[state]),
        )
        for state in STATES
        if state in drawn
    )
    merged = [
        f"{locale.text(f'state_{state}')} {locale.duration(totals[state])}"
        for state in STATES
        if state not in drawn
        and totals[state] > 0
        and (state != NO_RECORD or totals[state] >= MIN_LEGEND_SECONDS)
    ]
    if merged:
        note = escape(locale.text("merged_states", states=", ".join(merged)))
        legend += f'<p class="stt-note stt-num">{note}</p>'
    return legend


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


# Hours per day


def axis_hours(longest_seconds: float) -> range:
    """The hours on the axis, from 0 to the lowest limit that the longest day fits under."""
    top = next((hours for hours in _AXIS_HOURS if longest_seconds <= hours * 3600), 24)
    step = next(step for step in _AXIS_STEPS if top % step == 0 and top // step <= _MAX_STEPS)
    return range(0, top + 1, step)


def _day_height(seconds: float, top: int) -> float:
    """In pixels. Only a day with 25 hours could be longer than the axis."""
    return min(_DAY_HEIGHT, max(1, seconds / (top * 3600) * _DAY_HEIGHT))


def _hour_ticks(hours: range, locale: Locale) -> list[tuple[float, str]]:
    top = hours[-1]
    lower = [(hour / top, str(hour)) for hour in hours[:-1]]
    return [*lower, (1, f"{top} {locale.text('hours_unit')}")]


# Active and idle time of a week


def week_chart(rows: list[WeekRow], locale: Locale) -> str:
    axis = axis_hours(max(max(active or 0, idle or 0) for _, active, idle in rows))
    active_name, idle_name = locale.text("state_active"), locale.text("state_idle")
    bars = []
    for index, (day, active, idle) in enumerate(rows):
        segments = [
            _segment(
                f"width:{width}%;height:{_day_height(seconds, axis[-1]):.1f}px;"
                + _state_color(state),
                is_top=True,
            )
            for state, seconds, width in (("active", active, 40), ("idle", idle, 20))
            if seconds
        ]
        text = locale.text("state_none")
        if active is not None:
            text = f"{active_name} {locale.duration(active)}, {idle_name} {locale.duration(idle)}"
        side = _side((index + 0.5) / len(rows) * 100)
        bars.append(_mark(f"{locale.weekday(day)}: {text}", side, "", "".join(segments)))
    return _plot(
        bars,
        "stt-week",
        _DAY_HEIGHT,
        _hour_ticks(axis, locale),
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


# Active time of 7, 30 or 90 days


def trend_chart(
    rows: list[DayRow], average: float | None, today: date, locale: Locale
) -> str:
    """The average line lies behind the bars, and the legend names its value."""
    axis = axis_hours(max(active or 0 for _, active in rows))
    bars = []
    for index, (day, active) in enumerate(rows):
        bar = ""
        if active:
            height = _day_height(active, axis[-1])
            bar = _segment(f"height:{height:.1f}px;{_state_color('active')}", is_top=True)
        text = locale.text("state_none") if active is None else locale.duration(active)
        side = _side((index + 0.5) / len(rows) * 100)
        bars.append(_mark(f"{locale.short_day(day, today)}: {text}", side, "", bar))
    line = ""
    if average is not None:
        bottom = average / (axis[-1] * 3600)
        line = f'<div class="stt-average" aria-hidden="true" style="bottom:{bottom:.2%}"></div>'
    return _plot(
        bars,
        f"stt-trend stt-trend-{len(rows)}",
        _DAY_HEIGHT,
        _hour_ticks(axis, locale),
        [locale.plain_day(rows[0][0], today), locale.plain_day(rows[-1][0], today)],
        locale.text("per_day"),
        line,
    )


def trend_legend(average: float | None, locale: Locale) -> str:
    items = [(_chip(_state_color("active")), locale.text("state_active"), None)]
    if average is not None:
        items.append((_chip("", " stt-line"), locale.text("average"), locale.duration(average)))
    return _legend(items)


def trend_table(rows: list[DayRow], today: date, locale: Locale) -> str:
    """The newest day first. Long tables scroll, so they can get the keyboard focus."""
    content = table(
        _columns(locale, "day", "active"),
        [(locale.short_day(day, today), locale.duration(active)) for day, active in reversed(rows)],
    )
    name = escape(locale.text("per_day"))
    return f'<div class="stt-tall" tabindex="0" role="region" aria-label="{name}">{content}</div>'


def recent_table(rows: list[DayRow], today: date, locale: Locale) -> str:
    """The newest day first, each with a bar in proportion to the longest day."""
    longest = max(active or 0 for _, active in rows) or 1
    day_name, share, active_name = map(escape, _columns(locale, "day", "share", "active"))
    body = "".join(
        f'<tr><th scope="row">{escape(locale.weekday(day))}'
        f'<small class="stt-num">{escape(locale.plain_day(day, today))}</small></th>'
        f'<td><div class="stt-bar" aria-hidden="true"><div style="width:'
        f'{(active or 0) / longest:.1%};{_state_color("active")}"></div></div></td>'
        f'<td class="stt-value">{escape(locale.duration(active))}</td></tr>'
        for day, active in reversed(rows)
    )
    return (
        '<div class="stt-scroll"><table class="stt-table stt-recent"><thead><tr>'
        f'<th scope="col">{day_name}</th>'
        f'<th scope="col"><span class="stt-hidden">{share}</span></th>'
        f'<th scope="col" class="stt-value">{active_name}</th></tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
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
    behind: str = "",
) -> str:
    """ticks: (share of the height, text), beginning with the base line."""
    axis = "".join(f'<span style="bottom:{at:.2%}">{text}</span>' for at, text in ticks)
    grid = "".join(f'<div class="stt-grid" style="bottom:{at:.2%}"></div>' for at, _ in ticks)
    below = "".join(f"<span>{label}</span>" for label in labels)
    return (
        f'<div class="stt-plot" style="height:{height}px">'
        f'<div class="stt-axis stt-num" aria-hidden="true">{axis}</div>'
        f'<div class="stt-area"><div aria-hidden="true">{grid}</div>{behind}'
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


def _blocks(runs: list[StateRun], total_seconds: float, width: int) -> list[StripBlock]:
    return strip_blocks(runs, MIN_BLOCK_PIXELS * total_seconds / width)


def _block_text(block: StripBlock, day_end: datetime, locale: Locale) -> str:
    """Such as "Active 14:02–14:31 (29m)", or the states inside a joined block."""
    span = _span(block, day_end, locale)
    if len(block.parts) == 1:
        name = locale.text(f"state_{block.state}")
        return f"{name} {span} ({locale.duration(block.seconds)})"
    parts = ", ".join(
        f"{locale.text(f'state_{state}')} {locale.duration(seconds)}"
        for state, seconds in block.parts
    )
    return f"{span} · {parts}"


def _span(run: StateRun | StripBlock, day_end: datetime, locale: Locale) -> str:
    end = "24:00" if run.end == day_end else locale.clock(run.end)
    return f"{locale.clock(run.start)}–{end}"


def _hour(hour: int) -> str:
    return f"{hour:02}:00–{hour + 1:02}:00"


def _top_categories(categories: dict[str, float], locale: Locale) -> str:
    top = sorted(categories.items(), key=lambda item: -item[1])[:_TOP_CATEGORIES]
    return ", ".join(f"{locale.category(name)} {locale.duration(seconds)}" for name, seconds in top)
