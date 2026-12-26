from pathlib import Path

import pytest

from app.analytics.categories import (
    CATEGORIES,
    OTHER,
    SYSTEM,
    CategoryError,
    CategoryMap,
    CategoryProblem,
    load_categories,
    parse_categories,
)
from app.analytics.usage import SYSTEM_PROCESSES

DEFAULTS = Path(__file__).resolve().parent.parent / "config" / "categories.yaml"


def test_fixed_order():
    assert CATEGORIES == (
        "Development",
        "Browser",
        "AI",
        "Meeting",
        "Social media",
        "Music",
        "Other",
        "System",
    )


def test_shipped_file_is_valid():
    mapping, problems = load_categories(DEFAULTS, None)
    assert not problems
    assert mapping.category_of("Code.exe") == "Development"
    assert mapping.category_of("chrome.exe") == "Browser"
    assert mapping.category_of("claude.exe") == "AI"
    assert mapping.category_of("Spotify.exe") == "Music"
    assert mapping.name_of("code.EXE") == "Visual Studio Code"


def test_case_does_not_matter_and_unknown_is_other():
    mapping = parse_categories({"categories": {"Development": ["Code.exe"]}})
    assert mapping.category_of("cODE.EXE") == "Development"
    assert mapping.category_of("nothing.exe") == OTHER


@pytest.mark.parametrize("name", SYSTEM_PROCESSES)
def test_system_processes(name):
    assert CategoryMap().category_of(name.upper()) == SYSTEM


def test_name_defaults_to_the_file_name_without_exe():
    assert CategoryMap().name_of("WinStore.App.exe") == "WinStore.App"
    assert CategoryMap().name_of("unknown") == "unknown"


def test_user_file_wins(tmp_path):
    user = tmp_path / "categories.yaml"
    user.write_text(
        "categories:\n  Meeting: [CHROME.exe]\nnames:\n  chrome.exe: Films\n", encoding="utf-8"
    )
    mapping, problems = load_categories(DEFAULTS, user)
    assert not problems
    assert mapping.category_of("chrome.exe") == "Meeting"
    assert mapping.name_of("chrome.exe") == "Films"
    assert mapping.category_of("Code.exe") == "Development"


@pytest.mark.parametrize("text", ["", "# only comments\n", "categories:\nnames:\n"])
def test_empty_user_file_is_fine(tmp_path, text):
    user = tmp_path / "categories.yaml"
    user.write_text(text, encoding="utf-8")
    mapping, problems = load_categories(DEFAULTS, user)
    assert not problems
    assert mapping.category_of("Code.exe") == "Development"


@pytest.mark.parametrize(
    ("text", "code", "values"),
    [
        ("categories: [", "not_yaml_in_line", {"line": 1}),
        ("- Code.exe", "no_sections", {}),
        ("category: {}", "unknown_section", {"found": "category"}),
        (
            "categories: {Games: [a.exe]}",
            "unknown_category",
            {"category": "Games", "allowed": ", ".join(CATEGORIES)},
        ),
        ("categories: [a.exe]", "no_entries", {"section": "categories"}),
        ("categories: {Meeting: a.exe}", "not_a_list", {"category": "Meeting"}),
        (
            "categories: {Meeting: [12]}",
            "not_a_process_name",
            {"value": 12, "category": "Meeting"},
        ),
        (
            "categories: {Meeting: [a.exe], Browser: [A.EXE]}",
            "duplicate_process",
            {"process": "A.EXE"},
        ),
        ("names: {a.exe: 5}", "name_is_not_text", {"process": "a.exe"}),
    ],
)
def test_faulty_user_file_is_explained_and_ignored(tmp_path, text, code, values):
    user = tmp_path / "categories.yaml"
    user.write_text(text, encoding="utf-8")
    mapping, problems = load_categories(DEFAULTS, user)
    assert problems == (CategoryProblem("categories.yaml", code, values),)
    assert mapping.category_of("Code.exe") == "Development"


