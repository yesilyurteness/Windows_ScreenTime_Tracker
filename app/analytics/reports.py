"""Text reports: the usage summary and the sessions of a day."""

from datetime import date, datetime

from app.analytics.sessions import UNEXPECTED, UNKNOWN, DayReport, Span
from app.analytics.usage import MIN_LISTED_SECONDS, DaySummary
from app.tracker.system_monitor import LOGOFF


def format_duration(seconds: float) -> str:
    """Whole minutes, such as "1 h 23 min". Less than a minute is not shown as zero."""
    if 0 < seconds < 60:
        return "<1 min"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def format_summary(day: date, summary: DaySummary) -> str:
    lines = [f"Summary for {day}", ""]
    lines += _table(
        [
            ("Active", summary.active_seconds),
            ("Idle", summary.idle_seconds),
            ("Passive", summary.passive_seconds),
            ("Locked", summary.locked_seconds),
        ]
    )
    lines.append("")

    groups = [("System", summary.system_seconds), ("Other", summary.other_seconds)]
    rows = [
        (_row_name(name, site, summary.site_processes), seconds)
        for name, site, seconds in summary.applications
    ]
    rows += [row for row in groups if row[1] >= MIN_LISTED_SECONDS]
    if rows:
        lines += ["Active time by application", *_table(rows)]
    elif summary.active_seconds:
        lines.append("No application reached one minute of active time.")
    else:
        lines.append("No active time recorded.")

    notes = []
    if summary.estimated_count:
        notes.append(f"{summary.estimated_count} interval(s) estimated after an unexpected stop")
    if summary.open_count:
        notes.append(
            f"{summary.open_count} interval(s) still open, counted up to the last checkpoint"
        )
    if notes:
        lines += ["", *notes]
    return "\n".join(lines)


def format_sessions(report: DayReport) -> str:
    lines = [f"Sessions for {report.day}", "", "Computer on"]
    lines += _spans(report.os_runs, report.day) or ["No computer start or stop recorded."]
    lines += ["", "Signed in"]
    lines += _spans(report.sessions, report.day) or ["No sign-in recorded."]
    if report.is_empty:
        note = "Nothing is known about this day: the computer was off, or no events were kept."
        return "\n".join([*lines, "", note])

    sleep = format_duration(report.sleep_seconds)
    if report.sleep_uncertain:
        sleep = f"at least {sleep}, a wake-up is missing"
    locked = format_duration(report.locked_seconds)
    rows = [
        ("Sleep", f"{report.sleep_count} time(s), {sleep}"),
        ("Locked", f"{report.lock_count} time(s), {locked} (only known while the tracker ran)"),
    ]
    if report.sessions:
        rows.append(("Tracker running", _coverage(report)))
    width = max(len(name) for name, _ in rows)
    lines += ["", *(f"{name:<{width}}  {text}" for name, text in rows)]

    if report.stops:
        lines += ["", "Tracker stops"]
    for stop in report.stops:
        text = "unexpected shutdown" if stop.reason == UNEXPECTED else stop.reason
        if stop.recorded_as != stop.reason:
            text += f" (recorded as {stop.recorded_as})"
        lines.append(f"{_clock(stop.time, report.day)}  {text}")
    return "\n".join(lines)


def _coverage(report: DayReport) -> str:
    """If a session has an unknown start or end, its duration is a minimum."""
    covered = format_duration(report.covered_seconds)
    if not report.session_seconds:
        return f"{covered}, time signed in unknown"
    if not report.trackable_seconds:
        return f"{covered}, the first record is later"
    signed_in = f"{format_duration(report.trackable_seconds)} signed in"
    if report.trackable_seconds < report.session_seconds:
        signed_in += " since the first record"
    percent = f"{report.covered_seconds / report.trackable_seconds:.0%}"
    if report.trackable_uncertain:
        return f"{covered} of at least {signed_in} (at most {percent})"
    return f"{covered} of {signed_in} ({percent})"


def _spans(spans: list[Span], day: date) -> list[str]:
    """One line each. A start or end on another day is shown with its date."""
    starts = [_clock(span.start, day) for span in spans]
    ends = [_clock(span.end, day) if span.end_reason else "now" for span in spans]
    start_width = max(map(len, starts), default=0)
    end_width = max(map(len, [*ends, "00:00"]))
    lines = []
    for span, start, end in zip(spans, starts, ends):
        details = [span.start_detail] if span.start_detail else []
        if span.end_reason is None:
            details += ["still running"] if span.start_detail else []
        elif span.end is None:
            names = {UNEXPECTED: "unexpected shutdown", UNKNOWN: "unknown end"}
            last = _clock(span.last_known, day)
            details += [names[span.end_reason], f"last sign of activity {last}"]
        elif span.end_reason != LOGOFF:
            details.append(span.end_reason)
        text = ", ".join(details)
        lines.append(f"{start:>{start_width}} - {end:<{end_width}}  {text}".rstrip())
    return lines


def _clock(time: datetime | None, day: date) -> str:
    if time is None:
        return "?"
    local = time.astimezone()
    return f"{local:%H:%M}" if local.date() == day else f"{local:%Y-%m-%d %H:%M}"


def _row_name(process: str, site: str | None, site_processes: frozenset[str]) -> str:
    """A site with its browser, such as "YouTube (chrome.exe)"."""
    if site:
        return f"{site} ({process})"
    return f"{process} (other sites)" if process in site_processes else process


def _table(rows: list[tuple[str, float]]) -> list[str]:
    width = max(len(name) for name, _ in rows)
    return [f"{name:<{width}}  {format_duration(seconds)}" for name, seconds in rows]
