# Windows Screen Time Tracker

A local-first screen time tracker for Windows 11 that measures active and idle time per application and keeps all data on your computer.

**Status: v0.1.1 — MVP. Foreground app and active/idle/passive tracking with SQLite storage and a daily CLI summary. Must be started manually until v0.3 (autostart).**

## Overview

The goal is a small, reliable personal tool that shows how a Windows computer is actually used, without a cloud account or an internet connection.

- Measure usage time per application.
- Separate active use from idle time.
- Record when user sessions start and end.
- Follow lock, unlock, sleep and wake events as accurately as Windows allows.
- Report past usage with charts and tables.
- Give the user control over what is collected and where it is stored.

## How it works

This section describes the target design. The [roadmap](#roadmap) shows which version delivers each part.

The application has two independent parts that share one SQLite database. The tracker runs in the background and writes data. The dashboard is opened on demand and reads it, so tracking continues while the dashboard is closed.

```mermaid
flowchart LR
    TS["Task Scheduler<br/>(at logon)"] --> T["Tracker"]
    FW["Foreground window<br/>→ PID → process name"] --> T
    LI["Last input time<br/>(GetLastInputInfo)"] --> T
    AU["Audio output level<br/>(Core Audio)"] --> T
    SE["Session and<br/>power events"] --> T
    T --> DB[("SQLite")]
    DB --> D["Streamlit dashboard<br/>(127.0.0.1)"]
```

- **Application tracking:** Once per second, the tracker finds the foreground window, gets its process ID and looks up the process name. For Microsoft Store (UWP) applications, it looks inside the shared frame window to find the real process.
- **Active/idle detection:** Active means recent keyboard or mouse input, or audio output from the foreground app (even if the system volume is muted). `GetLastInputInfo` returns the time of the last input, not its content. For audio, only the current output level of each application is read, and applications are matched by process name. After 60 seconds without either, the state becomes idle, and the active interval is closed at the moment of the last input or sound, whichever is later. Sound from background applications does not count. Idle time never counts as active application use.
- **Interval recording:** The current state is kept in memory. When the application or the active/idle state changes, the open interval is closed and a new one starts.
- **Storage and checkpoints:** Every interval is written to SQLite as soon as it starts, with the status `open`. Its end time is updated every 60 seconds, and the final values are written when it closes (`closed`). Times are stored in UTC.
- **After a crash:** At the next start, intervals that are still `open` are marked `estimated`. They keep the end time of their last checkpoint, because the real end is unknown. If the database cannot be written, the tracker logs the error and stops instead of running without recording.
- **Gaps:** If two checks are more than 5 seconds apart (or three check intervals, if that is longer), the time between them was not measured. The open interval is closed at the last successful check and the gap is recorded as passive (sleep, hibernation or a suspended tracker — not yet distinguished). Passive time never counts as active or idle.
- **Session and system events:** Logon, logoff, lock, unlock, sleep, wake and shutdown are recorded with their source and timestamp.
- **Autostart:** A per-user Task Scheduler task starts the tracker at logon. The dashboard does not start automatically.

## Privacy by design

| Collected | Never collected |
| --- | --- |
| Process names | Keystrokes or typed text |
| Time intervals | Screenshots or screen video |
| Active/idle state | URLs or window titles |
| Session and system events | File contents |
| | Audio content or media titles |

- Whether the foreground application plays sound is checked every second, but only the resulting active/idle state is stored.
- All data stays on your computer. The application sends nothing over the internet.
- The dashboard is limited to the local machine (`127.0.0.1`).
- Logs contain no sensitive content.
- No administrator rights are required.

Local storage is not encrypted. Other software running under your Windows account can read the files.

## Tech stack

| Technology | Purpose |
| --- | --- |
| Python 3.14 | Main language |
| pywin32 | Windows API, window and system notifications |
| psutil | Process information |
| pycaw, comtypes | Audio output level of applications (Windows Core Audio) |
| ctypes | Direct Windows API calls where needed |
| SQLite | Local database |
| SQLAlchemy 2.x | Database models and access |
| Streamlit | Dashboard |
| Plotly | Interactive charts |
| pandas | Reporting and data analysis |
| PyYAML | Configuration file |
| pytest | Automated tests |
| PowerShell | Autostart install and uninstall scripts |

## Roadmap

### v0.0 — Project skeleton (✅ done)

- Package structure, dependencies and virtual environment setup
- Validated configuration and file logging

### v0.1 — MVP (✅ done)

- Foreground application and active/idle tracking
- Interval recording in SQLite
- Simple daily summary

### v0.1.1 — Playback counts as active (✅ done)

- Audio output from the foreground application keeps the state active without input

### v0.2 — Sessions & power events (🔲 planned)

- Logon/logoff, lock/unlock and sleep/wake tracking
- Windows Event Log integration
- Handling of incomplete records after an unexpected shutdown

### v0.3 — Autostart & reliability (🔲 planned)

- Start at logon through Task Scheduler, without administrator rights
- Single-instance guard
- Error handling and log rotation (basic rotation is already in place)
- Install and uninstall scripts

### v1.0 — Dashboard & reporting (🔲 planned)

- Overview, per-application usage and active/idle breakdown
- Daily, weekly and monthly filters
- Timeline and session history
- CSV export

v1.0 is complete when:

- The tracker starts at logon and keeps running while the dashboard is closed.
- The foreground application is detected correctly, with active and idle time separated.
- Usage intervals, user sessions and basic system events are stored in the local database.
- The dashboard shows daily and longer-period reports.
- No sensitive content is collected and no data leaves the computer.

### v1.x — Advanced features (🔲 planned)

- Application categories and editable display names
- Daily and weekly goals, period comparison and trends
- Data retention settings, backup and restore
- Optional packaging as a Windows application

## Project structure

Modules without a working implementation yet are placeholders.

```text
windows-screen-time-tracker/
├── app/
│   ├── tracker/        # Tracking loop, foreground, idle, audio, session and system events
│   ├── database/       # Connection, models, repository, migrations
│   ├── analytics/      # Usage, session and report calculations
│   ├── dashboard/      # Streamlit components, charts and pages
│   └── utils/          # Configuration, logging, time helpers
├── scripts/            # PowerShell start and autostart scripts
├── tests/              # pytest tests
├── config.yaml         # Application settings
├── requirements.txt    # Runtime dependencies
├── requirements-dev.txt
└── run.py              # Entry point
```

## Getting started

Requires Windows 11 and Python 3.14. Run all commands in PowerShell from the project folder.

**Install**

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

If `py` is not available, use `python -m venv .venv`.

**Run**

```powershell
.venv\Scripts\python run.py
```

This tracks the foreground application and stores the intervals in the database until you press Ctrl+C. Run only one tracker at a time.

To see each interval on the console when it closes:

```powershell
.venv\Scripts\python run.py --verbose
```

Each line shows the process name, state (active, idle or passive), local start and end time, and duration. Passive lines show `-` instead of a process name. These lines are not written to the log file.

**Daily summary**

```powershell
.venv\Scripts\python run.py --summary
.venv\Scripts\python run.py --summary --date 2026-01-05
```

Without `--date`, the summary covers today. It works whether or not the tracker is running. Example with made-up values:

```text
Summary for 2026-01-05

Active   3 h 5 min
Idle     41 min
Passive  1 h 5 min

Active time by application
Code.exe    2 h 1 min
chrome.exe  58 min
System      5 min
Other       1 min

1 interval(s) estimated after an unexpected stop
```

- Days start at local midnight. An interval that crosses midnight is split between the two days.
- The application table contains active time only, never idle or passive time.
- "System" combines Windows shell processes, such as the lock screen, Start menu and search, with applications that could not be identified.
- "Other" combines applications with less than one minute of active time that day.
- The "System" and "Other" rows appear only when they reach one minute. Below that they are hidden, but their time still counts in the Active total.
- Because of hidden rows and rounding to whole minutes, the rows may not add up exactly to the Active total.
- A note appears when the day contains estimated intervals, or an open interval that is counted up to its last checkpoint.

**Probe**

To check the raw measurements, print the foreground process name, the time since the last input and whether that application has audio output (`audible`) every second:

```powershell
.venv\Scripts\python run.py --probe
```

`audible` is also `True` while the system volume is muted. The probe records nothing. Stop it with Ctrl+C.

**Test**

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## Configuration & data location

Settings are in `config.yaml`. All of them are required.

| Setting | Default | Meaning |
| --- | --- | --- |
| `tracker.poll_interval_seconds` | `1` | Time between checks |
| `tracker.idle_threshold_seconds` | `60` | Time without input or foreground audio before the state becomes idle |
| `tracker.checkpoint_interval_seconds` | `60` | Time between updates of the open interval in the database |
| `dashboard.host` | `127.0.0.1` | Dashboard address, loopback only |
| `paths.data_dir` | `%LOCALAPPDATA%\ScreenTimeTracker\data` | Database folder |
| `paths.log_dir` | `%LOCALAPPDATA%\ScreenTimeTracker\logs` | Log folder |

Paths must be absolute. Environment variables are expanded.

Data and logs are kept outside the project folder. Usage intervals are stored in `screen_time.db` in the database folder. While the database is in use, SQLite keeps two more files next to it, `screen_time.db-wal` and `screen_time.db-shm`. The log file rotates at about 1 MB and three old files are kept.

Stop the tracker before deleting anything. To delete only the recorded usage:

```powershell
Remove-Item "$env:LOCALAPPDATA\ScreenTimeTracker\data\screen_time.db*"
```

To delete everything stored in the default location, including logs:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\ScreenTimeTracker"
```

## Known limitations

These follow from the design of the current version.

- Reading without input for 60 seconds counts as idle, while shorter pauses count as active.
- A video that is muted in its own player (for example with the YouTube mute button) has no audio output, so watching it without input counts as idle. The same applies to more than 60 seconds of complete silence within a video.
- Audio is matched to the application, not to the visible content. Sound from another tab or window of the foreground application also counts as active, even if nobody is at the computer.
- A short sound from the foreground application, such as a notification, can split an idle period in two.
- Applications that play sound through a process with a different name, for example an embedded web view, are not recognized as playing.
- Microsoft Store (UWP) applications that are suspended or minimized may appear as `ApplicationFrameHost.exe` instead of their own name.
- After a crash, the time since the last checkpoint is lost (up to about a minute, or two if the state had just become idle). An estimated active interval can include up to 60 seconds without input or sound, because idle time is only recognized after the threshold.
- An interval that is stopped unexpectedly before its first checkpoint can remain as an estimated interval of 0 seconds.
- There is no protection against running two trackers yet. The second one marks the open interval of the first as estimated, and the first one then stops with an error.
- If the system clock is set back while the tracker is not running, new intervals can overlap older ones.
- Application usage cannot be reconstructed for periods when the tracker was not running.
- Windows may not report every event during a crash or power loss. Uncertain end times will be marked as such, not shown as exact.
- A user session start is not the same as the computer being switched on. Boot history is not inferred from it.
