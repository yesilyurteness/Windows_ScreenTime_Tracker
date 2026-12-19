import asyncio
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
print(server.open_dashboard(Config(1, 60, 60, "127.0.0.1", folder / "data", folder / "logs")))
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
