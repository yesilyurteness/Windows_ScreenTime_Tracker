import asyncio
import json
import shutil
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from app.dashboard import server
from app.dashboard.server import Connections, Result, SecurityHeaders, open_dashboard
from app.tracker import instance
from app.tracker.instance import Instance
from app.utils.config import LOOPBACK_HOSTS, Config

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture
def clock():
    return [100.0]


@pytest.fixture
def connections(clock):
    return Connections(lambda: clock[0])


@pytest.fixture
def config(tmp_path):
    return Config(1, 60, 60, "127.0.0.1", tmp_path / "data", tmp_path / "logs")


def test_server_ends_after_the_last_tab_is_closed(clock, connections):
    connections.opened()
    connections.opened()
    connections.closed()
    clock[0] += 10_000
    assert not connections.is_abandoned()
    connections.closed()
    clock[0] += server.GRACE_SECONDS - 1
    assert not connections.is_abandoned()
    clock[0] += 1
    assert connections.is_abandoned()


def test_reload_restarts_the_grace_period(clock, connections):
    connections.opened()
    connections.closed()
    clock[0] += server.GRACE_SECONDS - 1
    connections.opened()
    clock[0] += 5
    connections.closed()
    clock[0] += server.GRACE_SECONDS - 1
    assert not connections.is_abandoned()


def test_server_ends_if_no_browser_ever_connects(clock, connections):
    clock[0] += server.GRACE_SECONDS
    assert connections.is_abandoned()


def call(app, scope):
    sent = []

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, None, send))
    return sent


def test_websockets_are_counted_even_if_they_fail(connections):
    seen = []

    async def app(scope, receive, send):
        seen.append(connections.count)
        raise ConnectionError

    counter = server.CountConnections(app, connections)
    with pytest.raises(ConnectionError):
        call(counter, {"type": "websocket"})
    assert (seen, connections.count) == ([1], 0)
    with pytest.raises(ConnectionError):
        call(counter, {"type": "http"})
    assert seen == [1, 0]


def test_every_response_forbids_external_requests():
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"a", b"b")]})

    [message] = call(SecurityHeaders(app), {"type": "http"})
    headers = dict(message["headers"])
    assert headers[b"a"] == b"b"
    policy = headers[b"content-security-policy"].decode()
    assert policy.startswith("default-src 'self'")
    assert "http" not in policy and "*" not in policy


@pytest.fixture
def browser(monkeypatch):
    urls = []
    monkeypatch.setattr(server.webbrowser, "open", urls.append)
    return urls


def test_second_start_only_opens_the_browser(config, browser, monkeypatch):
    monkeypatch.setattr(server.Instance, "acquire", lambda name: None)
    monkeypatch.setattr(server, "is_healthy", lambda url: True)
    monkeypatch.setattr(server, "_serve", lambda *_: pytest.fail("second server"))
    assert open_dashboard(config) is Result.OPENED
    assert browser == [f"http://127.0.0.1:{server.PORT}/"]


