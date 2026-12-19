import string
from datetime import date, datetime

import pytest

from app.analytics.categories import CATEGORIES
from app.dashboard.localization import LANGUAGES, TEXTS, Locale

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
        "Sohbet ve YZ",
        "Medya",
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
    ],
)
def test_duration(seconds, english, turkish):
    assert (EN.duration(seconds), TR.duration(seconds)) == (english, turkish)


def test_percent_and_numbers():
    assert (EN.percent(0.09), TR.percent(0.09)) == ("9%", "%9")
    assert (EN.percent(0.654, at_most=True), TR.percent(0.654, at_most=True)) == ("≤65%", "≤%65")
    assert (EN.number(1382), TR.number(1382)) == ("1,382", "1.382")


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
