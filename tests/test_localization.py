import re
import string
from datetime import date, datetime
from pathlib import Path

import pytest

from app.analytics import categories, sites
from app.analytics.categories import CATEGORIES, CategoryProblem
from app.analytics.sessions import UNEXPECTED, UNKNOWN, UNKNOWN_SHUTDOWN
from app.analytics.trends import Coverage
from app.dashboard.localization import LANGUAGES, TEXTS, Locale
from app.tracker.event_log import _BY_VALUE, _REQUEST_TEXTS
from app.tracker.system_monitor import CLOSE_REQUEST, LOGOFF, SHUTDOWN

EN, TR = Locale("en"), Locale("tr")
SATURDAY = date(2026, 12, 19)


def test_both_languages_have_the_same_keys():
    assert set(TEXTS) == set(LANGUAGES) == {"en", "tr"}
    assert set(TEXTS["en"]) == set(TEXTS["tr"])


def test_texts_are_complete_and_have_the_same_placeholders():
    def fields(text):
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    for key, text in TEXTS["en"].items():
        assert text.strip() and TEXTS["tr"][key].strip(), key
        assert fields(text) == fields(TEXTS["tr"][key]), key


def test_every_category_has_a_name():
    assert [TR.category(name) for name in CATEGORIES] == [
        "Geliştirme",
        "Tarayıcı",
        "Yapay zekâ",
        "Toplantı",
        "Sosyal medya",
        "Müzik",
        "Diğer",
        "Sistem",
    ]
    assert [EN.category(name) for name in CATEGORIES] == list(CATEGORIES)


@pytest.mark.parametrize(
    ("seconds", "english", "turkish"),
    [
        (6 * 3600 + 12 * 60, "6h 12m", "6 sa 12 dk"),
        (47 * 60, "47m", "47 dk"),
        (6 * 3600 + 5 * 60, "6h 05m", "6 sa 05 dk"),
        (3599, "1h 00m", "1 sa 00 dk"),
        (59, "<1m", "<1 dk"),
        (0, "0m", "0 dk"),
        (None, "–", "–"),  # No record is not zero.
    ],
)
def test_duration(seconds, english, turkish):
    assert (EN.duration(seconds), TR.duration(seconds)) == (english, turkish)


def test_percent_and_numbers():
    assert (EN.percent(0.09), TR.percent(0.09)) == ("9%", "%9")
    assert (EN.percent(0.654, at_most=True), TR.percent(0.654, at_most=True)) == ("≤65%", "≤%65")
    assert (EN.number(1382), TR.number(1382)) == ("1,382", "1.382")


@pytest.mark.parametrize(
    ("share", "english", "turkish"),
    [(0.124, "+12%", "+%12"), (-0.05, "−5%", "−%5"), (0.001, "0%", "%0"), (-0.001, "0%", "%0")],
)
def test_change(share, english, turkish):
    assert (EN.change(share), TR.change(share)) == (english, turkish)


def test_tracked_share():
    assert EN.tracked(Coverage(50, 100, False)) == "50%"
    assert TR.tracked(Coverage(50, 100, True)) == "≤%50"
    assert EN.tracked(Coverage(0, 0, False)) == "–"


def test_every_reason_has_a_text():
    details = [detail for _, values in _BY_VALUE.values() for _, detail in values.values()]
    ends = [UNEXPECTED, UNKNOWN, UNKNOWN_SHUTDOWN, LOGOFF, SHUTDOWN, CLOSE_REQUEST, None]
    asleep = {"sleep", "hibernate"}  # Not shown.
    for reason in {*details, *_REQUEST_TEXTS.values(), *ends} - asleep:
        assert EN.reason(reason) and TR.reason(reason)
    assert TR.reason("power off (fast startup)") == "Kapatma (hızlı başlatma)"
    assert EN.reason(None) == "Unknown"
    assert TR.reason("something new") == "something new"


def test_span_names_other_days_and_unknown_times():
    day = date(2026, 1, 5)
    start = datetime(2026, 1, 4, 22, 0).astimezone()
    end = datetime(2026, 1, 5, 9, 30).astimezone()
    assert EN.span(start, end, False, day).endswith("22:00 – 09:30")
    assert "4 Oca" in TR.span(start, end, False, day)
    assert EN.span(None, None, False, day) == "? – ?"
    assert TR.span(end, end, True, day) == "09:30 – şimdi"


def test_counts_and_minimum_durations():
    assert (EN.times(1), EN.times(2), TR.times(2)) == ("1 time", "2 times", "2 kez")
    assert (EN.at_least(3600, True), TR.at_least(3600, False)) == ("≥1h 00m", "1 sa 00 dk")


def test_category_problem_is_translated():
    values = {"category": "Deneme", "allowed": "Meeting, Other"}
    problem = CategoryProblem("categories.yaml", "unknown_category", values)
    assert EN.problem(problem) == (
        "categories.yaml: unknown category 'Deneme', use one of these: Meeting, Other"
    )
    assert TR.problem(problem) == (
        "categories.yaml: bilinmeyen kategori 'Deneme', şunlardan birini kullan: Meeting, Other"
    )


def test_every_category_problem_has_a_text():
    source = Path(categories.__file__).read_text(encoding="utf-8")
    source += Path(sites.__file__).read_text(encoding="utf-8")
    codes = set(re.findall(r'raise CategoryError\(\s*"(\w+)"', source))
    assert len(codes) > 5
    assert {f"problem_{code}" for code in codes} == {
        key for key in TEXTS["en"] if key.startswith("problem_")
    }


def test_days():
    assert (EN.day(SATURDAY, SATURDAY), TR.day(SATURDAY, SATURDAY)) == (
        "Today, Sat 19 Dec",
        "Bugün, 19 Ara Cmt",
    )
    sunday = date(2026, 12, 20)
    assert (EN.day(SATURDAY, sunday), TR.day(SATURDAY, sunday)) == ("Sat 19 Dec", "19 Ara Cmt")


def test_day_in_another_year_shows_the_year():
    january = date(2027, 1, 2)
    assert EN.day(SATURDAY, january) == "Sat 19 Dec 2026"
    assert TR.day(SATURDAY, january) == "19 Ara 2026 Cmt"


@pytest.mark.parametrize(
    ("first", "last", "english", "turkish"),
    [
        (date(2026, 12, 14), date(2026, 12, 20), "14–20 Dec 2026", "14–20 Ara 2026"),
        (date(2026, 11, 30), date(2026, 12, 6), "30 Nov – 6 Dec 2026", "30 Kas – 6 Ara 2026"),
        (
            date(2026, 12, 28),
            date(2027, 1, 3),
            "28 Dec 2026 – 3 Jan 2027",
            "28 Ara 2026 – 3 Oca 2027",
        ),
    ],
)
def test_week_range(first, last, english, turkish):
    assert (EN.week(first, last), TR.week(first, last)) == (english, turkish)


def test_clock_is_local():
    assert EN.clock(datetime(2026, 1, 5, 9, 5).astimezone()) == "09:05"


def test_unknown_language_is_refused():
    with pytest.raises(KeyError):
        Locale("de")
