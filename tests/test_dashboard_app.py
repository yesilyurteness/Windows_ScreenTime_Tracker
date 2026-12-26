"""Smoke tests: the whole dashboard runs in Streamlit's test runner, without a browser."""

import base64
import re
import sqlite3
from html import escape
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
import streamlit as st
from streamlit.commands.page_config import _get_favicon_string
from streamlit.testing.v1 import AppTest

from app.analytics.reports import format_sessions
from app.analytics.sessions import report_day
from app.analytics.trends import period_coverage
from app.dashboard import data, main
from app.dashboard.localization import Locale
from app.dashboard.settings import Settings, load_settings, save_settings
from app.database import repository
from app.database.connection import DB_FILE_NAME, open_database
from app.tracker.instance import Instance
from app.tracker.intervals import Interval
from app.utils.config import Config, ConfigError
from app.utils.time_utils import local_day_bounds

MAIN = Path(main.__file__)
PAST_DAY = date(2026, 1, 5)  # A Monday.


@pytest.fixture
def config(tmp_path, monkeypatch):
    st.cache_data.clear()
    config = Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")
    monkeypatch.setattr(data, "load_config", lambda path: config)
    return config


@pytest.fixture
def recorded(config):
    """Monday with applications, idle, locked and passive time, and a short Tuesday."""

    def add(connection, hour, minute, minutes, activity, process=None, day=PAST_DAY, **other):
        start = datetime.combine(day, time(hour, minute)).astimezone()
        end = start + timedelta(minutes=minutes)
        repository.add_closed_interval(
            connection, Interval(process, activity, start, end, **other)
        )

    engine = open_database(config.data_dir)
    with engine.begin() as connection:
        add(connection, 9, 0, 90, "active", "Code.exe")
        add(connection, 10, 30, 20, "idle", "Code.exe")
        add(connection, 10, 50, 10, "locked")
        add(connection, 11, 0, 30, "passive")
        add(connection, 11, 30, 45, "active", "chrome.exe")
        add(connection, 12, 15, 0.4, "active", "<b>evil</b>.exe")
        add(connection, 12, 16, 5, "active", "LockApp.exe")
        add(connection, 9, 0, 60, "active", "Code.exe", day=PAST_DAY + timedelta(days=1))
    engine.dispose()
    return config


def open_app(**query):
    app = AppTest.from_file(str(MAIN), default_timeout=30)
    for key, value in query.items():
        app.query_params[key] = value
    return check(app.run())


def check(app):
    assert not app.exception, [error.value for error in app.exception]
    return app


def html(app):
    return "\n".join(element.proto.body for element in app.get("html"))


def test_without_a_database(config):
    page = html(open_app())
    assert "Nothing recorded for this day" in page
    assert "The tracker is not running" in page and "Nothing has been recorded yet" in page
    assert "Stopped" in page
    assert not config.data_dir.exists()


def test_day_with_data(recorded):
    page = html(open_app(date=str(PAST_DAY)))
    assert "2h 20m" in page  # 90 + 45 + 0.4 + 5 minutes.
    for text in ("How the day went", "Active time by hour", "Categories that day"):
        assert text in page
    assert "Visual Studio Code" in page and "Other (1)" in page
    assert "Asleep or off 11:00–11:30" in page
    assert "Mon 5 Jan" in page


def test_process_names_cannot_inject_html(recorded):
    assert "<b>evil" not in html(open_app(date=str(PAST_DAY)))


def test_stopped_banner_names_the_last_record(recorded):
    assert "Last record:" in html(open_app())


def test_running_tracker(recorded):
    with Instance.acquire():
        page = html(open_app(date=str(PAST_DAY)))
    assert "Tracking" in page and "The tracker is not running" not in page


def add_today(config):
    """90 active minutes since midnight. Early in the night they end in the future."""
    engine = open_database(config.data_dir)
    start = local_day_bounds(date.today())[0]
    with engine.begin() as connection:
        for activity, minutes in (("active", 90), ("locked", 10)):
            end = start + timedelta(minutes=minutes)
            repository.add_closed_interval(connection, Interval("a.exe", activity, start, end))
            start = end
    engine.dispose()
    return f"{start.astimezone():%H:%M}"


