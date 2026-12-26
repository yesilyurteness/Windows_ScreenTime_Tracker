"""Icons of applications, saved once per process name for the dashboard.

The tracker reports every foreground process name. A background thread finds the executable
of a running process with that name, takes its icon and saves it as
<data_dir>/icons/<process name>.png. The executable path is only used in memory: it is not
stored and not logged.

Microsoft Store (MSIX) applications get the logo of their package, as the Start menu shows
it. Other applications get the icon inside their executable.
"""

import ctypes
import logging
import queue
import re
import threading
import xml.etree.ElementTree as ElementTree
from ctypes import wintypes
from pathlib import Path, PureWindowsPath

import psutil
from PIL import Image, ImageDraw

ICONS_DIR_NAME = "icons"
# Shown at 20 px, twice as many for high DPI screens.
ICON_PIXELS = 40
_EXTRACT_PIXELS = 48
_MANIFEST = "AppxManifest.xml"
# The executable can be in a sub folder of its package, such as app\claude.exe.
_MANIFEST_LEVELS = 4
_MANIFEST_MAX_BYTES = 1_000_000
_STOP_TIMEOUT_SECONDS = 5
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

logger = logging.getLogger(__name__)


def icon_file(folder: Path, process_name: str) -> Path | None:
    """Where the icon of a process is saved. None for a name that is not a plain file name."""
    if not process_name or process_name in (".", "..") or _FORBIDDEN.search(process_name):
        return None
    return folder / f"{process_name}.png"


class IconCollector:
    """Saves the icon of each process name once, without blocking the caller."""

    def __init__(self, data_dir: Path, find=None, extract=None) -> None:
        self._folder = data_dir / ICONS_DIR_NAME
        self._find = find or find_executable
        self._extract = extract or extract_icon
        self._requested: set[str] = set()
        self._queue: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, name="icons", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._queue.put(None)
        self._thread.join(_STOP_TIMEOUT_SECONDS)

    def seen(self, process_name: str | None) -> None:
        """Called on every check. Only the first call for a name does anything."""
        if not process_name or process_name.lower() in self._requested:
            return
        self._requested.add(process_name.lower())
        self._queue.put(process_name)

    def _run(self) -> None:
        while (process_name := self._queue.get()) is not None:
            try:
                self.save(process_name)
            except Exception as error:  # An icon is never worth stopping the tracker.
                logger.warning("Icon not saved: %s", type(error).__name__)

    def save(self, process_name: str) -> bool:
        """True if an icon was saved. An icon that exists is kept."""
        target = icon_file(self._folder, process_name)
        if target is None or target.exists():
            return False
        executable = self._find(process_name)
        if executable is None:
            return False
        image = self._extract(executable)
        if image is None:
            return False
        self._folder.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".tmp")
        image.save(partial, format="PNG")
        partial.replace(target)
        return True


def find_executable(process_name: str) -> Path | None:
    """The executable of a running process with this name."""
    wanted = process_name.lower()
    for process in psutil.process_iter(["name", "exe"]):
        name, exe = process.info.get("name"), process.info.get("exe")
        if name and exe and name.lower() == wanted:
            return Path(exe)
    return None


def extract_icon(executable: Path) -> Image.Image | None:
    """ICON_PIXELS square RGBA image, or None if there is no usable icon."""
    try:
        image = package_logo(executable)
    except (OSError, ValueError, ElementTree.ParseError) as error:
        # A broken package: the executable may still have an icon of its own.
        logger.debug("Package logo not readable: %s", type(error).__name__)
        image = None
    image = image or executable_icon(executable)
    if image is None:
        return None
    image = image.convert("RGBA")
    plate = _plate_for(image)
    inner = ICON_PIXELS if plate is None else round(ICON_PIXELS * 0.7)
    image.thumbnail((inner, inner), Image.Resampling.LANCZOS)
    square = Image.new("RGBA", (ICON_PIXELS, ICON_PIXELS), (0, 0, 0, 0))
    if plate is not None:
        draw = ImageDraw.Draw(square)
        draw.rounded_rectangle((0, 0, ICON_PIXELS - 1, ICON_PIXELS - 1), radius=8, fill=plate)
    left, top = (ICON_PIXELS - image.width) // 2, (ICON_PIXELS - image.height) // 2
    square.alpha_composite(image, (left, top))
    return square


