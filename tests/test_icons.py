import logging
import os
import threading
from pathlib import Path

import pytest
from PIL import Image

from app.tracker import icons
from app.tracker.icons import ICON_PIXELS, IconCollector, choose_logo_file, icon_file

WINDOWS = Path(os.environ.get("WINDIR", r"C:\Windows"))
MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10">
  <Properties><Logo>Assets\\StoreLogo.png</Logo></Properties>
  <Applications>
    <Application Id="Updater" Executable="updater.exe">
      <uap:VisualElements Square44x44Logo="Assets\\Updater.png" />
    </Application>
    <Application Id="App" Executable="app\\Demo.exe">
      <uap:VisualElements Square150x150Logo="Assets\\Tile.png"
                          Square44x44Logo="Assets\\AppList.png" />
    </Application>
  </Applications>
</Package>
"""


def png(path, size, colour=(200, 30, 30, 255)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (size, size), colour).save(path)
    return path


def package(tmp_path, manifest=MANIFEST, files=("AppList.targetsize-40_altform-unplated.png",)):
    root = tmp_path / "Demo_1.0.0.0_x64__abc"
    root.mkdir()
    (root / "AppxManifest.xml").write_text(manifest, encoding="utf-8")
    for name in files:
        png(root / "Assets" / name, 40)
    (root / "Assets").mkdir(exist_ok=True)
    executable = root / "app" / "Demo.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"MZ")
    return root, executable


# Where icons go


@pytest.mark.parametrize("name", ["", ".", "..", "a/b.exe", r"a\b.exe", "a:b.exe", "a?.exe"])
def test_names_that_are_not_plain_file_names_get_no_file(tmp_path, name):
    assert icon_file(tmp_path, name) is None


def test_icon_file_is_named_after_the_process(tmp_path):
    assert icon_file(tmp_path, "WhatsApp.Root.exe") == tmp_path / "WhatsApp.Root.exe.png"


# Classic executables: measured on Windows


def test_icon_of_a_classic_executable():
    image = icons.executable_icon(WINDOWS / "explorer.exe")
    assert image is not None and image.mode == "RGBA" and image.size == (48, 48)
    alpha = image.getchannel("A").getextrema()
    assert alpha == (0, 255)  # A transparent background and an opaque picture.


def test_extracted_icon_is_a_transparent_square(tmp_path):
    image = icons.extract_icon(WINDOWS / "explorer.exe")
    assert image.size == (ICON_PIXELS, ICON_PIXELS) and image.mode == "RGBA"
    assert image.getchannel("A").getextrema()[0] == 0  # Transparent around the picture.


@pytest.mark.parametrize("content", [None, b"not an executable"])
def test_missing_or_broken_executable_has_no_icon(tmp_path, content):
    executable = tmp_path / "broken.exe"
    if content is not None:
        executable.write_bytes(content)
    assert icons.executable_icon(executable) is None
    assert icons.extract_icon(executable) is None


# Microsoft Store packages


def test_package_logo_of_the_application_with_this_executable(tmp_path):
    root, executable = package(tmp_path)
    png(root / "Assets" / "Updater.targetsize-40_altform-unplated.png", 40, (0, 0, 200, 255))
    image = icons.package_logo(executable)
    assert image.getpixel((5, 5)) == (200, 30, 30, 255)  # AppList, not Updater.


def test_package_logo_falls_back_to_the_first_application(tmp_path):
    manifest = MANIFEST.replace('Executable="app\\Demo.exe"', 'Executable="launcher.exe"')
    root, executable = package(tmp_path, manifest, files=())
    png(root / "Assets" / "Updater.scale-100.png", 44, (0, 0, 200, 255))
    assert icons.package_logo(executable).getpixel((5, 5)) == (0, 0, 200, 255)


def test_executable_outside_a_package_has_no_package_logo(tmp_path):
    executable = tmp_path / "Program" / "app.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"MZ")
    assert icons.package_logo(executable) is None


def test_manifest_with_a_document_type_is_not_read(tmp_path):
    manifest = MANIFEST.replace("<Package", '<!DOCTYPE Package [<!ENTITY a "b">]>\n<Package', 1)
    _, executable = package(tmp_path, manifest)
    assert icons.package_logo(executable) is None


@pytest.mark.parametrize("problem", ["broken manifest", "broken logo", "no logo file"])
def test_broken_package_gets_no_package_logo(tmp_path, problem):
    manifest = "<Package><Applications>" if problem == "broken manifest" else MANIFEST
    files = () if problem == "no logo file" else ("AppList.targetsize-40_altform-unplated.png",)
    root, executable = package(tmp_path, manifest, files)
    if problem == "broken logo":
        (root / "Assets" / files[0]).write_bytes(b"not a png")
    # The fake executable has no icon either, so nothing is saved and the page shows a letter.
    assert icons.extract_icon(executable) is None


def test_logo_variants_are_chosen_for_40_pixels(tmp_path):
    names = [
        "AppList.png",
        "AppList.scale-100.png",
        "AppList.scale-200.png",
        "AppList.targetsize-32_altform-unplated.png",
        "AppList.targetsize-48_altform-unplated.png",
        "AppList.targetsize-40.png",
        "AppList.targetsize-40_altform-lightunplated.png",
        "AppList.targetsize-40_altform-unplated_contrast-black.png",
        "AppList.scale-200_altform-colorful_theme-light.png",
        "Other.targetsize-40_altform-unplated.png",
    ]
    for name in names:
        png(tmp_path / name, 10)
    best = choose_logo_file(tmp_path / "AppList.png")
    assert best.name == "AppList.targetsize-48_altform-unplated.png"
    (tmp_path / best.name).unlink()
    (tmp_path / "AppList.targetsize-32_altform-unplated.png").unlink()
    # Then the scale whose size is at least 40 px: 44 px at scale 100.
    assert choose_logo_file(tmp_path / "AppList.png").name == "AppList.scale-100.png"


def test_logo_smaller_than_40_pixels_is_taken_if_nothing_else(tmp_path):
    for size in (16, 24, 32):
        png(tmp_path / f"AppList.targetsize-{size}_altform-unplated.png", size)
    assert choose_logo_file(tmp_path / "AppList.png").name.startswith("AppList.targetsize-32")


def test_logo_without_variants(tmp_path):
    png(tmp_path / "AppList.png", 44)
    assert choose_logo_file(tmp_path / "AppList.png").name == "AppList.png"
    assert choose_logo_file(tmp_path / "Missing.png") is None


def test_one_tone_glyph_gets_a_plate(tmp_path):
    glyph = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    glyph.paste((255, 255, 255, 255), (12, 12, 36, 36))  # White, as ChatGPT's logo.
    root, executable = package(tmp_path, files=())
    glyph.save(root / "Assets" / "AppList.targetsize-48_altform-unplated.png")
    image = icons.extract_icon(executable)
    assert image.getpixel((20, 2))[3] == 255  # The plate fills the square.
    assert image.getpixel((20, 2))[:3] == (32, 36, 43)


def test_coloured_logo_keeps_its_transparent_background(tmp_path):
    root, executable = package(tmp_path, files=())
    logo = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    logo.paste((200, 30, 30, 255), (8, 8, 40, 40))
    logo.save(root / "Assets" / "AppList.targetsize-48_altform-unplated.png")
    image = icons.extract_icon(executable)
    assert image.getpixel((0, 0))[3] == 0 and image.getpixel((20, 20))[:3] == (200, 30, 30)


# The collector


def red(executable):
    return Image.new("RGBA", (ICON_PIXELS, ICON_PIXELS), (200, 30, 30, 255))


def test_collector_extracts_once_per_process_name(tmp_path):
    found = []

    def find(name):
        found.append(name)
        return Path(f"C:/fake/{name}")

    collector = IconCollector(tmp_path, find=find, extract=red)
    collector.start()
    for name in ["chrome.exe", "Code.exe", "CHROME.EXE", "chrome.exe", None, "Code.exe"]:
        collector.seen(name)
    collector.stop()
    assert found == ["chrome.exe", "Code.exe"]
    saved = sorted(path.name for path in (tmp_path / "icons").iterdir())
    assert saved == ["Code.exe.png", "chrome.exe.png"]
    with Image.open(tmp_path / "icons" / "chrome.exe.png") as image:
        assert image.size == (ICON_PIXELS, ICON_PIXELS) and image.mode == "RGBA"


def test_existing_icon_is_not_extracted_again(tmp_path):
    png(tmp_path / "icons" / "chrome.exe.png", ICON_PIXELS)
    calls = []
    collector = IconCollector(tmp_path, find=calls.append, extract=red)
    assert collector.save("chrome.exe") is False
    assert calls == []


def test_process_that_is_gone_or_has_no_icon_saves_nothing(tmp_path):
    assert IconCollector(tmp_path, find=lambda name: None, extract=red).save("a.exe") is False
    none = IconCollector(tmp_path, find=lambda name: Path("a.exe"), extract=lambda exe: None)
    assert none.save("a.exe") is False
    assert not (tmp_path / "icons").exists()


def test_seen_does_not_wait_for_the_extraction(tmp_path):
    release = threading.Event()

    def slow(executable):
        release.wait(5)
        return red(executable)

    collector = IconCollector(tmp_path, find=lambda name: Path(name), extract=slow)
    collector.start()
    collector.seen("a.exe")
    collector.seen("b.exe")  # Returns at once, while a.exe is still being extracted.
    assert not (tmp_path / "icons" / "a.exe.png").exists()
    release.set()
    collector.stop()
    assert (tmp_path / "icons" / "b.exe.png").exists()


def test_errors_are_logged_by_type_and_do_not_stop_the_collector(tmp_path, caplog):
    def find(name):
        if name == "bad.exe":
            raise PermissionError(r"C:\Program Files\Secret\bad.exe")
        return Path(name)

    collector = IconCollector(tmp_path, find=find, extract=red)
    collector.start()
    collector.seen("bad.exe")
    collector.seen("good.exe")
    with caplog.at_level(logging.WARNING):
        collector.stop()
    assert (tmp_path / "icons" / "good.exe.png").exists()
    messages = [record.getMessage() for record in caplog.records]
    assert messages == ["Icon not saved: PermissionError"]
    assert "Secret" not in caplog.text


def test_finds_the_executable_of_a_running_process():
    import psutil

    name = psutil.Process().name()
    assert icons.find_executable(name) is not None
    assert icons.find_executable("no-such-process-for-sure.exe") is None


@pytest.mark.parametrize(
    "logo",
    [
        r"\\server\share\logo.png",
        r"C:\Windows\logo.png",
        r"\Windows\logo.png",
        r"..\outside\logo.png",
        r"Assets\..\..\logo.png",
    ],
)
def test_logo_outside_the_package_is_not_read(tmp_path, logo, monkeypatch):
    manifest = MANIFEST.replace("Assets\\AppList.png", logo)
    _, executable = package(tmp_path, manifest)
    touched = []
    monkeypatch.setattr(icons, "choose_logo_file", lambda path: touched.append(path))
    assert icons.package_logo(executable) is None
    assert touched == []  # Refused before any file access.