def menu(app):
    return "\n".join(element.proto.body for element in app.sidebar.get("html"))


@pytest.mark.parametrize(
    ("language", "state", "last", "today", "active", "version"),
    [
        ("en", "Tracking", "Last record", "Active today", "1h 30m", "v1.1 · local data"),
        ("tr", "Takip ediliyor", "Son kayıt", "Bugün aktif", "1 sa 30 dk", "v1.1 · yerel veri"),
    ],
)
def test_menu_with_a_running_tracker(recorded, language, state, last, today, active, version):
    save_settings(recorded.data_dir, Settings(language, "light"))
    clock = add_today(recorded)
    with Instance.acquire():
        text = menu(open_app(date=str(PAST_DAY)))  # The menu shows today on every day.
    assert "Screen Time Tracker" in text and version in text
    assert state in text and "stt-dot" in text and "stt-warning" not in text
    assert f"{last} {clock}" in text
    assert today in text and f">{active}<" in text
    assert "stt-mini" not in text and "stt-mark" not in text  # No strip in the menu.


@pytest.mark.parametrize(
    ("language", "state", "last", "today"),
    [
        ("en", "Stopped", "Last record Tue 6 Jan 10:00", "Active today"),
        ("tr", "Durduruldu", "Son kayıt 6 Oca Sal 10:00", "Bugün aktif"),
    ],
)
def test_menu_with_a_stopped_tracker_and_nothing_today(recorded, language, state, last, today):
    save_settings(recorded.data_dir, Settings(language, "light"))
    text = menu(open_app(date=str(PAST_DAY)))
    assert state in text and "stt-warning" in text and "stt-dot" not in text
    assert last in text
    assert today in text and ">–<" in text


def test_menu_without_a_database(config):
    text = menu(open_app())
    assert "Last record –" in text and ">–<" in text


def test_language_and_theme_are_only_in_the_menu(recorded):
    app = open_app()
    assert app.sidebar.segmented_control(key="language") and app.sidebar.button(key="icon_theme")
    assert [control.key for control in app.main.segmented_control] == ["view"]
    assert "icon_theme" not in [button.key for button in app.main.button]


def test_icon_of_the_browser_tab_is_a_local_file():
    """Streamlit downloads the icon of an emoji or a name from Google, but not that of a file."""
    assert main.FAVICON.is_file() and main.FAVICON.is_relative_to(MAIN.parent)
    url = _get_favicon_string(str(main.FAVICON))
    assert url.startswith(("data:", "/media/")) or url == ""
    text = main.FAVICON.read_text(encoding="utf-8")
    assert "href" not in text and "url(" not in text


def test_week(recorded):
    page = html(open_app(date="2026-01-07", view="week"))
    assert "5–11 Jan 2026" in page
    assert "3h 20m" in page
    assert "1h 40m" in page  # Average over the two days with records.
    assert "How the day went" not in page


def test_switching_the_view_changes_the_address(recorded):
    app = open_app(date=str(PAST_DAY))
    check(app.segmented_control(key="view").set_value("week").run())
    assert dict(app.query_params) == {"date": "2026-01-05", "view": "week"}
    check(app.button(key="icon_previous").click().run())
    assert app.query_params["date"] == "2025-12-29"
    check(app.segmented_control(key="view").set_value("day").run())
    assert "view" not in app.query_params


def test_next_is_disabled_today_and_today_has_no_date_in_the_address(recorded):
    app = open_app(date=str(date.today() - timedelta(days=1)))
    assert not app.button(key="icon_next").disabled
    check(app.button(key="icon_next").click().run())
    assert app.button(key="icon_next").disabled
    assert "date" not in app.query_params


@pytest.mark.parametrize(
    "query", [{"date": "x"}, {"date": "9999-12-31"}, {"date": "0001-01-01"}, {"view": "year"}]
)
def test_invalid_address_shows_today(recorded, query):
    assert "Today, " in html(open_app(**query))


