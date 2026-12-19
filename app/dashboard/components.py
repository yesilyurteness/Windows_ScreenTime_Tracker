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


def today(active: str, strip: str, locale: Locale) -> str:
    """strip: HTML without a text of its own."""
    return (
        f'<div class="stt-today"><span>{escape(locale.text("active_today"))}</span>'
        f'<strong class="stt-num">{escape(active)}</strong>{strip}</div>'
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


def app_table(
    rows: list[tuple[str, str, str, float]],
    system_seconds: float,
    short_count: int,
    short_seconds: float,
    locale: Locale,
) -> str:
    """rows: (process, display name, category, seconds).

    System time and the applications below the limit follow in one row each, so that the
    table adds up to the active time. The last row has no category: it is not "Other".
    """
    body = [
        _app_row(name, process, category, seconds, locale)
        for process, name, category, seconds in rows
    ]
    if system_seconds:
        body.append(_app_row(locale.category(SYSTEM), "", SYSTEM, system_seconds, locale))
    if short_count:
        name = locale.text("other_apps", count=short_count)
        body.append(_app_row(name, "", None, short_seconds, locale))
    app, category, active = (
        escape(locale.text(f"column_{key}")) for key in ("app", "category", "active")
    )
    return (
        f'<div class="stt-scroll"><table class="stt-table"><thead><tr><th scope="col">{app}</th>'
        f'<th scope="col">{category}</th><th scope="col" class="stt-value">{active}</th></tr>'
        f"</thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def _app_row(
    name: str, process: str, category: str | None, seconds: float, locale: Locale
) -> str:
    detail = f'<small translate="no">{escape(process)}</small>' if process else ""
    kind = "–"
    if category:
        text = escape(locale.category(category))
        kind = f'<span class="stt-name">{category_chip(category)}{text}</span>'
    return (
        f'<tr><th scope="row">{escape(name)}{detail}</th><td>{kind}</td>'
        f'<td class="stt-value">{escape(locale.duration(seconds))}</td></tr>'
    )
