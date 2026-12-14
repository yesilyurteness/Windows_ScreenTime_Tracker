# Windows Screen Time Tracker

A local-first screen time tracker for Windows 11 that measures active and idle time per application and keeps all data on your computer.

**Status: v0.0 — project skeleton. Tracking is not implemented yet.**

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
    SE["Session and<br/>power events"] --> T
    T --> DB[("SQLite")]
    DB --> D["Streamlit dashboard<br/>(127.0.0.1)"]
```

- **Application tracking:** Once per second, the tracker finds the foreground window, gets its process ID and looks up the process name. For Microsoft Store (UWP) applications, it looks inside the shared frame window to find the real process.
- **Active/idle detection:** `GetLastInputInfo` returns the time of the last keyboard or mouse input, not its content. After 60 seconds without input the state becomes idle, and the active interval is closed at the moment of the last input. Idle time never counts as active application use.
- **Interval recording:** The current state is kept in memory. When the application or the active/idle state changes, the open interval is closed and a new one starts. Periodic checkpoints limit data loss after a crash.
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

### v0.1 — MVP (🔲 planned)

- Foreground application and active/idle tracking
- Interval recording in SQLite
- Simple daily summary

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
│   ├── tracker/        # Tracking loop, foreground, idle, session and system events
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

This tracks the foreground application until you press Ctrl+C. Each closed interval is written to the console and the log file as one line: process name, state (active, idle or passive), local start and end time, and duration. Passive lines show `-` instead of a process name. Intervals are not stored in a database yet.

To check the raw measurements, print the foreground process name and the idle time every second:

```powershell
.venv\Scripts\python run.py --probe
```

The probe records nothing. Stop it with Ctrl+C.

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
| `tracker.idle_threshold_seconds` | `60` | Time without input before the state becomes idle |
| `dashboard.host` | `127.0.0.1` | Dashboard address, loopback only |
| `paths.data_dir` | `%LOCALAPPDATA%\ScreenTimeTracker\data` | Database folder |
| `paths.log_dir` | `%LOCALAPPDATA%\ScreenTimeTracker\logs` | Log folder |

Paths must be absolute. Environment variables are expanded.

Data and logs are kept outside the project folder. The log file rotates at about 1 MB and three old files are kept. To delete everything stored in the default location:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\ScreenTimeTracker"
```

## Known limitations

These follow from the design and will apply once tracking is available.

- Idle detection relies on keyboard and mouse input. Reading or watching a video without input for 60 seconds counts as idle, while shorter pauses count as active.
- Microsoft Store (UWP) applications that are suspended or minimized may appear as `ApplicationFrameHost.exe` instead of their own name.
- Application usage cannot be reconstructed for periods when the tracker was not running.
- Windows may not report every event during a crash or power loss. Uncertain end times will be marked as such, not shown as exact.
- A user session start is not the same as the computer being switched on. Boot history is not inferred from it.
