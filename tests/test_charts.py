import re
from html.parser import HTMLParser
from datetime import date, datetime, timedelta, timezone

import pytest

from app.analytics.activity import ASLEEP, NO_RECORD, StateRun
from app.analytics.categories import CATEGORIES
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
    categories = {"Development": 1200, "Browser": 1200, "Meeting": 1200}
    html = charts.hour_chart(hours({9: categories}), EN)
    heights = [float(value) for value in re.findall(r'style="height:([\d.]+)px;background', html)]
    assert sum(heights) + 2 * (len(heights) - 1) == pytest.approx(168)


def test_every_mark_can_be_focused_and_has_a_label_and_a_tooltip():
    start, end = local_day_bounds(DAY)
    strip = charts.state_strip([StateRun("active", at("08:00"), at("09:00"))], start, end, EN)
    week = charts.week_chart([(DAY + timedelta(days=n), 3600, 600) for n in range(7)], EN)
    by_hour = charts.hour_chart(hours({9: {"Meeting": 60}}), EN)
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


@pytest.mark.parametrize(
    ("longest", "axis"),
    [
        (0, [0, 1, 2]),
        (2, [0, 1, 2]),
        (2.01, [0, 1, 2, 3, 4]),
        (5, [0, 2, 4, 6]),
        (7, [0, 2, 4, 6, 8]),
        (9.5, [0, 2, 4, 6, 8, 10]),
        (10.1, [0, 3, 6, 9, 12]),
        (12.1, [0, 4, 8, 12, 16]),
        (16.1, [0, 6, 12, 18, 24]),
        (25, [0, 6, 12, 18, 24]),  # The day on which the clock is set back.
    ],
)
def test_axis_ends_at_the_lowest_limit_that_fits(longest, axis):
    assert list(charts.axis_hours(longest * 3600)) == axis


def heights(html):
    return [float(value) for value in re.findall(r"height:([\d.]+)px;background", html)]


def test_bars_are_drawn_to_the_scale_of_the_axis():
    week = charts.week_chart([(DAY, 3600, 0), (DAY + timedelta(days=1), 4 * 3600, 0)], EN)
    assert heights(week) == [50, 200]
    assert "4 h" in week
    assert heights(charts.trend_chart([(DAY, 25 * 3600)], 25 * 3600, DAY, EN)) == [200]


def test_day_without_a_record_has_no_bar_and_no_zero():
    rows = [(DAY, 30, 0), (DAY + timedelta(days=1), None, None)]
    chart = charts.week_chart(rows, EN)
    assert len(heights(chart)) == 1
    assert "Mon: Active &lt;1m, Idle 0m" in chart and "Tue: No record" in chart
    assert "Sal: Kayıt yok" in charts.week_chart(rows, TR)
    table = charts.week_table(rows, DAY, EN)
    assert "&lt;1m" in table and table.count(">–<") == 2


def test_trend_marks_days_and_average():
    rows = [(DAY, 3600), (DAY + timedelta(days=1), None), (DAY + timedelta(days=2), 7200)]
    today = rows[-1][0]
    html = charts.trend_chart(rows, 5400, today, TR)
    assert len(marks(html)) == html.count('class="stt-tip"') == 3
    assert all('tabindex="0"' in mark and "aria-label=" in mark for mark in marks(html))
    assert len(heights(html)) == 2
    assert "5 Oca Pzt: 1 sa 00 dk" in html and "6 Oca Sal: Kayıt yok" in html
    # The line is drawn first, so it lies behind the bars, and it has no text on the plot.
    assert 'style="bottom:75.00%"></div>' in html and "Ortalama" not in html
    assert html.index("stt-average") < html.index("stt-mark")
    legend = charts.trend_legend(5400, TR)
    assert "stt-line" in legend and "Ortalama" in legend and "1 sa 30 dk" in legend


def test_trend_without_an_average_has_no_line():
    assert "stt-average" not in charts.trend_chart([(DAY, 3600)], None, DAY, EN)
    assert "stt-line" not in charts.trend_legend(None, EN)


def test_trend_tables_begin_with_the_newest_day():
    rows = [(DAY, 3600), (DAY + timedelta(days=1), None), (DAY + timedelta(days=2), 7200)]
    today = rows[-1][0]
    for html in (charts.trend_table(rows, today, EN), charts.recent_table(rows, today, EN)):
        assert html.index("7 Jan") < html.index("6 Jan") < html.index("5 Jan")
        assert html.count(">–<") == 1
    assert "width:50.0%" in charts.recent_table(rows, today, EN)
    assert "width:0.0%" in charts.recent_table([(DAY, None)], DAY, EN)


def luminance(color):
    parts = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("name", ["light", "dark"])
def test_segment_texts_have_enough_contrast(name):
    tokens = theme.TOKENS[name]
    assert contrast(tokens["selected-ink"], tokens["selected"]) >= 4.5
    assert contrast(tokens["muted"], tokens["track"]) >= 4.5


def test_selected_segment_stands_out_in_dark_mode():
    tokens = theme.TOKENS["dark"]
    assert contrast(tokens["selected"], tokens["track"]) >= 3


