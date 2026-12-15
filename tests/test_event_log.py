import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.database import repository
from app.database.connection import open_database
from app.database.models import system_events
from app.tracker import event_log
from app.tracker.event_log import LogRecord, import_events, map_event

NOW = datetime(2026, 1, 31, 12, 0, tzinfo=timezone.utc)
T = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
KERNEL_BOOT = "Microsoft-Windows-Kernel-Boot"
KERNEL_GENERAL = "Microsoft-Windows-Kernel-General"
KERNEL_POWER = "Microsoft-Windows-Kernel-Power"
TROUBLESHOOTER = "Microsoft-Windows-Power-Troubleshooter"
WINLOGON = "Microsoft-Windows-Winlogon"
MY_SID = "S-1-5-21-1-2-3-1001"
SLEEP = "2026-01-05T08:00:00.1234567Z"
WAKE = "2026-01-05T08:30:00.1234567Z"


def mapped(provider, event_id, **data):
    return map_event(LogRecord(provider, event_id, "7", T, data), MY_SID)


@pytest.mark.parametrize(
    ("provider", "event_id", "data", "event_type", "description"),
    [
        (KERNEL_BOOT, 27, {"BootType": "0"}, "os_start", "Kernel-Boot 27: full boot"),
        (KERNEL_BOOT, 27, {"BootType": "1"}, "os_start", "Kernel-Boot 27: fast startup"),
        (KERNEL_GENERAL, 13, {}, "os_stop", "Kernel-General 13"),
        (
            KERNEL_POWER,
            42,
            {"TargetState": "6"},
            "os_stop",
            "Kernel-Power 42: power off (fast startup)",
        ),
        (KERNEL_POWER, 42, {"TargetState": "4"}, "suspend", "Kernel-Power 42: sleep"),
        (KERNEL_POWER, 42, {"TargetState": "5"}, "suspend", "Kernel-Power 42: hibernate"),
        (
            KERNEL_POWER,
            109,
            {"ShutdownActionType": "4"},
            "shutdown_request",
            "Kernel-Power 109: power off",
        ),
        (
            KERNEL_POWER,
            109,
            {"ShutdownActionType": "5"},
            "shutdown_request",
            "Kernel-Power 109: restart",
        ),
        (KERNEL_POWER, 41, {}, "unexpected_stop", "Kernel-Power 41"),
        ("EventLog", 6008, {}, "unexpected_stop", "EventLog 6008"),
        (WINLOGON, 7001, {"UserSid": MY_SID}, "logon", "Winlogon 7001"),
        (WINLOGON, 7002, {"UserSid": MY_SID}, "logoff", "Winlogon 7002"),
    ],
)
def test_mapping(provider, event_id, data, event_type, description):
    entry = mapped(provider, event_id, **data)
    assert (entry.event_type, entry.description) == (event_type, description)
    assert (entry.time_utc, entry.raw_event_id) == (T, "7")


@pytest.mark.parametrize(
    ("text", "description"),
    [
        ("restart", "User32 1074: restart"),
        ("yeniden başlat", "User32 1074: restart"),
        ("power off", "User32 1074: power off"),
        ("Kapat", "User32 1074: power off"),
        (r"C:\Users\someone", "User32 1074"),  # Unknown text is never stored.
    ],
)
def test_shutdown_request_text(text, description):
    assert mapped("User32", 1074, param5=text).description == description


def test_wake_up_has_the_wake_time_and_not_the_time_of_the_record():
    entry = mapped(TROUBLESHOOTER, 1, TargetState="4", SleepTime=SLEEP, WakeTime=WAKE)
    assert entry.event_type == "resume"
    assert entry.time_utc == datetime(2026, 1, 5, 8, 30, 0, 123456, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("provider", "event_id", "data"),
    [
        (KERNEL_BOOT, 27, {"BootType": "2"}),  # Waking from hibernation is not a start.
        (KERNEL_BOOT, 27, {}),
        (KERNEL_POWER, 42, {"TargetState": "9"}),
        (KERNEL_POWER, 109, {"ShutdownActionType": "2"}),
        (KERNEL_POWER, 107, {}),
        ("Netwtw10", 7002, {}),  # The same ID from another provider.
        # Starting after a Fast Startup shutdown.
        (TROUBLESHOOTER, 1, {"TargetState": "6", "SleepTime": SLEEP, "WakeTime": WAKE}),
        (TROUBLESHOOTER, 1, {"TargetState": "4"}),
        # Written when sleep turns into hibernation. The computer did not wake up.
        (TROUBLESHOOTER, 1, {"TargetState": "5", "SleepTime": WAKE, "WakeTime": WAKE}),
        (WINLOGON, 7001, {"UserSid": "S-1-5-21-1-2-3-1002"}),  # Another account.
        (WINLOGON, 7002, {}),
    ],
)
def test_other_records_are_skipped(provider, event_id, data):
    assert mapped(provider, event_id, **data) is None


def xml(provider, event_id, record_id, time, data=""):
    return (
        '<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>'
        f'<Provider Name="{provider}"/><EventID Qualifiers="32768">{event_id}</EventID>'
        f'<TimeCreated SystemTime="{time:%Y-%m-%dT%H:%M:%S.%f}7Z"/>'
        f"<EventRecordID>{record_id}</EventRecordID><Computer>SECRET-PC</Computer>"
        f'<Security UserID="{MY_SID}"/></System><EventData>{data}</EventData></Event>'
    )