def test_user_file_in_another_encoding(tmp_path):
    user = tmp_path / "categories.yaml"
    user.write_bytes("names: {a.exe: Müzik}".encode("cp1254"))
    assert load_categories(DEFAULTS, user)[1][0].code == "not_utf_8"


def test_log_text_is_english_and_without_process_names():
    problem = CategoryProblem("categories.yaml", "duplicate_process", {"process": "a.exe"})
    assert str(problem) == "categories.yaml: duplicate process"


def test_missing_default_file_still_works(tmp_path):
    mapping, problems = load_categories(tmp_path / "missing.yaml", None)
    assert [problem.code for problem in problems] == ["cannot_be_read"]
    assert mapping.category_of("LockApp.exe") == SYSTEM


def test_faulty_value_raises():
    with pytest.raises(CategoryError):
        parse_categories("text")


def test_ai_holds_only_claude_chatgpt_and_gemini_apps():
    mapping, _ = load_categories(DEFAULTS, None)
    ai = {p for p, c in mapping.categories.items() if c == "AI"}
    assert ai == {"claude.exe", "chatgpt.exe", "gemini.exe"}
    # Only the app itself: its installer is not AI.
    assert mapping.category_of("Gemini.exe") == "AI"
    assert mapping.category_of("GeminiSetup.exe") == "Other"


@pytest.mark.parametrize(
    ("process", "category"),
    [
        ("WhatsApp.Root.exe", "Social media"),
        ("WhatsApp.exe", "Social media"),
        ("Telegram.exe", "Social media"),
        ("Discord.exe", "Social media"),
        ("Spotify.exe", "Music"),
        ("Slack.exe", "Meeting"),
        ("ms-teams.exe", "Meeting"),  # New Teams.
        ("Teams.exe", "Meeting"),  # Classic Teams.
        ("Zoom.exe", "Meeting"),
        # Media was removed in v1.1: its apps are Other.
        ("vlc.exe", "Other"),
        ("Microsoft.Media.Player.exe", "Other"),
        ("Photos.exe", "Other"),
        ("steam.exe", "Other"),
    ],
)
def test_messaging_music_and_meeting_apps(process, category):
    mapping, _ = load_categories(DEFAULTS, None)
    assert mapping.category_of(process) == category


def test_old_name_chat_and_ai_means_ai():
    mapping = parse_categories({"categories": {"Chat and AI": ["Copilot.exe"], "AI": ["x.exe"]}})
    assert mapping.category_of("copilot.exe") == "AI"
    assert mapping.category_of("x.exe") == "AI"


def test_old_name_in_user_file_gives_no_problem(tmp_path):
    user = tmp_path / "categories.yaml"
    user.write_text("categories:\n  Chat and AI:\n    - Copilot.exe\n", encoding="utf-8")
    mapping, problems = load_categories(DEFAULTS, user)
    assert problems == ()
    assert mapping.category_of("Copilot.exe") == "AI"


def test_past_days_use_the_current_mapping():
    """Categories are not stored: an interval of v1.0 is shown with the new mapping."""
    from datetime import datetime, timedelta, timezone

    from app.analytics.activity import period_usage
    from app.tracker.intervals import Interval

    mapping, _ = load_categories(DEFAULTS, None)
    start = datetime(2025, 6, 1, 9, tzinfo=timezone.utc)
    old = [Interval("WhatsApp.Root.exe", "active", start, start + timedelta(hours=1))]
    usage = period_usage(old, start, start + timedelta(days=1), mapping.category_of)
    assert usage.categories == {"Social media": 3600}


def test_media_is_an_unknown_category(tmp_path):
    """Media was removed in v1.1. A user file that still uses it is warned like any other."""
    user = tmp_path / "categories.yaml"
    user.write_text("categories:\n  Media:\n    - vlc.exe\n", encoding="utf-8")
    mapping, problems = load_categories(DEFAULTS, user)
    assert [problem.code for problem in problems] == ["unknown_category"]
    assert problems[0].values["category"] == "Media"
    assert mapping.category_of("vlc.exe") == "Other"