@pytest.mark.parametrize("name", ["light", "dark"])
def test_menu_texts_have_enough_contrast(name):
    tokens = theme.TOKENS[name]
    assert contrast(tokens["ink"], tokens["nav-active"]) >= 4.5
    assert contrast(tokens["muted"], tokens["sidebar"]) >= 4.5


def test_tables_contain_the_same_values():
    table = charts.hour_table(hours({9: {"Browser": 600, "Development": 1200}}), EN)
    assert "09:00–10:00" in table and "30m" in table and "10:00–11:00" not in table
    runs = [StateRun("locked", at("08:00"), at("08:30"))]
    assert "Locked" in charts.strip_table(runs, local_day_bounds(DAY)[1], EN)
    week = charts.week_table([(DAY + timedelta(days=n), 3600, 60) for n in range(7)], DAY, EN)
    assert week.count("<tr>") == 8


def test_process_names_are_escaped():
    html = components.app_table([("<b>.exe", "<b>", "Other", 120)], 0, [], EN)
    assert "<b>" not in html and "&lt;b&gt;" in html


def test_app_table_ends_with_system_and_other():
    short = [
        ("b", "b.exe", "Other", 10),
        ("c", "c.exe", "Meeting", 10),
        ("d", "d.exe", "Other", 20),
    ]
    html = components.app_table([("a.exe", "a", "Meeting", 120)], 60, short, EN)
    assert html.index("a.exe") < html.index("System") < html.index("Other (3)")
    summary = html[html.index("<summary") : html.index("</summary>")]
    assert "stt-chip" not in summary  # It is not the category Other.
    assert "&lt;1m" in summary
    assert "Other (" not in components.app_table([("a.exe", "a", "Meeting", 120)], 0, [], EN)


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


# Colours belong to categories


def test_category_colours_are_fixed():
    light, dark = theme.TOKENS["light"], theme.TOKENS["dark"]
    colours = {
        name: (light[charts.CATEGORY_COLORS[name]], dark[charts.CATEGORY_COLORS[name]])
        for name in CATEGORIES
    }
    # The colours of v1.0 did not change: AI kept the colour of "Chat and AI", Meeting took
    # the colour of Media, and the other new categories got new tokens.
    assert colours == {
        "Development": ("#257de0", "#338ced"),
        "Browser": ("#f47230", "#e76624"),
        "AI": ("#00b894", "#00a888"),
        "Meeting": ("#f2a600", "#d28e05"),  # The colour of Media, which was removed.
        "Social media": ("#6a4ce2", "#9887ef"),
        "Music": ("#008a17", "#0aac23"),
        "Other": ("#ee7fac", "#e24d8b"),
        "System": ("#8A919E", "#7A8290"),
    }
    assert charts.category_color("Social media") == "var(--cat-social)"
    assert charts.category_color("Music") == "var(--cat-music)"
    assert charts.category_color("Meeting") == "var(--cat-3)"
    assert "Media" not in charts.CATEGORY_COLORS


# Simplified strips


def test_strip_draws_joined_blocks_and_legend_keeps_exact_totals():
    start, end = local_day_bounds(DAY)
    runs = [
        StateRun("active", at("14:02"), at("14:20")),
        StateRun("idle", at("14:20"), at("14:22")),
        StateRun("active", at("14:22"), at("14:31")),
    ]
    html = charts.state_strip(runs, start, end, TR)
    assert len(marks(html)) == 1
    assert "14:02–14:31 · Aktif 27 dk, Boşta 2 dk" in html
    legend = charts.strip_legend(runs, start, end, TR)
    # Idle is not drawn as a block of its own: it is named below the legend.
    assert "Aktif <strong" in legend and "Boşta <strong" not in legend
    assert "Kısa dönemler bloklara katıldı: Boşta 2 dk" in legend
    table = charts.strip_table(runs, end, TR)
    assert table.count("<tr>") == 4  # The table lists the runs as they are.


def test_single_state_block_keeps_its_text():
    start, end = local_day_bounds(DAY)
    html = charts.state_strip([StateRun("active", at("09:00"), at("10:00"))], start, end, EN)
    assert "Active 09:00–10:00 (1h 00m)" in html


def test_no_record_is_in_the_legend_only_from_one_minute():
    start, end = local_day_bounds(DAY)
    active = StateRun("active", at("09:00"), at("10:00"))
    short = [active, StateRun(NO_RECORD, at("10:00"), at("10:00:59"))]
    assert "No record" not in charts.strip_legend(short, start, end, EN)
    long = [active, StateRun(NO_RECORD, at("10:00"), at("10:01"))]
    assert "No record" in charts.strip_legend(long, start, end, EN)