def named(**values):
    return "".join(f'<Data Name="{name}">{value}</Data>' for name, value in values.items())


REQUEST = named(
    param1=r"C:\secret\winlogon.exe (SECRET-PC)",
    param2="SECRET-PC",
    param5="restart",
    param7=r"SECRET-PC\secretuser",
)


class FakeLog(list):
    """The System log as XML. since holds the start of each query."""

    def __init__(self, events):
        super().__init__(events)
        self.since = []

    def query(self, since):
        self.since.append(since)
        return list(self)


@pytest.fixture
def log(monkeypatch):
    log = FakeLog(
        [
            xml("User32", 1074, 11, T, REQUEST),
            xml(WINLOGON, 7002, 12, T + timedelta(seconds=1), named(UserSid=MY_SID)),
            # A classic event has data without names.
            xml("EventLog", 6008, 13, T + timedelta(minutes=1), "<Data>09:00</Data><Data/>"),
            xml("Other", 1, 14, T),
        ]
    )
    monkeypatch.setattr(event_log, "_query_xml", log.query)
    monkeypatch.setattr(event_log, "_current_user_sid", lambda: MY_SID)
    monkeypatch.setattr(event_log, "utc_now", lambda: NOW)
    return log


@pytest.fixture
def open_db(tmp_path):
    """Open the same database as often as needed, as separate processes do."""
    databases = []

    def _open():
        databases.append(open_database(tmp_path))
        return databases[-1]

    yield _open
    for database in databases:
        database.dispose()


@pytest.fixture
def db(open_db):
    return open_db()


def rows(db):
    with db.connect() as connection:
        return connection.execute(select(system_events).order_by(system_events.c.id)).all()


def test_import_stores_only_safe_fields(db, log):
    assert import_events(db) == 3
    stored = [tuple(row[1:]) for row in rows(db)]
    assert stored == [
        ("shutdown_request", T, "eventlog", "User32 1074: restart", "11"),
        ("logoff", T + timedelta(seconds=1), "eventlog", "Winlogon 7002", "12"),
        ("unexpected_stop", T + timedelta(minutes=1), "eventlog", "EventLog 6008", "13"),
    ]
    assert "secret" not in str(stored).lower() and "S-1-5" not in str(stored)


def test_second_import_adds_only_new_events(db, log):
    import_events(db)
    assert import_events(db) == 0
    log.append(xml(KERNEL_GENERAL, 13, 15, T + timedelta(hours=1)))
    assert import_events(db) == 1
    assert len(rows(db)) == 4


def test_record_numbers_that_start_again_do_not_hide_new_events(db, log):
    import_events(db)
    log[:] = [xml(KERNEL_GENERAL, 13, 1, T + timedelta(hours=1))]
    assert import_events(db) == 1


def test_first_import_goes_back_30_days(db, log):
    import_events(db)
    assert log.since == [NOW - timedelta(days=30)]


def test_later_import_also_covers_a_longer_break(db, log):
    last = NOW - timedelta(days=45)
    with db.begin() as connection:
        repository.add_system_event(connection, "os_stop", last, "eventlog")
        repository.add_system_event(connection, "lock", NOW, "wts")
    import_events(db)
    assert log.since == [last]


def test_imports_through_two_connections_one_after_the_other(open_db, log):
    first, second = open_db(), open_db()
    assert [import_events(first), import_events(second)] == [3, 0]
    assert len(rows(first)) == 3


def test_overlapping_imports_skip_duplicates_without_an_error(open_db, log, monkeypatch):
    """Both have read the log and the database before either of them writes."""
    log.extend(xml(KERNEL_GENERAL, 13, 100 + i, T + timedelta(hours=i + 1)) for i in range(200))
    both_have_read = threading.Barrier(2, timeout=10)
    read_events = event_log.read_events

    def read_and_wait(since):
        entries = read_events(since)
        both_have_read.wait()
        return entries

    monkeypatch.setattr(event_log, "read_events", read_and_wait)
    results = []

    def run(db):
        try:
            results.append(import_events(db))
        except Exception as error:
            results.append(repr(error))

    databases = [open_db(), open_db()]
    threads = [threading.Thread(target=run, args=(db,)) for db in databases]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results, key=str) == [0, 203]
    assert len(rows(databases[0])) == 203


def test_import_waits_for_an_unfinished_write(open_db, log):
    """The other process has inserted the same event but not committed it yet."""
    writer, db = open_db(), open_db()
    results = []
    thread = threading.Thread(target=lambda: results.append(import_events(db)))
    with writer.connect() as connection:
        repository.add_system_event(connection, "logoff", T + timedelta(seconds=1), "eventlog")
        thread.start()
        thread.join(timeout=0.3)
        assert thread.is_alive()
        connection.commit()
    thread.join(timeout=10)
    assert results == [2]
    assert len(rows(db)) == 3


def test_failed_read_stores_nothing(db, monkeypatch):
    def fail(since):
        raise OSError("not available")

    monkeypatch.setattr(event_log, "_query_xml", fail)
    with pytest.raises(OSError):
        import_events(db)
    assert rows(db) == []


def test_real_log_can_be_read():
    """Reads the real System log. The number of events depends on the computer."""
    since = datetime.now(timezone.utc) - timedelta(days=1)
    for entry in event_log.read_events(since):
        assert entry.raw_event_id.isdigit()
        assert entry.time_utc.utcoffset() == timedelta(0)
