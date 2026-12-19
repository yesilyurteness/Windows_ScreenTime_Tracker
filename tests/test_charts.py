import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app.analytics.activity import ASLEEP, NO_RECORD, StateRun
from app.dashboard import charts, components, theme
from app.dashboard.localization import Locale
from app.utils.time_utils import local_day_bounds

EN, TR = Locale("en"), Locale("tr")
DAY = date(2026, 1, 5)


def at(text):
    return datetime.fromisoformat(f"2026-01-05 {text}").astimezone(timezone.utc)


def hours(by_hour):
    return [by_hour.get(hour, {}) for hour in range(24)]


def marks(html):
    return re.findall(r'<div class="stt-mark[^>]*>', html)


def test_hour_chart_stacks_in_fixed_order_and_rounds_only_the_top():
    html = charts.hour_chart(hours({9: {"Browser": 600, "Development": 1200}}), EN)
    segments = re.findall(r'<span class="stt-seg([^"]*)" style="([^"]*)"', html)
    assert [css for css, _ in segments] == ["", " stt-top"]
    assert "--cat-0" in segments[0][1] and "--cat-1" in segments[1][1]


def test_full_hour_with_gaps_is_not_higher_than_the_axis():
    categories = {"Development": 1200, "Browser": 1200, "Media": 1200}
    html = charts.hour_chart(hours({9: categories}), EN)
    heights = [float(value) for value in re.findall(r'style="height:([\d.]+)px;background', html)]
    assert sum(heights) + 2 * (len(heights) - 1) == pytest.approx(168)


def test_every_mark_can_be_focused_and_has_a_label_and_a_tooltip():
    start, end = local_day_bounds(DAY)
    strip = charts.state_strip([StateRun("active", at("08:00"), at("09:00"))], start, end, EN)
    week = charts.week_chart([(DAY + timedelta(days=n), 3600, 600) for n in range(7)], EN)
    by_hour = charts.hour_chart(hours({9: {"Media": 60}}), EN)
    for html, count in ((strip, 1), (week, 7), (by_hour, 24)):
        assert len(marks(html)) == count
        assert all('tabindex="0"' in mark and 'role="img"' in mark for mark in marks(html))
        assert all(re.search(r'aria-label="[^"]+"', mark) for mark in marks(html))
        assert html.count('class="stt-tip"') == count


def test_hour_label_names_total_and_main_categories():
    html = charts.hour_chart(hours({9: {"Browser": 600, "Development": 1200}}), TR)
    assert "09:00–10:00: 30 dk (Geliştirme 20 dk, Tarayıcı 10 dk)" in html


def test_strip_blocks_are_placed_at_their_time():
    start, end = local_day_bounds(DAY)
    runs = [
        StateRun(ASLEEP, start, at("06:00")),
        StateRun(NO_RECORD, at("06:00"), at("12:00")),
    ]
    html = charts.state_strip(runs, start, end, EN)
    assert "left:0.000%;width:calc(25.000% - 2px)" in html
    assert "left:25.000%;width:calc(25.000% - 2px)" in html
    assert "Asleep or off 00:00–06:00 (6h 00m)" in html


def test_strip_ends_at_24_00():
    start, end = local_day_bounds(DAY)
    html = charts.state_strip([StateRun("idle", at("23:00"), end)], start, end, EN)
    assert "Idle 23:00–24:00 (1h 00m)" in html


@pytest.mark.parametrize(("longest", "top"), [(0, 10), (9.5, 10), (10, 10), (10.1, 12), (15, 16)])
def test_week_axis_grows_only_when_needed(longest, top):
    assert charts.week_axis_hours(longest * 3600) == top


def test_tables_contain_the_same_values():
    table = charts.hour_table(hours({9: {"Browser": 600, "Development": 1200}}), EN)
    assert "09:00–10:00" in table and "30m" in table and "10:00–11:00" not in table
    runs = [StateRun("locked", at("08:00"), at("08:30"))]
    assert "Locked" in charts.strip_table(runs, local_day_bounds(DAY)[1], EN)
    week = charts.week_table([(DAY + timedelta(days=n), 3600, 60) for n in range(7)], DAY, EN)
    assert week.count("<tr>") == 8


def test_process_names_are_escaped():
    html = components.app_table([("<b>.exe", "<b>", "Other", 120)], 0, 2, 30, EN)
    assert "<b>" not in html and "&lt;b&gt;" in html


def test_app_table_ends_with_system_and_other_apps():
    html = components.app_table([("a.exe", "a", "Media", 120)], 60, 3, 40, EN)
    assert html.index("a.exe") < html.index("System") < html.index("Other apps (3)")
    last = html[html.index("Other apps (3)") :]
    assert "stt-chip" not in last  # It is not the category Other.
    assert "&lt;1m" in last
    assert "Other apps" not in components.app_table([("a.exe", "a", "Media", 120)], 0, 0, 0, EN)


def test_themes_have_the_same_tokens_and_set_the_color_scheme():
    assert set(theme.TOKENS["light"]) == set(theme.TOKENS["dark"])
    assert "color-scheme: dark" in theme.css("dark")
    assert "color-scheme: light" in theme.css("light")


@pytest.mark.parametrize("name", ["light", "dark"])
def test_css_loads_nothing_from_the_network(name):
    css = theme.css(name)
    urls = re.findall(r"url\(([^)]{0,30})", css)
    assert urls and all(url.startswith('"data:image/svg+xml,') for url in urls)
    assert "@import" not in css
    assert "uppercase" not in css