def test_language_and_theme_are_applied_and_remembered(recorded):
    app = open_app(date=str(PAST_DAY))
    check(app.segmented_control(key="language").set_value("tr").run())
    assert "O günün kategorileri" in html(app) and "2 sa 20 dk" in html(app)
    check(app.button(key="icon_theme").click().run())
    assert "color-scheme: dark" in html(app)
    assert load_settings(recorded.data_dir) == Settings("tr", "dark")
    again = html(open_app())
    assert "Bugün, " in again and "color-scheme: dark" in again


def test_unsaved_settings_still_apply(recorded, monkeypatch):
    def fail(*_):
        raise PermissionError("no")

    monkeypatch.setattr(data, "save_settings", fail)
    app = open_app()
    check(app.segmented_control(key="language").set_value("tr").run())
    assert "Bugün, " in html(app) and "kaydedilemiyor" in html(app)


@pytest.mark.parametrize("card", ["strip", "hours", "categories"])
def test_every_chart_has_a_table(recorded, card):
    app = open_app(date=str(PAST_DAY))
    before = html(app).count('class="stt-table"')
    check(app.button(key=f"table_{card}").click().run())
    assert html(app).count('class="stt-table"') == before + 1
    assert app.button(key=f"table_{card}").label == "Show as chart"


def test_week_chart_has_a_table(recorded):
    app = open_app(date=str(PAST_DAY), view="week")
    check(app.button(key="table_week").click().run())
    assert "Tue 6 Jan" in html(app)
    # Five days with two columns, the other apps, and the active time of today in the menu.
    assert html(app).count(">–<") == 12


def test_damaged_category_file_is_reported(recorded):
    (recorded.data_dir / "categories.yaml").write_text("categories: {Games: [a.exe]}")
    page = html(open_app(date=str(PAST_DAY)))
    assert "Games" in page and "Visual Studio Code" in page


def test_category_problem_is_translated_on_the_page_and_logged_once(
    recorded, monkeypatch, caplog
):
    monkeypatch.setattr(data, "_logged", ())
    (recorded.data_dir / "categories.yaml").write_text("categories: {Deneme: [a.exe]}")
    save_settings(recorded.data_dir, Settings("tr", "light"))
    app = open_app(date=str(PAST_DAY))
    assert "bilinmeyen kategori" in html(app) and "unknown category" not in html(app)
    check(app.run())
    messages = [record.getMessage() for record in caplog.records if record.name == data.__name__]
    assert messages == ["Category file ignored: categories.yaml: unknown category"]


def test_unreadable_database_is_reported(config):
    config.data_dir.mkdir()
    (config.data_dir / DB_FILE_NAME).write_bytes(b"not a database" * 100)
    page = html(open_app())
    assert "The database cannot be read" in page
    assert str(config.data_dir) not in page


def test_faulty_configuration_is_reported(monkeypatch):
    def fail(path):
        raise ConfigError("Missing required setting: paths.data_dir")

    monkeypatch.setattr(data, "load_config", fail)
    assert "paths.data_dir" in html(open_app())


def test_dashboard_never_changes_the_database(recorded):
    def content():
        connection = sqlite3.connect(recorded.data_dir / DB_FILE_NAME)
        rows = connection.execute("SELECT * FROM usage_intervals").fetchall()
        connection.close()
        return rows

    before = content()
    open_app(date=str(PAST_DAY))
    open_app(date=str(PAST_DAY), view="week")
    assert content() == before


def system_page():
    from app.dashboard.data import load_context
    from app.dashboard.views import system_history

    system_history.render(load_context(), opened=False)


def open_system(config, language="en", **query):
    """AppTest can only switch to pages that are files, so the page is rendered alone."""
    save_settings(config.data_dir, Settings(language, "light"))
    app = AppTest.from_function(system_page, default_timeout=30)
    for key, value in query.items():
        app.query_params[key] = value
    return check(app.run())


