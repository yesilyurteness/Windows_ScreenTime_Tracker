"""Smoke tests: the whole dashboard runs in Streamlit's test runner, without a browser."""

import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from app.dashboard import data, main
from app.dashboard.settings import Settings, load_settings, save_settings
from app.database import repository
from app.database.connection import DB_FILE_NAME, open_database
from app.tracker.instance import Instance
from app.tracker.intervals import Interval
from app.utils.config import Config, ConfigError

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
    assert "Visual Studio Code" in page and "Other apps (1)" in page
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


def test_damaged_category_file_is_reported(recorded):
    (recorded.data_dir / "categories.yaml").write_text("categories: {Games: [a.exe]}")
    page = html(open_app(date=str(PAST_DAY)))
    assert "Games" in page and "Visual Studio Code" in page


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


def coming_soon_page():
    from app.dashboard.data import load_context
    from app.dashboard.pages import coming_soon

    coming_soon.render(load_context(), "nav_reports")


@pytest.mark.parametrize(
    ("language", "texts"), [("en", ["Reports", "Coming soon"]), ("tr", ["Raporlar", "Yakında"])]
)
def test_planned_pages_show_that_they_are_coming(recorded, language, texts):
    """AppTest can only switch to pages that are files, so the page is rendered alone."""
    save_settings(recorded.data_dir, Settings(language, "light"))
    page = html(check(AppTest.from_function(coming_soon_page, default_timeout=30).run()))
    assert all(text in page for text in texts)


def test_pages_have_no_streamlit_icon():
    """Streamlit would download it from fonts.gstatic.com as the icon of the browser tab."""
    sources = [MAIN, *(MAIN.parent / "pages").glob("*.py")]
    assert not any(":material/" in path.read_text(encoding="utf-8") for path in sources)
