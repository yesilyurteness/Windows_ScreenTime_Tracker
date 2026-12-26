import logging

import pytest

from app.analytics.sites import DEFAULT_SITES_PATH, load_sites
from app.tracker import browser
from app.tracker.browser import PRIVATE_CHECK_SECONDS, BrowserSites

SITES, _ = load_sites(DEFAULT_SITES_PATH, None)
SECRET = "Private letter to my doctor"


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make(titles, private=lambda hwnd: False, clock=None):
    return BrowserSites(
        SITES,
        ("chrome.exe", "msedge.exe"),
        is_private=private,
        read_title=titles.__getitem__,
        clock=clock or Clock(),
    )


def test_site_of_a_browser_window():
    sites = make({1: f"{SECRET} - YouTube - Google Chrome"})
    assert sites.site_of(1, "chrome.exe") == "YouTube"
    assert sites.site_of(1, "CHROME.EXE") == "YouTube"


def test_other_processes_are_never_read():
    def fail(hwnd):
        pytest.fail("title read")

    sites = BrowserSites(SITES, ("chrome.exe",), is_private=lambda hwnd: False, read_title=fail)
    assert sites.site_of(1, "Code.exe") is None
    assert sites.site_of(1, None) is None
    assert sites.site_of(None, "chrome.exe") is None


def test_unknown_page_has_no_site_and_needs_no_private_check():
    def fail(hwnd):
        pytest.fail("checked")

    assert make({1: f"{SECRET} - Google Chrome"}, fail).site_of(1, "chrome.exe") is None


def test_private_window_has_no_site():
    sites = make({1: "Home / X - Google Chrome"}, private=lambda hwnd: True)
    assert sites.site_of(1, "chrome.exe") is None


def test_failed_private_check_counts_as_private():
    def broken(hwnd):
        raise OSError("UI Automation failed")

    assert make({1: "Home / X - Google Chrome"}, broken).site_of(1, "chrome.exe") is None


def test_unreadable_title_has_no_site():
    def gone(hwnd):
        raise RuntimeError("window closed")

    sites = BrowserSites(SITES, ("chrome.exe",), is_private=lambda hwnd: False, read_title=gone)
    assert sites.site_of(1, "chrome.exe") is None


def test_private_check_is_kept_for_a_minute_per_window():
    checks = []
    clock = Clock()

    def private(hwnd):
        checks.append(hwnd)
        return hwnd == 2

    titles = {1: "Home / X - Google Chrome", 2: "Home / X - Google Chrome"}
    sites = make(titles, private, clock)
    assert [sites.site_of(1, "chrome.exe"), sites.site_of(2, "chrome.exe")] == ["X", None]
    clock.now = PRIVATE_CHECK_SECONDS - 1
    assert [sites.site_of(1, "chrome.exe"), sites.site_of(2, "chrome.exe")] == ["X", None]
    assert checks == [1, 2]
    clock.now = PRIVATE_CHECK_SECONDS
    sites.site_of(1, "chrome.exe")
    assert checks == [1, 2, 1]


def test_edge_profile_is_skipped():
    sites = make({1: "Feed | LinkedIn - Work - Microsoft\u200b Edge"})
    assert sites.site_of(1, "msedge.exe") == "LinkedIn"


def test_title_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG)

    def broken(hwnd):
        raise OSError(SECRET)

    make({1: f"{SECRET} - YouTube - Google Chrome"}, broken).site_of(1, "chrome.exe")
    make({1: f"{SECRET} - Google Chrome"}).site_of(1, "chrome.exe")
    assert caplog.records  # The failed check is logged ...
    assert SECRET not in caplog.text  # ... without the title or the error text.


@pytest.mark.parametrize(
    ("names", "private"),
    [
        (["Geri", "Gizli mod", "Menü"], True),
        (["Incognito"], True),
        (["InPrivate"], True),
        (["Gizlilik ve güvenlik", "Yer işareti: Gizli tarifler"], False),
        ([], False),
    ],
)
def test_private_button_names(names, private):
    assert any(name.strip().casefold() in browser.PRIVATE_BUTTON_NAMES for name in names) is (
        private
    )