def test_start_waits_for_a_server_that_is_just_ending(config, browser, monkeypatch):
    class Held:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    answers = iter([None, None, Held()])
    monkeypatch.setattr(server.Instance, "acquire", lambda name: next(answers))
    monkeypatch.setattr(server, "is_healthy", lambda url: False)
    monkeypatch.setattr(server.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(server, "_serve", lambda *_: Result.CLOSED)
    assert open_dashboard(config) is Result.CLOSED


def test_server_that_does_not_answer_is_a_failure(config, browser, monkeypatch):
    monkeypatch.setattr(server.Instance, "acquire", lambda name: None)
    monkeypatch.setattr(server, "is_healthy", lambda url: False)
    assert open_dashboard(config, timeout=0) is Result.FAILED
    assert browser == []


def test_dashboard_and_tracker_do_not_block_each_other():
    with Instance.acquire() as tracker:
        assert tracker
        with Instance.acquire(instance.DASHBOARD_MUTEX_NAME) as dashboard:
            assert dashboard


def test_nobody_listens_at_an_unused_port():
    assert not server.is_healthy("http://127.0.0.1:9/")


def test_streamlit_settings_are_local_and_private():
    options = tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert options["server"]["address"] in LOOPBACK_HOSTS
    assert options["server"]["headless"] is True
    assert options["browser"]["gatherUsageStats"] is False
    for face in options["theme"]["fontFaces"]:
        assert face["url"].startswith("app/static/")
        static = PROJECT / "app" / "dashboard" / "static"
        assert (static / Path(face["url"]).name).is_file()


REAL_SERVER = """
import asyncio, sys, webbrowser
from pathlib import Path
from app.dashboard import server
from app.tracker import instance
from app.utils.config import Config
webbrowser.open = lambda url: None
instance.DASHBOARD_MUTEX_NAME = sys.argv[1]
server.PORT = int(sys.argv[2])
server.GRACE_SECONDS = float(sys.argv[5])
server.END_TIMEOUT_SECONDS = 2
if sys.argv[4] == "hangs":
    asyncio.base_events.Server.wait_closed = lambda self: asyncio.Event().wait()
folder = Path(sys.argv[3])
config = Config(1, 60, 60, "127.0.0.1", folder / "data", folder / "logs")
from app.dashboard import data
data.load_config = lambda path: config  # A page never reads the real data folder.
print(server.open_dashboard(config))
"""


def start_real_server(project, folder, mutex, shutdown="normal", grace=2):
    """Returns the process once it answers."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    arguments = [mutex, str(port), str(folder), shutdown, str(grace)]
    process = subprocess.Popen(
        [sys.executable, "-c", REAL_SERVER, *arguments],
        cwd=project,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 30
    while not server.is_healthy(f"http://127.0.0.1:{port}/"):
        if time.monotonic() >= deadline or process.poll() is not None:
            process.kill()
            pytest.fail(process.communicate()[0].decode(errors="replace"))
        time.sleep(0.1)
    return process


@pytest.mark.parametrize("shutdown", ["normal", "hangs"])
def test_real_server_ends_without_a_tab(tmp_path, instance_names, shutdown):
    """If a closing tab resets its connection, asyncio can wait for it forever."""
    process = start_real_server(PROJECT, tmp_path, instance_names[2], shutdown)
    try:
        assert process.wait(30) == 0
    finally:
        process.kill()
        process.communicate()


def test_real_server_ends_when_the_code_changes(tmp_path, instance_names):
    """Streamlit reads main.py again for every page, but the modules it imports stay in memory.

    After an update, the new main.py then fails with the old modules, and the shortcut only
    opens another tab of that server. The next start must get a new one.
    """
    project = tmp_path / "project"
    ignored = shutil.ignore_patterns("__pycache__")
    shutil.copytree(PROJECT / "app", project / "app", ignore=ignored)
    shutil.copytree(PROJECT / ".streamlit", project / ".streamlit")
    process = start_real_server(project, tmp_path, instance_names[2], grace=1000)
    try:
        time.sleep(3)
        assert process.poll() is None
        layout = project / "app" / "dashboard" / "layout.py"
        layout.write_text(layout.read_text(encoding="utf-8") + "\nNEW = 1\n", encoding="utf-8")
        assert process.wait(15) == 0
    finally:
        process.kill()
        process.communicate()
    log = (tmp_path / "logs" / server.LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "The code has changed" in log


def test_code_state_sees_changed_new_and_removed_files(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_CODE_DIR", tmp_path)
    first = tmp_path / "a.py"
    first.write_text("1")
    states = [server._code_state()]
    (tmp_path / "b.py").write_text("1")
    states.append(server._code_state())
    first.write_text("12")
    states.append(server._code_state())
    first.unlink()
    states.append(server._code_state())
    assert all(before != after for before, after in zip(states, states[1:]))
    (tmp_path / "notes.txt").write_text("1")
    assert server._code_state() == states[-1]


PAGE_ERROR = """
import sys
from pathlib import Path
from app.dashboard import server
from app.utils.logger import setup_logging
setup_logging(Path(sys.argv[1]), file_name=server.LOG_FILE_NAME)
server._log_page_errors()
from streamlit.error_util import handle_uncaught_app_exception
try:
    raise KeyError("example")
except KeyError as error:
    handle_uncaught_app_exception(error)
"""


def test_errors_of_a_page_are_in_the_log(tmp_path):
    """Streamlit only writes them to the console, which the shortcut does not have."""
    subprocess.run([sys.executable, "-c", PAGE_ERROR, str(tmp_path)], cwd=PROJECT, check=True)
    log = (tmp_path / server.LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "Traceback" in log and "KeyError: 'example'" in log


CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
FONT_FILES = sorted(path.name for path in (PROJECT / "app/dashboard/static").glob("*.woff2"))


def test_font_files_and_their_licence_are_shipped():
    assert FONT_FILES == [
        "IBMPlexSans-Bold.woff2",
        "IBMPlexSans-Medium.woff2",
        "IBMPlexSans-Regular.woff2",
        "IBMPlexSans-SemiBold.woff2",
    ]
    licence = (PROJECT / "app/dashboard/static/OFL.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in licence.upper()


def free_port():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


class Browser:
    """Headless Chrome, driven through its DevTools protocol."""

    def __init__(self, socket):
        self._socket = socket
        self._last_id = 0
        self.events = []

    def send(self, method, **params):
        self._last_id += 1
        self._socket.send(json.dumps({"id": self._last_id, "method": method, "params": params}))
        while True:
            message = json.loads(self._socket.recv(timeout=60))
            if message.get("id") == self._last_id:
                return message.get("result", {})
            self.events.append(message)

    def wait(self, seconds):
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            try:
                self.events.append(json.loads(self._socket.recv(timeout=left)))
            except TimeoutError:
                break


def open_browser(folder):
    """Returns the process and a page target."""
    import urllib.request

    port = free_port()
    process = subprocess.Popen(
        [
            str(CHROME),
            "--headless=new",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={folder}",
            "--no-first-run",
            "--window-size=1400,900",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 30
    while True:
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{port}/json/new", method="PUT")
            with urllib.request.urlopen(request, timeout=2) as response:
                return process, json.load(response)["webSocketDebuggerUrl"]
        except OSError:
            if time.monotonic() >= deadline:
                process.kill()
                pytest.fail("Chrome does not answer")
            time.sleep(0.2)


@pytest.mark.skipif(not CHROME.is_file(), reason="Google Chrome is not installed")
def test_browser_loads_the_fonts_from_this_server_only(tmp_path, instance_names):
    """Checks real loading, not only the CSS value: a missing file falls back silently."""
    from websockets.sync.client import connect  # Installed with Streamlit.

    server_process = start_real_server(PROJECT, tmp_path, instance_names[2], grace=1000)
    origin = f"http://127.0.0.1:{server_process.args[4]}"  # The port argument.
    chrome, target = open_browser(tmp_path / "chrome")
    try:
        with connect(target, max_size=None) as socket:
            browser = Browser(socket)
            browser.send("Network.enable")
            browser.send("Network.setCacheDisabled", cacheDisabled=True)
            browser.send("Page.navigate", url=f"{origin}/")
            browser.wait(10)
            check = browser.send(
                "Runtime.evaluate",
                expression="document.fonts.ready.then(() => ["
                "document.fonts.check('16px \"IBM Plex Sans\"'),"
                "document.fonts.check('700 16px \"IBM Plex Sans\"')])",
                awaitPromise=True,
                returnByValue=True,
            )
    finally:
        chrome.kill()
        server_process.kill()
        server_process.communicate()
    assert check["result"]["value"] == [True, True]
    requests = {
        event["params"]["requestId"]: event["params"]["request"]["url"]
        for event in browser.events
        if event.get("method") == "Network.requestWillBeSent"
    }
    status = {
        requests.get(event["params"]["requestId"]): event["params"]["response"]["status"]
        for event in browser.events
        if event.get("method") == "Network.responseReceived"
    }
    for name in FONT_FILES:
        assert status.get(f"{origin}/app/static/{name}") == 200, name
    local = (f"{origin}/", "data:", "blob:")
    assert requests and all(url.startswith(local) for url in requests.values())


MEASURE_COLUMNS = """(() => {
  const grid = document.querySelector('.stt-apps');
  if (!grid) return null;
  const rows = [...grid.querySelectorAll('[role="row"], summary.stt-row')]
    .filter((row) => row.getBoundingClientRect().height > 0);
  return {
    open: grid.querySelector('details').open,
    roles: grid.getAttribute('role'),
    rows: rows.map((row) => [...row.children].map((cell) => {
      const box = cell.getBoundingClientRect();
      return [Math.round(box.left * 10) / 10, Math.round(box.right * 10) / 10];
    })),
    names: rows.map((row) => row.children[0].textContent.trim()),
    images: [...grid.querySelectorAll('img')].filter((image) => image.offsetParent)
      .map((image) => [image.src.slice(0, 22), image.complete, image.naturalWidth,
        Math.round(image.getBoundingClientRect().width)]),
    letters: grid.querySelectorAll('.stt-letter').length,
  };
})()"""


def seed_short_apps(folder):
    """Today: one long app and three below one minute, so that "Other (3)" opens."""
    from datetime import datetime, timedelta

    from app.database import repository
    from app.database.connection import open_database
    from app.tracker.intervals import Interval

    engine = open_database(folder / "data")
    start = datetime.now().astimezone().replace(hour=0, minute=5, second=0, microsecond=0)
    with engine.begin() as connection:
        for process, minutes in (("Code.exe", 30), ("a.exe", 0.5), ("b.exe", 0.4), ("c.exe", 0.3)):
            end = start + timedelta(minutes=minutes)
            repository.add_closed_interval(connection, Interval(process, "active", start, end))
            start = end
    engine.dispose()
    # Icons as the tracker saves them, for two of the four apps: the others show a letter.
    from PIL import Image

    (folder / "data" / "icons").mkdir()
    for process in ("Code.exe", "a.exe"):
        icon = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
        icon.paste((37, 125, 224, 255), (4, 4, 36, 36))
        icon.save(folder / "data" / "icons" / f"{process}.png")


@pytest.mark.skipif(not CHROME.is_file(), reason="Google Chrome is not installed")
def test_rows_inside_other_line_up_with_the_columns(tmp_path, instance_names):
    """Measured in a browser, closed and open, on a wide and a narrow screen."""
    from websockets.sync.client import connect  # Installed with Streamlit.

    seed_short_apps(tmp_path)
    server_process = start_real_server(PROJECT, tmp_path, instance_names[2], grace=1000)
    origin = f"http://127.0.0.1:{server_process.args[4]}"  # The port argument.
    chrome, target = open_browser(tmp_path / "chrome")
    measured = {}
    try:
        with connect(target, max_size=None) as socket:
            browser = Browser(socket)
            browser.send("Network.enable")
            for width in (1400, 600):
                browser.send(
                    "Emulation.setDeviceMetricsOverride",
                    width=width, height=1600, deviceScaleFactor=1, mobile=False,
                )
                browser.send("Page.navigate", url=f"{origin}/")
                browser.wait(8)
                for state in ("closed", "open"):
                    if state == "open":
                        browser.send(
                            "Runtime.evaluate",
                            expression="document.querySelector('.stt-apps summary').click()",
                        )
                        browser.wait(1)
                    result = browser.send(
                        "Runtime.evaluate", expression=MEASURE_COLUMNS, returnByValue=True
                    )
                    measured[width, state] = result["result"]["value"]
    finally:
        chrome.kill()
        server_process.kill()
        server_process.communicate()
    requests = [
        event["params"]["request"]["url"]
        for event in browser.events
        if event.get("method") == "Network.requestWillBeSent"
    ]
    assert requests and all(url.startswith((f"{origin}/", "data:", "blob:")) for url in requests)
    for (width, state), table in measured.items():
        assert table, (width, state)
        # Code.exe and, when open, a.exe show their icon, loaded from the page itself.
        icons = table["images"]
        assert len(icons) == (2 if state == "open" else 1), (width, state)
        assert all(icon == ["data:image/png;base64,", True, 40, 20] for icon in icons)
        assert table["letters"] >= 1  # "Other (3)" has none; b.exe and c.exe have letters.
        assert table["roles"] == "table"  # Streamlit keeps the roles.
        assert table["open"] == (state == "open")
        names = table["names"]
        assert names[0] == "App" and "Other (3)" in names
        inside = ["a.exe", "b.exe", "c.exe"]  # Each row reads name, then exe.
        shown = [any(row.endswith(exe) for row in names) for exe in inside]
        assert shown == [state == "open"] * 3, (width, state, names)
        first = table["rows"][0]
        assert len(first) == 3
        for row, name in zip(table["rows"], names):
            assert len(row) == 3, name
            for cell, column in zip(row, first):
                assert abs(cell[0] - column[0]) <= 0.5 and abs(cell[1] - column[1]) <= 0.5, (
                    width, state, name, row, first,
                )
