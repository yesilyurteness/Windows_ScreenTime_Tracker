"""Starts the dashboard, opens the browser and ends the server after the last tab is closed.

The server also ends when the code of the application changes, for example after an update.

The server listens on a loopback address only. There is at most one per Windows session: a
second start opens the browser and ends.
"""

import asyncio
import contextlib
import enum
import logging
import os
import signal
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path

from app.tracker import instance
from app.tracker.instance import Instance
from app.utils.config import Config
from app.utils.logger import setup_logging

LOG_FILE_NAME = "dashboard.log"
# Fixed, so that bookmarks stay valid. Not Streamlit's default, which other projects use.
PORT = 8517
# Long enough for a reload or a restarted browser. Streamlit keeps a lost session as long.
GRACE_SECONDS = 120
START_TIMEOUT_SECONDS = 30
END_TIMEOUT_SECONDS = 5

_MAIN_SCRIPT = Path(__file__).with_name("main.py")
_CODE_DIR = Path(__file__).parents[1]
_POLL_SECONDS = 0.2
_CHECK_SECONDS = 1
# Streamlit needs inline code and styles. Everything must come from this server.
_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
    "connect-src 'self' data: blob:; worker-src 'self' blob:; frame-ancestors 'none'"
)

logger = logging.getLogger(__name__)


class Result(enum.Enum):
    OPENED = enum.auto()  # A server was already running.
    CLOSED = enum.auto()  # This process was the server and has ended normally.
    FAILED = enum.auto()


class Connections:
    """Counts open browser tabs. Every tab keeps one websocket open."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._last_change = clock()
        self.count = 0

    def opened(self) -> None:
        self.count += 1

    def closed(self) -> None:
        self.count -= 1
        self._last_change = self._clock()

    def is_abandoned(self) -> bool:
        return self.count == 0 and self._clock() - self._last_change >= GRACE_SECONDS


class CountConnections:
    """ASGI middleware."""

    def __init__(self, app, connections: Connections) -> None:
        self._app = app
        self._connections = connections

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "websocket":
            await self._app(scope, receive, send)
            return
        self._connections.opened()
        try:
            await self._app(scope, receive, send)
        finally:
            self._connections.closed()


class SecurityHeaders:
    """ASGI middleware. The browser then refuses every request to another server."""

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        async def send_with_policy(message) -> None:
            if message["type"] == "http.response.start":
                policy = (b"content-security-policy", _POLICY.encode())
                message = {**message, "headers": [*message.get("headers", []), policy]}
            await send(message)

        await self._app(scope, receive, send_with_policy if scope["type"] == "http" else send)


def open_dashboard(config: Config, timeout: float = START_TIMEOUT_SECONDS) -> Result:
    """Open the running dashboard, or be the server until the last tab is closed."""
    url = f"http://{config.dashboard_host}:{PORT}/"
    deadline = time.monotonic() + timeout
    while True:
        held = Instance.acquire(instance.DASHBOARD_MUTEX_NAME)
        if held:
            with held:
                return _serve(config, url)
        if is_healthy(url):
            webbrowser.open(url)
            return Result.OPENED
        # The other server is still starting, or it is just ending.
        if time.monotonic() >= deadline:
            return Result.FAILED
        time.sleep(_POLL_SECONDS)


def is_healthy(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}_stcore/health", timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def _code_state() -> dict[Path, tuple[int, int]]:
    """Changes whenever a source file does. Empty while files are being replaced."""
    try:
        stats = {path: path.stat() for path in _CODE_DIR.rglob("*.py")}
    except OSError:
        return {}
    return {path: (stat.st_mtime_ns, stat.st_size) for path, stat in stats.items()}


def _log_page_errors() -> None:
    """Streamlit writes them only to the console, and the shortcut has none."""
    import streamlit.error_util  # Creates the logger and turns off its propagation.

    logging.getLogger(streamlit.error_util.__name__).propagate = True


def _serve(config: Config, url: str) -> Result:
    code = _code_state()
    # Only the server writes this log. Windows cannot rotate a file that two processes use.
    setup_logging(config.log_dir, file_name=LOG_FILE_NAME)
    # Imported late, because it takes more than a second and only the server needs it.
    import streamlit as st
    from starlette.middleware import Middleware

    from app.dashboard.data import create_category_file

    _log_page_errors()
    try:
        create_category_file(config.data_dir)
    except OSError as error:
        logger.warning("The category file cannot be created: %s", error.strerror)

    connections = Connections()

    @contextlib.asynccontextmanager
    async def lifespan(_):
        # The port is already taken at this point, so only this server can answer.
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
        watcher = asyncio.create_task(_end_when_unused(connections, code))
        logger.info("Dashboard started")
        yield
        watcher.cancel()
        logger.info("Dashboard ended")

    app = st.App(
        _MAIN_SCRIPT,
        lifespan=lifespan,
        middleware=[
            Middleware(SecurityHeaders),
            Middleware(CountConnections, connections=connections),
        ],
    )
    try:
        app.run(config={"server.address": config.dashboard_host, "server.port": PORT})
    except KeyboardInterrupt:  # Raised again by uvicorn after a normal end.
        pass
    except SystemExit as error:
        if error.code:
            logger.error("The server cannot start. Is port %s used by another program?", PORT)
            return Result.FAILED
    return Result.CLOSED


def _open_when_ready(url: str) -> None:
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if is_healthy(url):
            webbrowser.open(url)
            return
        time.sleep(_POLL_SECONDS)


async def _end_when_unused(
    connections: Connections, code: dict[Path, tuple[int, int]]
) -> None:
    """Also ends if the code is no longer the one that this process has loaded.

    Streamlit reads main.py again for every page, but imported modules stay in memory. New
    and old code together would fail, and every further start would only open another tab.
    """
    while not connections.is_abandoned():
        if _code_state() != code:
            logger.info("The code has changed. Open the dashboard again to use it")
            break
        await asyncio.sleep(_CHECK_SECONDS)
    else:
        logger.info("No open tab")
    threading.Thread(target=_end_by_force, daemon=True).start()
    signal.raise_signal(signal.SIGINT)  # uvicorn then ends as after Ctrl+C.


def _end_by_force() -> None:
    """Runs only if the normal end takes too long.

    If a closing tab resets its connection, asyncio on Windows can wait for that connection
    forever. The process would keep the mutex, and the shortcut would stop working. Nothing
    is lost, because the dashboard has no unsaved data.
    """
    time.sleep(END_TIMEOUT_SECONDS)
    logger.info("Dashboard ended without waiting for its connections")
    os._exit(0)
