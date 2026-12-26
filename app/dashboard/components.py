"""Parts of the pages as HTML. The functions return text and do not need Streamlit."""

from html import escape

from app.analytics.categories import SYSTEM
from app.dashboard.charts import category_chip
from app.dashboard.localization import Locale


def icon(name: str) -> str:
    return f'<span class="stt-icon stt-{name}" aria-hidden="true"></span>'


def brand(locale: Locale) -> str:
    return (
        '<div class="stt-brand"><span class="stt-logo" aria-hidden="true"></span><div>'
        f'<strong translate="no">{escape(locale.text("brand"))}</strong>'
        f'<span class="stt-muted">{escape(locale.text("local"))}</span></div></div>'
    )


def tracker_state(running: bool, last: str, locale: Locale) -> str:
    sign = '<span class="stt-dot" aria-hidden="true"></span>' if running else icon("warning")
    text = escape(locale.text("running" if running else "stopped"))
    note = escape(locale.text("last_record", time=last))
    return (
        f'<div class="stt-state"><strong>{sign}{text}</strong>'
        f'<span class="stt-num">{note}</span></div>'
    )


def menu_lines(lines: list[tuple[str, str]]) -> str:
    """Lines below the state of the tracker, in its style: (title, detail)."""
    return "".join(
        f'<div class="stt-state stt-session"><strong>{escape(title)}</strong>'
        f'<span class="stt-num">{escape(detail)}</span></div>'
        for title, detail in lines
    )


def today(active: str, locale: Locale) -> str:
    return (
        f'<div class="stt-today"><span>{escape(locale.text("active_today"))}</span>'
        f'<strong class="stt-num">{escape(active)}</strong></div>'
    )


def version(locale: Locale) -> str:
    return f'<div class="stt-version">{escape(locale.text("version"))}</div>'


def banner(title: str, body: str, command: str | None = None) -> str:
    code = f" <code>{escape(command)}</code>" if command else ""
    return (
        f'<div class="stt-banner" role="status">{icon("warning")}<div>'
        f"<strong>{escape(title)}</strong><span>{escape(body)}{code}</span></div></div>"
    )


def empty_state(title: str, body: str, command: str) -> str:
    return (
        f'<section class="stt-empty">{icon("clock")}<h2>{escape(title)}</h2>'
        f"<p>{escape(body)}</p><code>{escape(command)}</code></section>"
    )


def summary(label: str, hero: str, stats: list[tuple[str, str]], locale: Locale) -> str:
    items = "".join(
        f'<div><dt>{escape(name)}</dt><dd class="stt-num">{escape(value)}</dd></div>'
        for name, value in stats
    )
    return (
        f'<section class="stt-summary" aria-label="{escape(locale.text("summary"))}">'
        f'<div class="stt-hero"><span>{escape(label)}</span><strong>{escape(hero)}</strong></div>'
        f"<dl>{items}</dl></section>"
    )


def stat_tiles(tiles: list[tuple[str, str, str]], locale: Locale) -> str:
    """tiles: (name, value, note)."""
    items = "".join(
        f"<div><dt>{escape(name)}</dt><dd>{escape(value)}</dd>"
        f'<dd class="stt-note">{escape(note)}</dd></div>'
        for name, value, note in tiles
    )
    return (
        f'<section aria-label="{escape(locale.text("summary"))}">'
        f'<dl class="stt-tiles">{items}</dl></section>'
    )


def cell_table(head: list[str], rows: list[list[str]]) -> str:
    """head: plain text. rows: cells as HTML, the first one names the row."""
    columns = "".join(f'<th scope="col">{escape(name)}</th>' for name in head)
    body = "".join(
        f'<tr><th scope="row" class="stt-num">{first}</th>'
        + "".join(f'<td class="stt-num">{cell}</td>' for cell in others)
        + "</tr>"
        for first, *others in rows
    )
    return (
        f'<div class="stt-scroll"><table class="stt-table"><thead><tr>{columns}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def with_detail(text: str, detail: str) -> str:
    return f"{escape(text)}<small>{escape(detail)}</small>"


def last_record(estimated: bool, locale: Locale) -> str:
    """How exact the last record of a tracker is that was stopped."""
    sign, key = ("warning", "record_estimated") if estimated else ("check", "record_clean")
    return f'<span class="stt-name">{icon(sign)}{escape(locale.text(key))}</span>'


# (name, small text below it, category, seconds), and optionally a data URI of its icon.
Row = tuple[str, str, str, float] | tuple[str, str, str, float, str | None]


def app_table(
    rows: list[Row],
    system_seconds: float,
    short_rows: list[Row],
    locale: Locale,
) -> str:
    """rows and short_rows: sites and applications, longest first.

    System time and everything below the limit follow in one row each, so that the table
    adds up to the active time. The last row has no category: it is not "Other". It opens
    with a native disclosure, which needs no script, and lists what it combines.

    The table is one CSS grid with ARIA table roles: the rows inside the disclosure share
    the columns of the others (subgrid), which a <table> cannot do across a <details>.
    """
    body = [_app_row(row, locale) for row in rows]
    if system_seconds:
        body.append(_app_row((locale.category(SYSTEM), "", SYSTEM, system_seconds), locale))
    if short_rows:
        name = locale.text("other_apps", count=len(short_rows))
        seconds = sum(row[3] for row in short_rows)
        inside = "".join(_app_row(row, locale, sub=True) for row in short_rows)
        body.append(
            f'<details class="stt-more"><summary class="stt-row">'
            f"<span>{escape(name)}</span>{_category(None, locale)}"
            f'<span class="stt-value">{escape(locale.duration(seconds))}</span></summary>'
            f"{inside}</details>"
        )
    app, category, active = (
        escape(locale.text(f"column_{key}")) for key in ("app", "category", "active")
    )
    return (
        f'<div class="stt-scroll"><div class="stt-apps" role="table">'
        f'<div class="stt-row stt-head" role="row"><span role="columnheader">{app}</span>'
        f'<span role="columnheader">{category}</span>'
        f'<span role="columnheader" class="stt-value">{active}</span></div>'
        f"{''.join(body)}</div></div>"
    )


def _app_row(row: Row, locale: Locale, sub: bool = False) -> str:
    name, detail, category, seconds, *rest = row
    kind = "stt-row stt-sub" if sub else "stt-row"
    return (
        f'<div class="{kind}" role="row"><span role="rowheader">'
        f'{row_icon(name, rest[0] if rest else None)}<span>{escape(name)}{_small(detail)}'
        f'</span></span><span role="cell">{_category(category, locale)}</span>'
        f'<span role="cell" class="stt-value">{escape(locale.duration(seconds))}</span></div>'
    )


def row_icon(name: str, uri: str | None) -> str:
    """20 px, for decoration only: the name is the text next to it.

    Without an icon, the first letter of the name on a grey square takes its place.
    """
    if uri:
        return f'<img class="stt-app-icon" src="{escape(uri)}" alt="" width="20" height="20">'
    letter = escape(name.strip()[:1].upper() or "?")
    return f'<span class="stt-app-icon stt-letter" aria-hidden="true">{letter}</span>'


def _small(text: str) -> str:
    return f'<small translate="no">{escape(text)}</small>' if text else ""


def _category(category: str | None, locale: Locale) -> str:
    if not category:
        return "<span>–</span>"
    text = escape(locale.category(category))
    return f'<span class="stt-name">{category_chip(category)}{text}</span>'
