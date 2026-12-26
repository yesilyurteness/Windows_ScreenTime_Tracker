import base64
import os
import re

import pytest
from PIL import Image

from app.analytics.sites import DEFAULT_SITES_PATH, load_sites
from app.dashboard import components, icons
from app.dashboard.icons import SITE_ICON_DIR, SITE_ICONS, app_icon, site_icon
from app.dashboard.localization import Locale
from app.dashboard.theme import TOKENS

EN = Locale("en")


def svg_of(uri):
    assert uri.startswith("data:image/svg+xml;base64,")
    return base64.b64decode(uri.split(",", 1)[1]).decode("utf-8")


def save_png(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (40, 40), (200, 30, 30, 255)).save(folder / name)


# Site icons


def test_site_icons_belong_to_default_sites_and_exist():
    defaults, problems = load_sites(DEFAULT_SITES_PATH, None)
    assert not problems
    assert set(SITE_ICONS) <= set(defaults.categories)
    for file, colour in SITE_ICONS.values():
        assert (SITE_ICON_DIR / file).is_file(), file
        assert re.fullmatch(r"#[0-9A-F]{6}", colour)
    # Every shipped file is used.
    assert {file for file, _ in SITE_ICONS.values()} == {p.name for p in SITE_ICON_DIR.iterdir()}


def test_sites_not_in_simple_icons_have_no_icon():
    assert site_icon("LinkedIn", "light") is None
    assert site_icon("ChatGPT", "light") is None
    assert site_icon("My own site", "dark") is None


def test_site_icons_are_plain_svg_without_scripts_or_links():
    for path in SITE_ICON_DIR.iterdir():
        text = path.read_text(encoding="utf-8")
        assert set(re.findall(r"<([a-zA-Z]+)", text)) == {"svg", "title", "path"}, path.name
        assert "href" not in text and "script" not in text.lower()


def test_site_icon_has_the_brand_colour():
    assert 'fill="#FF0000"' in svg_of(site_icon("YouTube", "light"))
    assert 'fill="#FF0000"' in svg_of(site_icon("YouTube", "dark"))
    assert 'fill="#000000"' in svg_of(site_icon("X", "light"))


@pytest.mark.parametrize("site", ["X", "TikTok"])
def test_black_icons_take_the_text_colour_in_dark_mode(site):
    assert f'fill="{TOKENS["dark"]["ink"]}"' in svg_of(site_icon(site, "dark"))


def test_every_dark_mode_icon_can_be_seen():
    for file, colour in SITE_ICONS.values():
        drawn = icons.site_colour(colour, "dark")
        assert icons.contrast(drawn, TOKENS["dark"]["card"]) >= icons.MIN_DARK_CONTRAST, file


# Application icons


def test_app_icon_is_the_saved_png(tmp_path):
    save_png(tmp_path / "icons", "chrome.exe.png")
    uri = app_icon(tmp_path, "chrome.exe")
    assert uri.startswith("data:image/png;base64,")
    assert base64.b64decode(uri.split(",", 1)[1]).startswith(b"\x89PNG")


def test_app_without_a_saved_icon_has_none(tmp_path):
    assert app_icon(tmp_path, "chrome.exe") is None
    assert app_icon(tmp_path, "../chrome.exe") is None


def test_broken_icon_file_is_not_shown(tmp_path):
    (tmp_path / "icons").mkdir()
    (tmp_path / "icons" / "a.exe.png").write_bytes(b"not a png")
    assert app_icon(tmp_path, "a.exe") is None


def test_replaced_icon_is_read_again(tmp_path):
    save_png(tmp_path / "icons", "a.exe.png")
    first = app_icon(tmp_path, "a.exe")
    path = tmp_path / "icons" / "a.exe.png"
    Image.new("RGBA", (40, 40), (0, 0, 200, 255)).save(path)
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000))
    assert app_icon(tmp_path, "a.exe") != first


# In the table


def test_icon_is_decoration_only():
    html = components.row_icon("YouTube", "data:image/png;base64,AAAA")
    assert html == (
        '<img class="stt-app-icon" src="data:image/png;base64,AAAA" alt="" '
        'width="20" height="20">'
    )


def test_row_without_icon_shows_its_first_letter():
    html = components.row_icon("visual Studio Code", None)
    assert html == '<span class="stt-app-icon stt-letter" aria-hidden="true">V</span>'
    assert ">&lt;<" in components.row_icon("<b>evil", None)


def test_every_row_has_an_icon_or_a_letter():
    rows = [
        ("YouTube", "Google Chrome", "Social media", 600, "data:image/svg+xml;base64,AA"),
        ("Google Chrome", "chrome.exe · other sites", "Browser", 300, "data:image/png;base64,B"),
        ("Code.exe", "Code.exe", "Development", 200),
    ]
    short = [
        ("Paint", "mspaint.exe", "Other", 20, None),
        ("X", "Google Chrome", "Social media", 10),
    ]
    html = components.app_table(rows, 60, short, EN)
    rowheaders = re.findall(r'<span role="rowheader">(.*?)</span></span>', html)
    assert len(rowheaders) == 6  # 3 rows, System and 2 rows inside Other.
    starts = ('<img class="stt-app-icon"', '<span class="stt-app-icon')
    assert all(cell.startswith(starts) for cell in rowheaders)
    sources = re.findall(r'src="([^"]+)"', html)
    assert sources and all(source.startswith("data:image/") for source in sources)
    assert "http" not in html


