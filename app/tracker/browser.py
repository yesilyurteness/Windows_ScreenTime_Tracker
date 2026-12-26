"""The known site in the foreground browser window.

The window title is read only for the browsers in the configuration and held in memory for
one comparison. It is never stored, logged or printed: only the name of a matching site
leaves this module.

Incognito and InPrivate windows have the same title and window properties as normal ones.
Measured on Windows 11 with Chrome, only UI Automation tells them apart: such a window has a
toolbar button named "Gizli mod" in Turkish (measured) or "Incognito" in English. A window is
checked only when its title matches a site, and the answer is kept for a minute. If the
check fails, the window counts as private, so no site is stored.
"""

import logging
import time
from collections.abc import Callable

import win32gui

from app.analytics.sites import SiteMap

# Whole button names in the browser's interface language, compared without case. Only
# "Gizli mod" was measured. A prefix would also match "Gizlilik" (privacy).
PRIVATE_BUTTON_NAMES = frozenset({"gizli mod", "gizli", "incognito", "incognito mode", "inprivate"})
PRIVATE_CHECK_SECONDS = 60
# Browsers that put the profile name between the page and their own name.
_WITH_PROFILE = ("msedge.exe",)
_UIA_TIMEOUT_MS = 500

logger = logging.getLogger(__name__)


class BrowserSites:
    def __init__(
        self,
        sites: SiteMap,
        browsers: tuple[str, ...],
        is_private: Callable[[int], bool] | None = None,
        read_title: Callable[[int], str] = win32gui.GetWindowText,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sites = sites
        self._browsers = {name.lower() for name in browsers}
        self._is_private = is_private or is_private_window
        self._read_title = read_title
        self._clock = clock
        self._private: dict[int, tuple[bool, float]] = {}  # hwnd: (private, checked at)

    def site_of(self, hwnd: int | None, process_name: str | None) -> str | None:
        process = (process_name or "").lower()
        if not hwnd or process not in self._browsers:
            return None
        try:
            title = self._read_title(hwnd)
        except Exception as error:  # The window can close at any moment.
            logger.debug("Window title not readable: %s", type(error).__name__)
            return None
        site = self._sites.site_of(title, with_profile=process in _WITH_PROFILE)
        if site is None or self._private_window(hwnd):
            return None
        return site

    def _private_window(self, hwnd: int) -> bool:
        now = self._clock()
        known = self._private.get(hwnd)
        if known and now - known[1] < PRIVATE_CHECK_SECONDS:
            return known[0]
        # Window handles of closed windows are reused, so old answers are dropped.
        self._private = {
            key: value
            for key, value in self._private.items()
            if now - value[1] < PRIVATE_CHECK_SECONDS
        }
        try:
            private = bool(self._is_private(hwnd))
        except Exception as error:
            logger.debug("Private window check failed: %s", type(error).__name__)
            private = True
        self._private[hwnd] = (private, now)
        return private


_automation = None


def is_private_window(hwnd: int) -> bool:
    """True if the window has the Incognito or InPrivate button. Raises on any failure."""
    global _automation
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as uia

    if _automation is None:
        automation = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        try:
            # A browser that does not answer must not hold up the tracking loop for long.
            timeouts = automation.QueryInterface(uia.IUIAutomation2)
            timeouts.ConnectionTimeout = _UIA_TIMEOUT_MS
            timeouts.TransactionTimeout = _UIA_TIMEOUT_MS
        except Exception as error:
            logger.debug("UI Automation timeouts not set: %s", type(error).__name__)
        _automation = automation
    window = _automation.ElementFromHandle(hwnd)
    buttons = window.FindAll(
        uia.TreeScope_Descendants,
        _automation.CreatePropertyCondition(
            uia.UIA_ControlTypePropertyId, uia.UIA_ButtonControlTypeId
        ),
    )
    names = ((buttons.GetElement(index).CurrentName or "") for index in range(buttons.Length))
    return any(name.strip().casefold() in PRIVATE_BUTTON_NAMES for name in names)
