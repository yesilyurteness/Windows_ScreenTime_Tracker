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
    assert CATEGORIES == ("Development", "Browser", "Chat and AI", "Media", "Other", "System")


def test_shipped_file_is_valid():
    mapping, problems = load_categories(DEFAULTS, None)
    assert not problems
    assert mapping.category_of("Code.exe") == "Development"
    assert mapping.category_of("chrome.exe") == "Browser"
    assert mapping.category_of("claude.exe") == "Chat and AI"
    assert mapping.category_of("Spotify.exe") == "Media"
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
        "categories:\n  Media: [CHROME.exe]\nnames:\n  chrome.exe: Films\n", encoding="utf-8"
    )
    mapping, problems = load_categories(DEFAULTS, user)
    assert not problems
    assert mapping.category_of("chrome.exe") == "Media"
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
        ("categories: {Media: a.exe}", "not_a_list", {"category": "Media"}),
        (
            "categories: {Media: [12]}",
            "not_a_process_name",
            {"value": 12, "category": "Media"},
        ),
        (
            "categories: {Media: [a.exe], Browser: [A.EXE]}",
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
