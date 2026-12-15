"""Text report of a daily summary."""

from datetime import date

from app.analytics.usage import MIN_LISTED_SECONDS, DaySummary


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
    rows = summary.applications + [row for row in groups if row[1] >= MIN_LISTED_SECONDS]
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


def _table(rows: list[tuple[str, float]]) -> list[str]:
    width = max(len(name) for name, _ in rows)
    return [f"{name:<{width}}  {format_duration(seconds)}" for name, seconds in rows]
