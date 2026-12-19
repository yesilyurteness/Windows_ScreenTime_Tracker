from pathlib import Path

import pytest

from app.analytics.categories import (
    CATEGORIES,
    OTHER,
    SYSTEM,
    CategoryError,
    CategoryMap,
    load_categories,
    parse_categories,
)
from app.analytics.usage import SYSTEM_PROCESSES

DEFAULTS = Path(__file__).resolve().parent.parent / "config" / "categories.yaml"


def test_fixed_order():
    assert CATEGORIES == ("Development", "Browser", "Chat and AI", "Media", "Other", "System")


def test_shipped_file_is_valid():
    mapping, problem = load_categories(DEFAULTS, None)
    assert problem is None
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
    mapping, problem = load_categories(DEFAULTS, user)
    assert problem is None
    assert mapping.category_of("chrome.exe") == "Media"
    assert mapping.name_of("chrome.exe") == "Films"
    assert mapping.category_of("Code.exe") == "Development"


@pytest.mark.parametrize("text", ["", "# only comments\n", "categories:\nnames:\n"])
def test_empty_user_file_is_fine(tmp_path, text):
    user = tmp_path / "categories.yaml"
    user.write_text(text, encoding="utf-8")
    mapping, problem = load_categories(DEFAULTS, user)
    assert problem is None
    assert mapping.category_of("Code.exe") == "Development"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("categories: [", "not valid YAML"),
        ("- Code.exe", "categories"),
        ("category: {}", "category"),
        ("categories: {Games: [a.exe]}", "Games"),
        ("categories: {Media: a.exe}", "Media"),
        ("categories: {Media: [12]}", "12"),
        ("categories: {Media: [a.exe], Browser: [A.EXE]}", "A.EXE"),
        ("names: {a.exe: 5}", "a.exe"),
    ],
)
def test_faulty_user_file_is_explained_and_ignored(tmp_path, text, message):
    user = tmp_path / "categories.yaml"
    user.write_text(text, encoding="utf-8")
    mapping, problem = load_categories(DEFAULTS, user)
    assert message in problem
    assert mapping.category_of("Code.exe") == "Development"


def test_user_file_in_another_encoding(tmp_path):
    user = tmp_path / "categories.yaml"
    user.write_bytes("names: {a.exe: Müzik}".encode("cp1254"))
    assert "UTF-8" in load_categories(DEFAULTS, user)[1]


def test_missing_default_file_still_works(tmp_path):
    mapping, problem = load_categories(tmp_path / "missing.yaml", None)
    assert problem
    assert mapping.category_of("LockApp.exe") == SYSTEM


def test_faulty_value_raises():
    with pytest.raises(CategoryError):
        parse_categories("text")
