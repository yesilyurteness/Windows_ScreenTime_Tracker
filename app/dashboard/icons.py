"""Icons of the rows in the most used table, embedded in the page as data URIs.

Application icons are the files that the tracker saves in <data_dir>/icons. Site icons are
your own files in <data_dir>/site-icons if there are any, else Simple Icons (CC0) in
static/site-icons, in the colour of their brand. All are embedded as images (<img>), never
as inline SVG, so that nothing in a file can run. They are data URIs, because Streamlit
serves static files only below the app folder, and nothing may come from another server.
A row without an icon shows the first letter of its name instead (components.py).
"""

import base64
import os
import re
import stat
from functools import lru_cache
from pathlib import Path

from app.dashboard.theme import TOKENS
from app.tracker.icons import ICONS_DIR_NAME, icon_file

SITE_ICON_DIR = Path(__file__).parent / "static" / "site-icons"
# Site name in sites.yaml: file and brand colour, both from Simple Icons. Not every default
# site is in Simple Icons (LinkedIn and ChatGPT are not); those show a letter.
SITE_ICONS = {
    "YouTube": ("youtube.svg", "#FF0000"),
    "X": ("x.svg", "#000000"),
    "Instagram": ("instagram.svg", "#FF0069"),
    "Facebook": ("facebook.svg", "#0866FF"),
    "Reddit": ("reddit.svg", "#FF4500"),
    "TikTok": ("tiktok.svg", "#000000"),
    "Gemini": ("googlegemini.svg", "#8E75B2"),
    "Claude": ("claude.svg", "#D97757"),
    "Spotify": ("spotify.svg", "#1ED760"),
    "Netflix": ("netflix.svg", "#E50914"),
}
# Your own site icons: <data_dir>/site-icons/<file name of the site>.svg or .png.
USER_SITE_ICONS_DIR_NAME = "site-icons"
MAX_USER_ICON_BYTES = 256 * 1024
_USER_ICON_TYPES = {".svg": "image/svg+xml", ".png": "image/png"}  # In this order.
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# A brand colour that is darker than this against the dark card, such as the black of X,
# is drawn in the text colour instead (WCAG minimum for graphics).
MIN_DARK_CONTRAST = 3.0


def site_icon(site: str, theme: str, data_dir: Path | None = None) -> str | None:
    """Data URI of the site's icon, or None if there is none.

    Your own file in <data_dir>/site-icons wins over the icon of the project.
    """
    if data_dir is not None:
        own = user_site_icon(data_dir, site)
        if own:
            return own
    entry = SITE_ICONS.get(site)
    if entry is None:
        return None
    file, colour = entry
    return _site_uri(file, site_colour(colour, theme))


def site_colour(colour: str, theme: str) -> str:
    if theme == "dark" and contrast(colour, TOKENS["dark"]["card"]) < MIN_DARK_CONTRAST:
        return TOKENS["dark"]["ink"]
    return colour


@lru_cache(maxsize=64)
def _site_uri(file: str, colour: str) -> str:
    svg = (SITE_ICON_DIR / file).read_text(encoding="utf-8")
    svg = svg.replace("<svg ", f'<svg fill="{colour}" ', 1)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def site_file_name(site: str) -> str | None:
    """Name of a site's own icon file, without extension: "Google Gemini" -> "google-gemini".

    None if the name cannot be a plain file name.
    """
    name = re.sub(r"\s+", "-", site.strip().lower())
    if not name or name.strip(".") == "" or _FORBIDDEN.search(name):
        return None
    return name


def user_site_icon(data_dir: Path, site: str) -> str | None:
    """Data URI of your own icon for the site, or None.

    Only a regular file directly in the folder counts: no sub folder, link or other reparse
    point, at most MAX_USER_ICON_BYTES, and a real PNG or SVG. Anything else is ignored, and
    the row falls back to the icon of the project or a letter.
    """
    name = site_file_name(site)
    if name is None:
        return None
    folder = data_dir / USER_SITE_ICONS_DIR_NAME
    if not _is_plain(folder, directory=True):
        return None
    for suffix, kind in _USER_ICON_TYPES.items():
        path = folder / f"{name}{suffix}"
        try:
            info = os.lstat(path)
        except OSError:
            continue
        if not _is_plain_stat(info, directory=False) or info.st_size > MAX_USER_ICON_BYTES:
            continue
        uri = _user_uri(str(path), kind, info.st_mtime_ns, info.st_size)
        if uri:
            return uri
    return None


def _is_plain(path: Path, directory: bool) -> bool:
    try:
        return _is_plain_stat(os.lstat(path), directory)
    except OSError:
        return False


def _is_plain_stat(info: os.stat_result, directory: bool) -> bool:
    """A regular file or folder, not a link, junction or other reparse point."""
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)


@lru_cache(maxsize=64)
def _user_uri(path: str, kind: str, changed: int, size: int) -> str | None:
    """changed and size are part of the key, so that F5 shows a replaced file."""
    try:
        content = Path(path).read_bytes()
    except OSError:
        return None
    if len(content) > MAX_USER_ICON_BYTES or not _looks_like(content, kind):
        return None
    return f"data:{kind};base64," + base64.b64encode(content).decode("ascii")


def _looks_like(content: bytes, kind: str) -> bool:
    if kind == "image/png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return re.search(r"<svg[\s>]", text) is not None


def app_icon(data_dir: Path, process: str) -> str | None:
    """Data URI of the icon the tracker saved for this process, or None if there is none."""
    path = icon_file(data_dir / ICONS_DIR_NAME, process)
    if path is None:
        return None
    try:
        changed = path.stat().st_mtime_ns
    except OSError:
        return None
    return _png_uri(str(path), changed)


@lru_cache(maxsize=256)
def _png_uri(path: str, changed: int) -> str | None:
    """changed is part of the key, so that a replaced file is read again."""
    try:
        content = Path(path).read_bytes()
    except OSError:
        return None
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        return None  # Not a PNG: the row shows its letter.
    return "data:image/png;base64," + base64.b64encode(content).decode("ascii")


def contrast(first: str, second: str) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _luminance(colour: str) -> float:
    channels = [int(colour[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


__all__ = [
    "SITE_ICONS",
    "app_icon",
    "contrast",
    "site_colour",
    "site_file_name",
    "site_icon",
    "user_site_icon",
]