@pytest.fixture
def logged(recorded):
    """System events of the Monday: a boot, a session, sleep and a restart."""
    events = [
        ("os_start", time(8, 0), "full boot"),
        ("logon", time(8, 1), None),
        ("suspend", time(12, 0), "sleep"),
        ("resume", time(12, 10), None),
        ("logoff", time(17, 0), None),
        ("shutdown_request", time(17, 0, 5), "restart"),
        ("os_stop", time(17, 0, 10), None),
    ]
    engine = open_database(recorded.data_dir)
    with engine.begin() as connection:
        for number, (kind, clock, detail) in enumerate(events):
            text = f"Test: {detail}" if detail else "Test"
            moment = datetime.combine(PAST_DAY, clock).astimezone()
            repository.add_system_event(connection, kind, moment, "eventlog", text, str(number))
        stop = datetime.combine(PAST_DAY, time(16, 59, 58)).astimezone()
        repository.add_system_event(connection, "close_request", stop, "console")
    engine.dispose()
    return recorded


@pytest.mark.parametrize(
    ("language", "texts"),
    [
        ("en", ["System history", "Nothing recorded for this day"]),
        ("tr", ["Sistem geçmişi", "Bu gün için kayıt yok"]),
    ],
)
def test_system_history_without_data(config, language, texts):
    page = html(open_system(config, language))
    assert all(text in page for text in texts)
    assert "stt-strip" not in page and "stt-table" not in page


@pytest.mark.parametrize(
    ("language", "texts"),
    [
        (
            "en",
            ["8h 59m", "1 time", "10m in total", "08:00 – 17:00", "Full boot", "Restart"]
            + ["Sign-out", "12:00", "12:10", "Recorded as: Close request", "Closed cleanly"],
        ),
        (
            "tr",
            ["8 sa 59 dk", "1 kez", "Toplam 10 dk", "Tam açılış", "Yeniden başlatma"]
            + ["Oturum kapatma", "Kaydedilen olay: Kapatma isteği", "Düzgün kapandı"],
        ),
    ],
)
def test_system_history_with_data(logged, language, texts):
    page = html(open_system(logged, language, date=str(PAST_DAY)))
    assert [text for text in texts if text not in page] == []


def test_system_history_marks_what_is_uncertain(recorded):
    engine = open_database(recorded.data_dir)
    with engine.begin() as connection:
        events = [("os_start", 8, "full boot"), ("logon", 8, None), ("os_start", 15, "full boot")]
        for number, (kind, hour, detail) in enumerate([*events, ("unexpected_stop", 15, None)]):
            moment = datetime.combine(PAST_DAY, time(hour, number)).astimezone()
            text = f"Test: {detail}" if detail else "Test"
            repository.add_system_event(connection, kind, moment, "eventlog", text, str(number))
        start = datetime.combine(PAST_DAY, time(12, 35)).astimezone()
        repository.open_interval(connection, Interval("a.exe", "active", start, start))
        repository.reconcile_open_intervals(connection)  # As after a crash.
    engine.dispose()
    page = html(open_system(recorded, date=str(PAST_DAY)))
    for text in ("08:00 – ?", "Unexpected shutdown", "Last sign of activity 12:35", "≥4h 34m"):
        assert text in page
    assert "1 interval estimated" in page and "≤" in page


def test_system_history_navigation_and_table(logged):
    app = open_system(logged, date=str(PAST_DAY))
    before = html(app).count('class="stt-table"')
    check(app.button(key="table_states").click().run())
    assert html(app).count('class="stt-table"') == before + 1
    check(app.button(key="icon_next").click().run())
    assert app.query_params["date"] == "2026-01-06"


def test_tracked_share_is_the_same_on_all_pages_and_in_the_report(logged):
    """The session began at 08:01, but the first record at 09:00."""
    history = data.read_history(logged, PAST_DAY)
    text = format_sessions(report_day(PAST_DAY, history))
    share = re.search(r"since the first record \((\d+%)\)", text)[1]
    assert share == Locale("en").tracked(period_coverage([PAST_DAY], history))
    assert f">{share}<" in html(open_app(date=str(PAST_DAY)))
    assert f">{share}<" in html(open_system(logged, date=str(PAST_DAY)))


def reports_page():
    from app.dashboard.data import load_context
    from app.dashboard.views import reports

    reports.render(load_context(), opened=False)