# A glyph of one light or dark tone, such as the white logo of ChatGPT, disappears on one of
# the two themes. It gets a plate of the other tone.
_DARK_PLATE = (32, 36, 43, 255)
_LIGHT_PLATE = (236, 238, 241, 255)


def _plate_for(image: Image.Image) -> tuple[int, int, int, int] | None:
    data = image.tobytes()  # RGBA, four bytes per pixel.
    opaque = [data[i : i + 4] for i in range(0, len(data), 4) if data[i + 3] >= 128]
    if not opaque or len(opaque) == image.width * image.height:
        return None  # Empty, or it has a background of its own.
    if any(max(pixel[:3]) - min(pixel[:3]) > 40 for pixel in opaque):
        return None  # Coloured.
    light = sum(sum(pixel[:3]) / 3 for pixel in opaque) / len(opaque)
    if light >= 200:
        return _DARK_PLATE
    if light <= 55:
        return _LIGHT_PLATE
    return None


# Microsoft Store applications


def package_logo(executable: Path) -> Image.Image | None:
    """The app list logo from the AppxManifest.xml of the package, if there is one."""
    root = _package_root(executable)
    if root is None:
        return None
    logo = _logo_name(root / _MANIFEST, executable.relative_to(root))
    if not logo:
        return None
    # Checked before the file system is touched: the manifest can be anybody's file, and a
    # UNC path such as \\server\share would make Windows contact that server.
    relative = PureWindowsPath(logo)
    if relative.drive or relative.root or ".." in relative.parts:
        return None
    best = choose_logo_file(root / relative)
    if best is None or not best.resolve().is_relative_to(root.resolve()):
        return None
    with Image.open(best) as image:
        image.load()
        return image


def _package_root(executable: Path) -> Path | None:
    folder = executable.parent
    for _ in range(_MANIFEST_LEVELS):
        if (folder / _MANIFEST).is_file():
            return folder
        if folder.parent == folder:
            break
        folder = folder.parent
    return None


def _logo_name(manifest: Path, relative_exe: Path) -> str | None:
    """The Square44x44Logo of the application with this executable.

    Falls back to the first application, then to the logo of the package. Spotify, for
    example, lists only its launcher as an application.
    """
    content = manifest.read_bytes()
    # Manifests have no document type. Without one, no entity can be declared or expanded.
    if len(content) > _MANIFEST_MAX_BYTES or b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        return None
    tree = ElementTree.ElementTree(ElementTree.fromstring(content))
    wanted = _normal(str(relative_exe))
    logos, first = None, None
    for element in tree.iter():
        if _local(element.tag) != "Application":
            continue
        visual = next(
            (child for child in element.iter() if _local(child.tag) == "VisualElements"), None
        )
        logo = visual.get("Square44x44Logo") if visual is not None else None
        if logo and first is None:
            first = logo
        if logo and _normal(element.get("Executable", "")) == wanted:
            logos = logo
            break
    if logos or first:
        return logos or first
    package = next((e for e in tree.iter() if _local(e.tag) == "Logo"), None)
    return package.text.strip() if package is not None and package.text else None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _normal(path: str) -> str:
    return path.replace("/", "\\").lower()


_QUALIFIED = re.compile(r"^(?P<stem>.+?)\.(?P<qualifiers>[^.]+)$")


def choose_logo_file(logo: Path) -> Path | None:
    """The file of a logo that suits ICON_PIXELS best.

    Packages keep variants next to the named file, such as
    Square44x44Logo.targetsize-40_altform-unplated.png or Square44x44Logo.scale-200.png.
    Unplated sizes have a transparent background and come first, then scaled files, then
    plated sizes. Contrast and theme variants are skipped. Of one kind, the smallest that is
    at least ICON_PIXELS wins, else the largest.
    """
    folder, stem, suffix = logo.parent, logo.stem.lower(), logo.suffix.lower()
    candidates = []
    for path in folder.iterdir():
        if path.suffix.lower() != suffix:
            continue
        name = path.stem.lower()
        if name == stem:
            candidates.append((3, _pixels_of(path), path))
            continue
        match = _QUALIFIED.match(name)
        if not match or match["stem"] != stem:
            continue
        rank_size = _rank(match["qualifiers"].split("_"))
        if rank_size:
            candidates.append((*rank_size, path))
    if not candidates:
        return None

    def order(item):
        rank, size, _ = item
        return (rank, size < ICON_PIXELS, size if size >= ICON_PIXELS else -size)

    return min(candidates, key=order)[2]


