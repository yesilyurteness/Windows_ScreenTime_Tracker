"""Imports start, stop, sleep and sign-in events from the Windows System event log.

This covers the time when the tracker was not running. No administrator rights are needed,
and the Security log is never read.

Events contain user names, account IDs, the computer name and process paths. Only the event
type, the time, the record number, the provider with its ID and a fixed short text are kept.

The meaning of each event was checked on Windows 11 with Fast Startup enabled, except for
the two unexpected stop events, which did not occur there:

- A shutdown with Fast Startup writes no Kernel-General 13. It is a Kernel-Power 42 with
  target state 6, and the next start is a Kernel-Boot 27 with boot type 1.
- Kernel-Power 107 has no usable wake time: it is stamped before the clock is corrected.
  Power-Troubleshooter 1 contains the real one.
- User32 1074 can be missing, and its text is in the display language. Kernel-Power 109
  gives the type of a full shutdown as a number.
"""

import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import win32api
import win32con
import win32evtlog
import win32security
from sqlalchemy import Engine

from app.database import repository
from app.tracker.system_monitor import (
    EVENTLOG,
    LOGOFF,
    LOGON,
    OS_START,
    OS_STOP,
    RESUME,
    SHUTDOWN_REQUEST,
    SUSPEND,
    UNEXPECTED_STOP,
)
from app.utils.time_utils import utc_now

MAX_DAYS = 30

_PREFIX = "Microsoft-Windows-"

# Event type of each (provider, ID) that needs no data.
_FIXED = {
    (_PREFIX + "Kernel-General", 13): OS_STOP,
    (_PREFIX + "Kernel-Power", 41): UNEXPECTED_STOP,
    ("EventLog", 6008): UNEXPECTED_STOP,
}
# The data field to look at, and the event type and text for each known value.
_BY_VALUE = {
    (_PREFIX + "Kernel-Boot", 27): (
        "BootType",
        {"0": (OS_START, "full boot"), "1": (OS_START, "fast startup")},
    ),
    (_PREFIX + "Kernel-Power", 42): (
        "TargetState",
        {
            "4": (SUSPEND, "sleep"),
            "5": (SUSPEND, "hibernate"),
            "6": (OS_STOP, "power off (fast startup)"),
        },
    ),
    (_PREFIX + "Kernel-Power", 109): (
        "ShutdownActionType",
        {"4": (SHUTDOWN_REQUEST, "power off"), "5": (SHUTDOWN_REQUEST, "restart")},
    ),
}
_SESSIONS = {
    (_PREFIX + "Winlogon", 7001): LOGON,
    (_PREFIX + "Winlogon", 7002): LOGOFF,
}
_WAKE = (_PREFIX + "Power-Troubleshooter", 1)
_REQUEST = ("User32", 1074)
# English and Turkish. Any other text is dropped, and the event is stored without it.
_REQUEST_TEXTS = {
    "restart": "restart",
    "yeniden başlat": "restart",
    "power off": "power off",
    "shutdown": "power off",
    "kapat": "power off",
}

_NAMESPACE = "{http://schemas.microsoft.com/win/2004/08/events/event}"
_BATCH_SIZE = 64


@dataclass(frozen=True)
class LogRecord:
    """A raw event. data can contain personal information and must not be stored."""

    provider: str
    event_id: int
    record_id: str
    time_utc: datetime
    data: dict[str, str]


@dataclass(frozen=True)
class LogEntry:
    """The part of an event that is stored."""

    event_type: str
    time_utc: datetime
    description: str
    raw_event_id: str


def import_events(engine: Engine, since_utc: datetime | None = None) -> int:
    """Store the events that are not in the database yet and return their number.

    Without since_utc, reads the last 30 days, or back to the last imported event if that is
    older. Continuing after the highest record number could miss events once the log was
    cleared. The tracker passes since_utc while it runs, to read only the recent events.
    Events that are already stored are skipped, even if another process adds them right now.
    """
    if since_utc is None:
        # Not in the writing transaction: one that begins with a read fails at once, instead
        # of waiting, if another process writes in between.
        with engine.connect() as connection:
            latest = repository.latest_event_time(connection, EVENTLOG)
        since = utc_now() - timedelta(days=MAX_DAYS)
        since_utc = min(since, latest) if latest else since
    entries = read_events(since_utc)
    with engine.begin() as connection:
        return sum(
            repository.add_system_event(
                connection,
                entry.event_type,
                entry.time_utc,
                EVENTLOG,
                entry.description,
                entry.raw_event_id,
            )
            for entry in entries
        )