# Your own site icons

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h24v24H0z"/></svg>'


def own_folder(tmp_path):
    folder = tmp_path / "site-icons"
    folder.mkdir()
    return folder


@pytest.mark.parametrize(
    ("site", "name"),
    [
        ("LinkedIn", "linkedin"),
        ("ChatGPT", "chatgpt"),
        ("Google  Gemini", "google-gemini"),
        (" My Site ", "my-site"),
        ("..", None),
        ("a/b", None),
        ("a\\b", None),
        ("c:x", None),
        ("", None),
    ],
)
def test_file_name_of_a_site(site, name):
    assert icons.site_file_name(site) == name


def test_own_icon_wins_over_the_project_icon(tmp_path):
    folder = own_folder(tmp_path)
    (folder / "youtube.svg").write_bytes(SVG)
    uri = site_icon("YouTube", "light", tmp_path)
    assert uri == "data:image/svg+xml;base64," + base64.b64encode(SVG).decode("ascii")
    assert site_icon("YouTube", "light") != uri  # Without the data folder: the project's.


def test_own_icon_for_a_site_without_one(tmp_path):
    save_png(own_folder(tmp_path), "linkedin.png")
    assert site_icon("LinkedIn", "dark", tmp_path).startswith("data:image/png;base64,")


def test_svg_comes_before_png(tmp_path):
    folder = own_folder(tmp_path)
    save_png(folder, "chatgpt.png")
    (folder / "chatgpt.svg").write_bytes(SVG)
    assert site_icon("ChatGPT", "light", tmp_path).startswith("data:image/svg+xml;")


@pytest.mark.parametrize(
    "problem", ["missing", "broken png", "broken svg", "too large", "not utf-8"]
)
def test_unusable_own_icon_falls_back(tmp_path, problem):
    folder = own_folder(tmp_path)
    if problem == "broken png":
        (folder / "youtube.png").write_bytes(b"not a png")
    elif problem == "broken svg":
        (folder / "youtube.svg").write_bytes(b"<html>no picture</html>")
    elif problem == "too large":
        (folder / "youtube.svg").write_bytes(SVG + b" " * icons.MAX_USER_ICON_BYTES)
    elif problem == "not utf-8":
        (folder / "youtube.svg").write_bytes(b"\xff\xfe<svg>")
    assert site_icon("YouTube", "light", tmp_path) == site_icon("YouTube", "light")
    assert site_icon("LinkedIn", "light", tmp_path) is None


def test_icon_of_exactly_the_limit_is_shown(tmp_path):
    content = SVG + b" " * (icons.MAX_USER_ICON_BYTES - len(SVG))
    (own_folder(tmp_path) / "linkedin.svg").write_bytes(content)
    assert site_icon("LinkedIn", "light", tmp_path) is not None


def test_sub_folders_are_not_read(tmp_path):
    folder = own_folder(tmp_path)
    (folder / "linkedin.svg").mkdir()  # A folder with the name of a file.
    (folder / "linkedin.svg" / "linkedin.svg").write_bytes(SVG)
    (folder / "more").mkdir()
    (folder / "more" / "linkedin.svg").write_bytes(SVG)
    assert site_icon("LinkedIn", "light", tmp_path) is None


def test_linked_file_is_not_read(tmp_path):
    folder = own_folder(tmp_path)
    target = tmp_path / "elsewhere.svg"
    target.write_bytes(SVG)
    try:
        os.symlink(target, folder / "linkedin.svg")
    except OSError:
        pytest.skip("Creating a symbolic link needs a privilege on this Windows account")
    assert site_icon("LinkedIn", "light", tmp_path) is None


def test_linked_folder_is_not_read(tmp_path):
    import _winapi

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "linkedin.svg").write_bytes(SVG)
    _winapi.CreateJunction(str(elsewhere), str(tmp_path / "site-icons"))
    assert (tmp_path / "site-icons" / "linkedin.svg").is_file()  # Windows follows it.
    assert site_icon("LinkedIn", "light", tmp_path) is None


def test_replaced_own_icon_is_shown_after_reload(tmp_path):
    path = own_folder(tmp_path) / "linkedin.svg"
    path.write_bytes(SVG)
    first = site_icon("LinkedIn", "light", tmp_path)
    path.write_bytes(SVG.replace(b"24v24", b"12v12"))
    assert site_icon("LinkedIn", "light", tmp_path) != first


def test_own_svg_is_shown_as_an_image_and_its_script_cannot_run(tmp_path):
    evil = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    (own_folder(tmp_path) / "linkedin.svg").write_bytes(evil)
    uri = site_icon("LinkedIn", "light", tmp_path)
    html = components.row_icon("LinkedIn", uri)
    # Only inside a base64 data URI of an <img>, which browsers do not run scripts in.
    assert html.startswith('<img class="stt-app-icon" src="data:image/svg+xml;base64,')
    assert "<script" not in html and "<svg" not in html