def open_reports(config, language="en", **query):
    save_settings(config.data_dir, Settings(language, "light"))
    app = AppTest.from_function(reports_page, default_timeout=30)
    for key, value in query.items():
        app.query_params[key] = value
    return check(app.run())


@pytest.fixture
def recent(config):
    """Two hours today and one hour ten days ago."""
    engine = open_database(config.data_dir)
    with engine.begin() as connection:
        for days, hours in ((0, 2), (10, 1)):
            start = datetime.combine(date.today() - timedelta(days=days), time()).astimezone()
            end = start + timedelta(hours=hours)
            repository.add_closed_interval(connection, Interval("a.exe", "active", start, end))
    engine.dispose()
    return config


@pytest.mark.parametrize(
    ("language", "texts"),
    [
        ("en", ["Reports", "Nothing recorded in this period"]),
        ("tr", ["Raporlar", "Bu dönem için kayıt yok"]),
    ],
)
def test_reports_without_data(config, language, texts):
    page = html(open_reports(config, language))
    assert all(text in page for text in texts)
    assert "stt-trend" not in page


@pytest.mark.parametrize(
    ("language", "texts"),
    [
        ("en", ["3h 00m", "Completed days with records: 1", "Average", ": No record"]),
        ("tr", ["3 sa 00 dk", "Tamamlanan 1 kayıtlı gün", "Ortalama", ": Kayıt yok"]),
    ],
)
def test_reports_with_data(recent, language, texts):
    page = html(open_reports(recent, language))
    assert all(text in page for text in texts)
    assert page.count('class="stt-mark') == 30


def test_reports_range_is_in_the_address(recent):
    app = open_reports(recent, range="7")
    assert "No completed day with records yet" in html(app)  # Only today has a record.
    assert "Not enough data to compare" in html(app)
    assert "stt-average" not in html(app) and "2h 00m" in html(app)
    check(app.segmented_control(key="range").set_value(90).run())
    assert app.query_params["range"] == "90"
    assert html(app).count('class="stt-mark') == 90


def test_reports_with_an_invalid_range_shows_30_days(recent):
    assert html(open_reports(recent, range="8")).count('class="stt-mark') == 30


def test_reports_compare_with_a_recorded_period(recent):
    engine = open_database(recent.data_dir)
    with engine.begin() as connection:
        for days in (7, 8, 9):
            start = datetime.combine(date.today() - timedelta(days=days), time()).astimezone()
            end = start + timedelta(hours=1)
            repository.add_closed_interval(connection, Interval("a.exe", "active", start, end))
    engine.dispose()
    assert "−50% against the previous 7 days" in html(open_reports(recent, range="7"))


def test_week_average_leaves_out_today(recent):
    page = html(open_app(view="week"))
    assert re.search(r"Daily average.*?>–<", page, re.DOTALL)


def test_reports_chart_has_a_table(recent):
    app = open_reports(recent, range="7")
    check(app.button(key="table_trend").click().run())
    assert "stt-mark" not in html(app)
    assert html(app).count(">–<") >= 12  # Six days without a record in both tables.


def test_reports_with_an_unreadable_database(config):
    config.data_dir.mkdir()
    (config.data_dir / DB_FILE_NAME).write_bytes(b"not a database" * 100)
    assert "The database cannot be read" in html(open_reports(config))


def test_there_is_no_pages_folder():
    """Streamlit would offer its files as pages and report ours as "not found" on a direct visit."""
    assert not (MAIN.parent / "pages").exists()


def test_pages_have_no_streamlit_icon():
    """Streamlit would download it from fonts.gstatic.com as the icon of the browser tab."""
    sources = [MAIN, *(MAIN.parent / "views").glob("*.py")]
    assert not any(":material/" in path.read_text(encoding="utf-8") for path in sources)


# v1.1