def read_events(since_utc: datetime) -> list[LogEntry]:
    """Read the known events of this computer and of the current account."""
    user_sid = _current_user_sid()
    entries = [map_event(_parse(text), user_sid) for text in _query_xml(since_utc)]
    return [entry for entry in entries if entry]


def map_event(record: LogRecord, user_sid: str) -> LogEntry | None:
    """Translate an event. Returns None for one that is unknown or not relevant."""
    key = (record.provider, record.event_id)
    data = record.data
    time_utc, detail = record.time_utc, None
    if key in _FIXED:
        event_type = _FIXED[key]
    elif key in _BY_VALUE:
        field, values = _BY_VALUE[key]
        if data.get(field) not in values:
            return None
        event_type, detail = values[data[field]]
    elif key in _SESSIONS:
        if data.get("UserSid") != user_sid:
            return None
        event_type = _SESSIONS[key]
    elif key == _REQUEST:
        event_type = SHUTDOWN_REQUEST
        detail = _REQUEST_TEXTS.get(data.get("param5", "").strip().casefold())
    elif key == _WAKE:
        wake = data.get("WakeTime")
        # State 6 is a start after Fast Startup. Equal times mean that sleep turned into
        # hibernation, so the computer did not wake up.
        is_wake_up = data.get("TargetState") in ("4", "5") and wake != data.get("SleepTime")
        if not wake or not is_wake_up:
            return None
        event_type, time_utc = RESUME, _parse_time(wake)
    else:
        return None
    description = f"{record.provider.removeprefix(_PREFIX)} {record.event_id}"
    if detail:
        description += f": {detail}"
    return LogEntry(event_type, time_utc, description, record.record_id)


def _parse(text: str) -> LogRecord:
    event = ElementTree.fromstring(text)
    system = event.find(f"{_NAMESPACE}System")
    return LogRecord(
        provider=system.find(f"{_NAMESPACE}Provider").get("Name"),
        event_id=int(system.find(f"{_NAMESPACE}EventID").text),
        record_id=system.find(f"{_NAMESPACE}EventRecordID").text,
        time_utc=_parse_time(system.find(f"{_NAMESPACE}TimeCreated").get("SystemTime")),
        data={
            item.get("Name"): item.text or ""
            for item in event.iter(f"{_NAMESPACE}Data")
            if item.get("Name")
        },
    )


def _parse_time(text: str) -> datetime:
    """Windows writes seven decimals. Python drops the last one."""
    return datetime.fromisoformat(text).astimezone(timezone.utc)


def _query_xml(since_utc: datetime) -> list[str]:
    """Return the matching events as XML. Their message texts are never requested."""
    events = [*_FIXED, *_BY_VALUE, *_SESSIONS, _REQUEST, _WAKE]
    conditions = " or ".join(
        f"(Provider[@Name='{provider}'] and EventID={event_id})" for provider, event_id in events
    )
    since = f"{since_utc.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%S.%fZ}"
    query = win32evtlog.EvtQuery(
        "System",
        win32evtlog.EvtQueryChannelPath | win32evtlog.EvtQueryForwardDirection,
        f"*[System[({conditions}) and TimeCreated[@SystemTime>='{since}']]]",
    )
    found = []
    while batch := win32evtlog.EvtNext(query, _BATCH_SIZE):
        found += [win32evtlog.EvtRender(event, win32evtlog.EvtRenderEventXml) for event in batch]
    return found


def _current_user_sid() -> str:
    """Only compared in memory, to leave out other accounts. Never stored or logged."""
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    return win32security.ConvertSidToStringSid(sid)