def _rank(qualifiers: list[str]) -> tuple[int, int] | None:
    values = dict(part.split("-", 1) for part in qualifiers if "-" in part)
    if "contrast" in values or "theme" in values:
        return None
    altform = values.get("altform")
    if altform not in (None, "unplated"):
        return None  # lightunplated, colorful and others.
    if "targetsize" in values and values["targetsize"].isdigit():
        return (0 if altform == "unplated" else 2), int(values["targetsize"])
    if "scale" in values and values["scale"].isdigit() and altform is None:
        return 1, 44 * int(values["scale"]) // 100
    return None


def _pixels_of(path: Path) -> int:
    try:
        with Image.open(path) as image:
            return min(image.size)
    except OSError:
        return 0


# Icons inside executables


class _IconInfo(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _windows():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    user32.PrivateExtractIconsW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT), wintypes.UINT,
        wintypes.UINT,
    ]
    user32.PrivateExtractIconsW.restype = wintypes.UINT
    user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(_IconInfo)]
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
        ctypes.POINTER(_BitmapInfoHeader), wintypes.UINT,
    ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    return user32, gdi32


def executable_icon(executable: Path) -> Image.Image | None:
    """The first icon of the executable at _EXTRACT_PIXELS, or None if it has none."""
    user32, gdi32 = _windows()
    icon, icon_id = wintypes.HICON(), wintypes.UINT()
    size = _EXTRACT_PIXELS
    count = user32.PrivateExtractIconsW(
        str(executable), 0, size, size, ctypes.byref(icon), ctypes.byref(icon_id), 1, 0
    )
    if count in (0, 0xFFFFFFFF) or not icon.value:
        return None
    info = _IconInfo()
    try:
        if not user32.GetIconInfo(icon, ctypes.byref(info)):
            return None
        if not info.hbmColor:
            return None  # A black and white icon: too old to be worth showing.
        colour = _pixels(user32, gdi32, info.hbmColor, size)
        image = Image.frombuffer("RGBA", (size, size), colour, "raw", "BGRA", 0, 1)
        if image.getchannel("A").getextrema() == (0, 0):
            # No alpha channel: the mask says which pixels are transparent (white).
            mask = Image.frombuffer(
                "RGBA", (size, size), _pixels(user32, gdi32, info.hbmMask, size),
                "raw", "BGRA", 0, 1,
            )
            image.putalpha(mask.convert("L").point(lambda value: 0 if value else 255))
        return image.copy()
    finally:
        for bitmap in (info.hbmColor, info.hbmMask):
            if bitmap:
                gdi32.DeleteObject(bitmap)
        user32.DestroyIcon(icon)


def _pixels(user32, gdi32, bitmap, size: int) -> bytes:
    header = _BitmapInfoHeader()
    header.biSize = ctypes.sizeof(_BitmapInfoHeader)
    header.biWidth, header.biHeight = size, -size  # Negative: rows from the top.
    header.biPlanes, header.biBitCount = 1, 32
    buffer = ctypes.create_string_buffer(size * size * 4)
    context = user32.GetDC(None)
    try:
        if not gdi32.GetDIBits(context, bitmap, 0, size, buffer, ctypes.byref(header), 0):
            raise OSError("GetDIBits failed")
    finally:
        user32.ReleaseDC(None, context)
    return buffer.raw


__all__ = [
    "ICONS_DIR_NAME",
    "ICON_PIXELS",
    "IconCollector",
    "choose_logo_file",
    "executable_icon",
    "extract_icon",
    "find_executable",
    "icon_file",
    "package_logo",
]