def test_legend_names_only_drawn_states_and_lists_the_merged_ones():
    start, end = local_day_bounds(DAY)
    runs = [
        StateRun("active", at("09:00"), at("11:00")),
        StateRun("idle", at("11:00"), at("11:06")),  # Wider than a block: drawn.
        StateRun("active", at("11:06"), at("12:00")),
        StateRun("locked", at("12:00"), at("12:00:30")),  # Merged.
        StateRun("active", at("12:00:30"), at("13:00")),
    ]
    legend = charts.strip_legend(runs, start, end, EN)
    assert "Active <strong" in legend and "Idle <strong" in legend
    assert "Locked <strong" not in legend
    assert "Short periods merged into blocks: Locked &lt;1m" in legend
    tr = charts.strip_legend(runs, start, end, TR)
    assert "Kısa dönemler bloklara katıldı: Kilitli &lt;1 dk" in tr


def test_legend_has_no_merged_line_when_every_state_is_drawn():
    start, end = local_day_bounds(DAY)
    runs = [
        StateRun("active", at("09:00"), at("11:00")),
        StateRun("idle", at("11:00"), at("12:00")),
    ]
    legend = charts.strip_legend(runs, start, end, EN)
    assert "Idle <strong" in legend and "merged" not in legend and "stt-note" not in legend


def test_legend_totals_keep_the_merged_minutes_of_drawn_states():
    start, end = local_day_bounds(DAY)
    runs = [
        StateRun("idle", at("08:00"), at("09:00")),
        StateRun("active", at("09:00"), at("10:00")),
        StateRun("idle", at("10:00"), at("10:00:30")),  # Joins the active block.
        StateRun("active", at("10:00:30"), at("11:00")),
    ]
    legend = charts.strip_legend(runs, start, end, EN)
    assert "Idle <strong" in legend and "1h 00m" in legend and "merged" not in legend


# Rows that open


def test_only_the_last_row_opens_without_script():
    rows = [
        ("YouTube", "Google Chrome", "Social media", 600),
        ("Code.exe", "Visual Studio Code", "Development", 300),
        ("Google Chrome", "chrome.exe · other sites", "Browser", 60),
    ]
    short = [("Paint", "mspaint.exe", "Other", 30), ("X", "Google Chrome", "Social media", 20)]
    html = components.app_table(rows, 0, short, EN)
    assert html.count("<details") == 1 and html.count("<summary") == 1
    assert "<script" not in html and "onclick" not in html
    assert "YouTube<small" in html and "Social media" in html
    assert html.index("YouTube") < html.index("Code.exe") < html.index("chrome.exe · other")
    inside = html[html.index("<details") :]
    assert "Paint" in inside and "mspaint.exe" in inside and "X<small" in inside
    assert "Other (2)" in inside and "&lt;1m" in inside


def test_row_without_details_has_no_disclosure():
    html = components.app_table([("a.exe", "a", "Meeting", 120)], 0, [], EN)
    assert "<details" not in html


# The rows inside "Other (N)" share the columns of the table


class Tree(HTMLParser):
    """A small DOM: (tag, attributes, children). Text is left out."""

    VOID = {"br", "img", "input", "meta", "link", "hr"}

    def __init__(self, html):
        super().__init__()
        self.root = ("root", {}, [])
        self._open = [self.root]
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = (tag, dict(attrs), [])
        self._open[-1][2].append(node)
        if tag not in self.VOID:
            self._open.append(node)

    def handle_endtag(self, tag):
        while self._open[-1][0] != tag:
            self._open.pop()
        self._open.pop()


def roles(node):
    return [child[1].get("role") for child in node[2]]


def test_rows_inside_other_are_rows_of_the_same_grid():
    rows = [("YouTube", "Google Chrome", "Social media", 600)]
    short = [("Paint", "mspaint.exe", "Other", 30), ("X", "Google Chrome", "Social media", 20)]
    tree = Tree(components.app_table(rows, 60, short, EN)).root
    grid = tree[2][0][2][0]
    assert grid[1] == {"class": "stt-apps", "role": "table"}
    header, youtube, system, other = grid[2]
    assert roles(header) == ["columnheader"] * 3
    for row in (youtube, system):
        assert row[1]["role"] == "row" and roles(row) == ["rowheader", "cell", "cell"]
    # The disclosure is a direct item of the grid. Its summary has the three cells of a row,
    # and each row inside it has the same three cells.
    assert other[0] == "details"
    summary, *inside = other[2]
    assert summary[0] == "summary" and "stt-row" in summary[1]["class"]
    assert len(summary[2]) == 3
    assert len(inside) == 2
    for row in inside:
        assert row[1]["role"] == "row" and roles(row) == ["rowheader", "cell", "cell"]
        assert row[1]["class"] == "stt-row stt-sub"


def test_the_grid_passes_its_columns_down():
    css = theme.css("light")
    assert "grid-template-columns: minmax(0, 1fr) auto auto" in css
    rule = re.search(r"([^{}]*)\{[^}]*grid-template-columns: subgrid", css)
    selectors = {part.strip() for part in rule.group(1).split(",")}
    assert selectors == {".stt-apps .stt-row", ".stt-more"}
    # The content box of the disclosure adds no box, so its rows are items of the subgrid.
    assert ".stt-more::details-content { display: contents; }" in css
    assert ".stt-more:not([open]) > .stt-sub { display: none; }" in css
