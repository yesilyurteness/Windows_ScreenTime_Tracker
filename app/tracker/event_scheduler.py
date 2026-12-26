"""Imports new Windows events at a fixed interval while the tracker runs.

The import runs in its own thread with its own database engine, so the sampling loop never
waits for the event log. A failed import is logged and tried again at the next interval.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine

from app.database.connection import open_database
from app.tracker.event_log import import_events
from app.utils.time_utils import utc_now

# Read again from a little before the last import. Events already stored are skipped.
OVERLAP = timedelta(hours=1)
_JOIN_SECONDS = 10

logger = logging.getLogger(__name__)


class EventImportScheduler:
    def __init__(
        self,
        data_dir: Path,
        interval_seconds: float,
        importer: Callable[[Engine, datetime], int] | None = None,
        opener: Callable[[Path], Engine] = open_database,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._data_dir = data_dir
        self._interval = interval_seconds
        self._importer = importer or (lambda engine, since: import_events(engine, since))
        self._opener = opener
        self._clock = clock
        # The tracker has just imported everything up to its start.
        self._since = clock() - OVERLAP
        self._engine: Engine | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="event-import", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(_JOIN_SECONDS)

    def run_once(self) -> bool:
        """Import the events since the last successful import. Never raises."""
        started = self._clock()
        began = time.perf_counter()
        try:
            if self._engine is None:
                self._engine = self._opener(self._data_dir)
            count = self._importer(self._engine, self._since)
        except Exception as error:
            # Only the type: messages of the event log API can contain paths.
            logger.error("Periodic event import failed: %s", type(error).__name__)
            return False
        seconds = time.perf_counter() - began
        level = logging.INFO if count else logging.DEBUG
        logger.log(level, "%d new event(s) imported from the event log in %.2fs", count, seconds)
        self._since = started - OVERLAP
        return True

    def _run(self) -> None:
        try:
            while not self._stop.wait(self._interval):
                self.run_once()
        finally:
            if self._engine is not None:
                self._engine.dispose()