def add_site_day(config):
    """Chrome on the past Monday: YouTube, ChatGPT and pages without a known site."""
    engine = open_database(config.data_dir)
    start = datetime.combine(PAST_DAY, time(14, 0)).astimezone()
    with engine.begin() as connection:
        for minutes, site in ((30, "YouTube"), (10, None), (20, "ChatGPT")):
            end = start + timedelta(minutes=minutes)
            repository.add_closed_interval(
                connection, Interval("chrome.exe", "active", start, end, site=site)
            )
            start = end
    engine.dispose()


@pytest.mark.parametrize(
    ("language", "other", "note", "others", "social", "browser_category"),
    [
        ("en", "Other (1)", "Open it", "chrome.exe · other sites", "Social media", "Browser"),
        (
            "tr",
            "Diğer (1)",
            "Görmek için",
            "chrome.exe · diğer siteler",
            "Sosyal medya",
            "Tarayıcı",
        ),
    ],
)
def test_sites_are_rows_of_their_own(
    recorded, language, other, note, others, social, browser_category
):
    save_settings(recorded.data_dir, Settings(language, "light"))
    add_site_day(recorded)
    page = html(open_app(date=str(PAST_DAY)))
    table = page[page.index('<div class="stt-apps" role="table">') :]
    table = table[: table.index("</details>")]
    # Only the last row opens; the browser row does not.
    assert table.count('<details class="stt-more">') == 1
    assert f'<summary class="stt-row"><span>{escape(other)}' in table
    assert "&lt;b&gt;evil&lt;/b&gt;" in table  # The short app is listed, escaped.
    assert note in page
    rows = table.split('role="row"')
    youtube = next(row for row in rows if "YouTube<small" in row)
    assert '<small translate="no">Google Chrome</small>' in youtube and social in youtube
    chrome = next(row for row in rows if f'<small translate="no">{others}</small>' in row)
    assert "Google Chrome<small" in chrome and browser_category in chrome
    # Only the time without a known site: 45 minutes of the fixture and 10 of this day.
    assert ">55m<" in chrome or ">55 dk<" in chrome
    # Rows are sorted by time.
    assert table.index(others) < table.index("YouTube<small") < table.index("ChatGPT<small")
    assert "<script" not in page


def test_social_media_has_its_own_category(recorded):
    add_site_day(recorded)
    page = html(open_app(date=str(PAST_DAY)))
    assert "Social media" in page and "var(--cat-social)" in page


@pytest.mark.parametrize(
    ("language", "locked", "title", "started"),
    [
        ("en", False, "Signed in", "Started"),
        ("tr", False, "Oturum açık", "Başlangıç"),
        ("en", True, "Locked", "Started"),
        ("tr", True, "Oturum kilitli", "Başlangıç"),
    ],
)
def test_menu_shows_only_the_session(recorded, language, locked, title, started):
    save_settings(recorded.data_dir, Settings(language, "light"))
    locale, now = Locale(language), datetime.now().astimezone()
    boot, logon = now - timedelta(hours=3), now - timedelta(hours=2, minutes=58)
    engine = open_database(recorded.data_dir)
    with engine.begin() as connection:
        repository.add_system_event(
            connection, "os_start", boot, "eventlog", "Kernel-Boot 27: fast startup", "1"
        )
        repository.add_system_event(connection, "logon", logon, "eventlog", "Winlogon 7001", "2")
        if locked:  # The newest interval is a locked one that is still open.
            lock = now - timedelta(minutes=5)
            repository.open_interval(connection, Interval(None, "locked", lock, now))
    engine.dispose()
    text = menu(open_app())
    line = text[text.index('<div class="stt-state stt-session">') :]
    line = line[: line.index("</div>")]
    clock = f"{logon:%H:%M}"
    duration = escape(locale.duration((now - logon).total_seconds()))
    assert f"<strong>{escape(title)}</strong>" in line
    assert f'<span class="stt-num">{escape(started)} {clock} · {duration}</span>' in line
    assert text.count("stt-session") == 1
    assert "Computer on" not in text and "Bilgisayar açık" not in text
    assert locale.reason("fast startup") not in text
    assert text.index("stt-session") < text.index("stt-today")
    assert "stt-mini" not in text


def test_menu_hides_unknown_session_lines(recorded):
    text = menu(open_app())
    assert "stt-session" not in text


V2_SCHEMA = (Path(__file__).parent / "test_migrations.py").read_text(encoding="utf-8")
V2_SCHEMA = V2_SCHEMA[V2_SCHEMA.index('V2_SCHEMA = """') + 15 :]
V2_SCHEMA = V2_SCHEMA[: V2_SCHEMA.index('"""')]


@pytest.mark.parametrize(
    ("language", "title", "error"),
    [
        ("en", "Restart the tracker for the new version", "The database cannot be read"),
        ("tr", "Yeni sürüm için tracker&#x27;ı yeniden başlat", "Veritabanı okunamıyor"),
    ],
)
def test_older_database_is_read_with_a_banner(config, language, title, error):
    config.data_dir.mkdir(parents=True)
    save_settings(config.data_dir, Settings(language, "light"))
    connection = sqlite3.connect(config.data_dir / DB_FILE_NAME)
    connection.executescript(V2_SCHEMA)
    start = datetime.combine(PAST_DAY, time(9, 0)).astimezone(timezone.utc)
    stamp = lambda moment: moment.isoformat(timespec="microseconds")  # noqa: E731
    connection.execute(
        "INSERT INTO usage_intervals VALUES (1, 'chrome.exe', 'active', ?, ?, 3600, 'closed', ?)",
        (stamp(start), stamp(start + timedelta(hours=1)), stamp(start)),
    )
    connection.commit()
    connection.close()
    text = html(open_app(date=str(PAST_DAY)))
    assert title in text and error not in text
    assert "1h 00m" in text or "1 sa 00 dk" in text
    for render in (system_page, reports_page):
        app = AppTest.from_function(render, default_timeout=30)
        app.query_params["date"] = str(PAST_DAY)
        text = html(check(app.run()))
        assert title in text and error not in text
    assert read_version(config) == 2  # The dashboard did not migrate it.


def reports_page():
    from app.dashboard.data import load_context
    from app.dashboard.views import reports

    reports.render(load_context(), opened=False)


def read_version(config):
    connection = sqlite3.connect(config.data_dir / DB_FILE_NAME)
    try:
        return connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()


def test_current_database_has_no_banner(recorded):
    assert "Restart the tracker" not in html(open_app(date=str(PAST_DAY)))


def test_rows_show_site_and_application_icons(recorded):
    from PIL import Image

    folder = recorded.data_dir / "icons"
    folder.mkdir()
    Image.new("RGBA", (40, 40), (200, 30, 30, 255)).save(folder / "chrome.exe.png")
    add_site_day(recorded)
    page = html(open_app(date=str(PAST_DAY)))
    table = page[page.index('<div class="stt-apps" role="table">') :]
    rows = table[: table.index("</details>")].split('role="row"')
    youtube = next(row for row in rows if "YouTube<small" in row)
    assert 'src="data:image/svg+xml;base64,' in youtube
    chrome = next(row for row in rows if "chrome.exe · other sites" in row)
    assert 'src="data:image/png;base64,' in chrome  # The browser's own icon.
    code = next(row for row in rows if "Visual Studio Code<small" in row)
    assert 'class="stt-app-icon stt-letter" aria-hidden="true">V<' in code
    chatgpt = next(row for row in rows if "ChatGPT<small" in row)
    assert "stt-letter" in chatgpt  # ChatGPT is not in Simple Icons.
    assert not re.search(r'src="(?!data:)', table)


def test_own_site_icon_is_shown(recorded):
    folder = recorded.data_dir / "site-icons"
    folder.mkdir()
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h1z"/></svg>'
    (folder / "chatgpt.svg").write_bytes(svg)
    add_site_day(recorded)
    page = html(open_app(date=str(PAST_DAY)))
    rows = page[page.index('<div class="stt-apps" role="table">') :].split('role="row"')
    chatgpt = next(row for row in rows if "ChatGPT<small" in row)
    encoded = base64.b64encode(svg).decode("ascii")
    assert f'<img class="stt-app-icon" src="data:image/svg+xml;base64,{encoded}" alt=""' in chatgpt
