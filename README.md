# Windows Screen Time Tracker

A local-first screen time tracker for Windows 11 that measures active and idle time per application and keeps all data on your computer.

**Status: v1.1 is complete. The tracker starts at sign-in, records active, idle and locked time per application together with sleep and shutdown events, recognizes a few well-known websites in browsers, and restarts after a crash. A local dashboard and CLI reports show the results.**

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
    EL["Windows Event Log<br/>(System)"] --> T
    T --> DB[("SQLite")]
    DB --> D["Streamlit dashboard<br/>(127.0.0.1)"]
```

- **Application tracking:** Once per second, the tracker finds the foreground window, gets its process ID and looks up the process name. For Microsoft Store (UWP) applications, it looks inside the shared frame window to find the real process.
- **Sites in browsers:** If the foreground window belongs to a browser (Chrome and Edge by default), its title is compared in memory with the patterns in `config/sites.yaml`. Only the name of a matching site, such as `YouTube`, is stored with the interval. The title itself is never stored, logged or shown. A change of site in the same browser starts a new interval, but it is not an app switch. See [Sites in browsers](#sites-in-browsers).
- **Active/idle detection:** Active means recent keyboard or mouse input, or audio output from the foreground app (even if the system volume is muted). `GetLastInputInfo` returns the time of the last input, not its content. For audio, only the current output level of each application is read, and applications are matched by process name. After 60 seconds without either, the state becomes idle, and the active interval is closed at the moment of the last input or sound, whichever is later. Sound from background applications does not count. Idle time never counts as active application use.
- **Interval recording:** The current state is kept in memory. When the application or the active/idle state changes, the open interval is closed and a new one starts.
- **Storage and checkpoints:** Every interval is written to SQLite as soon as it starts, with the status `open`. Its end time is updated every 60 seconds, and the final values are written when it closes (`closed`). Times are stored in UTC.
- **After a crash:** At the next start, intervals that are still `open` are marked `estimated`. They keep the end time of their last checkpoint, because the real end is unknown. If the database cannot be written, the tracker logs the error and stops instead of running without recording.
- **Gaps:** If two checks are more than 5 seconds apart (or three check intervals, if that is longer), the time between them was not measured. The open interval is closed at the last successful check and the gap is recorded as passive. This is the fallback for sleep without a notification and for a suspended tracker. Passive time never counts as active or idle.
- **Session and system events:** While the tracker runs, a hidden window receives Windows notifications for lock, unlock, sleep, wake, logoff and shutdown. Each one is stored with its source and the time it was received. If the notifications fail, the tracker logs the error and continues with the gap rule.
- **Locked:** Locking closes the open interval at once and starts a locked interval without a process name. Foreground application, input and sound are ignored until the unlock. Locked time never counts as active, idle or passive.
- **Sleep:** The open interval ends when Windows announces sleep, and the time until waking is passive. If the computer was locked before, it is locked again after waking until you unlock it.
- **Shutdown and logoff:** When Windows ends the session, or the console window of a manually started tracker is closed, the open interval is saved as `closed` and the tracker exits by itself.
- **Start in a locked session:** If the computer is already locked when the tracker starts, it starts with a locked interval. If Windows does not report the lock state, the tracker waits for the next lock event.
- **Event Log import:** The tracker only sees events while it runs. At each start it therefore imports computer starts and stops, sleep, wake-ups and your sign-ins and sign-outs from the Windows System log. It reads the last 30 days, or back to the last imported event if that is older. While it runs, it imports again every 15 minutes (`tracker.event_import_interval_minutes`), from one hour before the last successful import. This runs in its own thread, so the checks every second do not wait for it. Events that are already stored are skipped, even if two commands import at the same time. If an import fails, the error is logged and tracking continues; the next one tries again.
- **Computer runs, user sessions and tracking:** These are three different things. A run lasts from a computer start to its stop, a session from sign-in to sign-out, and the tracker can cover all or part of a session. Runs and sessions are calculated from the stored events when a report is printed. They have no table of their own.
- **Fast Startup:** With Fast Startup, "Shut down" signs you out and hibernates Windows instead of ending it completely. Reports show this as `power off (fast startup)`, not as sleep.
- **Autostart:** A per-user Task Scheduler task starts a small supervisor without a window when you sign in. The supervisor starts the tracker. The dashboard does not start automatically.
- **Restart after a crash:** If the tracker crashes or is killed, the supervisor starts it again after 5 seconds. The pause doubles with every further failure, up to 5 minutes. It does not restart a tracker that you stopped. Task Scheduler's own restart setting is not enough: in tests on Windows 11 it only reacted to a program that could not be started.
- **Single instance:** Only one tracker runs per Windows session. A second one writes a line to the log and exits with code 0. Reports and other commands are not affected.
- **Startup check:** Before tracking, the tracker and the supervisor check that they run in the project's `.venv` and that the required packages can be imported. If not, the reason is logged and they exit with code 1.

## Privacy by design

| Collected | Never collected |
| --- | --- |
| Process names | Keystrokes or typed text |
| Time intervals | Screenshots or screen video |
| Active/idle/locked state | URLs or window titles |
| Session and system events | File contents |
| Name of a known website in a browser (from `sites.yaml`) | Audio content or media titles |
| Icon of each application, as a picture file | Paths of executables |
| | Any site in an Incognito or InPrivate window |

- Browser window titles are read once per second to find a known site. They stay in memory for that comparison and are never written to the database, the log or the screen. If no site matches, nothing about the page is stored. A page you visit is therefore only known by a site name you or the defaults listed.
- In an Incognito or InPrivate window no site is stored. Such a window has the same title as a normal one, so it is recognized through Windows UI Automation by its "Incognito" button (see [limitations](#known-limitations)). If that check fails, the window counts as private.

- From the Windows Event Log, only these values are stored: event type, time, record number, provider with its event ID, and a fixed short text such as `restart` or `power off`. User names, account IDs (SIDs), the computer name and process paths in the log are not stored. Your own SID is compared in memory to leave out the sign-ins of other accounts.
- Only the System log is read, never the Security log.
- Whether the foreground application plays sound is checked every second, but only the resulting active/idle state is stored.
- The first time the tracker sees an application, it reads the path of its executable to take its icon, and saves only the picture. The path is not stored or logged.
- All data stays on your computer. The application sends nothing over the internet.
- The dashboard is limited to the local machine (`127.0.0.1`). It opens the database read-only, loads its font from the project folder, and Streamlit usage statistics are turned off.
- Logs contain no process names, window titles or typed text. The path of your Windows profile, which contains your user name, is written as `%USERPROFILE%`, also in error details.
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
| Streamlit | Dashboard, with charts in plain HTML and CSS |
| Plotly | Installed for later reports, not used yet |
| pandas | Reporting and data analysis |
| PyYAML | Configuration file |
| pytest | Automated tests |
| PowerShell | Autostart, start and stop scripts |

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

### v0.2 — Sessions & power events (✅ done)

- Live lock/unlock, sleep/wake, logoff and shutdown events
- User sessions and session report
- Windows Event Log integration
- Handling of incomplete records after an unexpected shutdown

### v0.3 — Autostart & reliability (✅ done)

- Start at logon through Task Scheduler, without administrator rights
- Restart after a crash
- Single-instance guard, `--stop` and `--status`
- Startup check, error logging without a console and log rotation
- Install, uninstall, start and stop scripts
- Exact dependency versions in `requirements-lock.txt`

### v1.0 — Dashboard & reporting (✅ done)

- Screen time page for a day or a week: active and idle time, day timeline, applications and categories
- Application categories and editable display names
- Desktop shortcut, English and Turkish, light and dark theme
- Reports for 7, 30 and 90 days
- System and session history

With v1.0:

- The tracker starts at logon and keeps running while the dashboard is closed.
- The foreground application is detected correctly, with active and idle time separated.
- Usage intervals, user sessions and basic system events are stored in the local database.
- The dashboard shows daily and longer-period reports.
- No sensitive content is collected and no data leaves the computer.

### v1.1 — Feedback from daily use (✅ done)

- Simpler state strips: same states joined, short gaps and very narrow blocks folded in (the totals stay exact); the legend names only the drawn states
- The current session in the menu
- Known websites in Chrome and Edge as rows of their own in the most used list
- "Other (N)" opens to list the apps and sites under one minute
- Event Log import every 15 minutes while the tracker runs
- New categories Meeting, Social media and Music; "Chat and AI" is now "AI"; Media was removed

### v1.1.1 — Icons (✅ done)

- Application and site icons in the list of most used applications
- The Gemini desktop app counts as AI

### v1.x — Advanced features (🔲 planned)

- CSV export
- Daily and weekly goals, period comparison and trends
- Data retention settings, backup and restore
- Optional packaging as a Windows application

## Project structure

Modules without a working implementation yet are placeholders. The design of the dashboard is described in [docs/DESIGN.md](docs/DESIGN.md).

```text
windows-screen-time-tracker/
├── app/
│   ├── tracker/        # Tracking loop, supervisor, foreground, browser sites, idle, audio, system events, Event Log
│   ├── database/       # Connection, models, repository, migrations
│   ├── analytics/      # Usage, activity, category, site, session and report calculations
│   ├── dashboard/      # Dashboard server, pages, charts, texts and font
│   └── utils/          # Configuration, logging, startup check, autostart status, time helpers
├── config/             # Default application categories, names and websites
├── docs/               # Dashboard design
├── scripts/            # PowerShell start, autostart and shortcut scripts
├── tests/              # pytest tests
├── .streamlit/         # Streamlit options of the dashboard
├── config.yaml         # Application settings
├── requirements.txt    # Runtime dependencies with minimum versions
├── requirements-lock.txt  # Exact tested versions, used for the installation
├── requirements-dev.txt
└── run.py              # Entry point
```

## Getting started

Requires Windows 11 and Python 3.14. Run all commands in PowerShell from the project folder.

### Installation

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-lock.txt
```

If `py` is not available, use `python -m venv .venv`. The folder must be named `.venv`.

`requirements-lock.txt` contains the exact versions that were tested, including pytest. `requirements.txt` lists only the direct dependencies with minimum versions.

### Autostart

Install the autostart task and start the tracker right away:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1 -StartNow
```

Without `-StartNow`, the tracker starts the next time you sign in. Administrator rights are not needed. `-ExecutionPolicy Bypass` applies only to this one command and does not change your system settings.

| Action | Command |
| --- | --- |
| Show the status | `.venv\Scripts\python run.py --status` |
| Stop until the next sign-in | `powershell -ExecutionPolicy Bypass -File scripts\stop_tracker.ps1` |
| Start again | `powershell -ExecutionPolicy Bypass -File scripts\start_tracker.ps1` |
| Update the task | Run `install_autostart.ps1` again |
| Remove | `powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1` |

- `--status` shows whether the tracker runs, the time of the last interval (without the application), and whether the task is installed and all files it needs exist.
- Stopping saves the open interval. `.venv\Scripts\python run.py --stop` does the same as the script and also stops a tracker that was started manually.
- Do not use "End" in Task Scheduler. It ends only the supervisor, and the tracker keeps running.
- Uninstalling stops the tracker and removes the task. Your data is kept, and the script shows where it is and how to delete it.
- If Python is updated or reinstalled, or if you move the project folder, run `install_autostart.ps1` again. The task stores the path of the project, and `.venv` stores the path of the Python installation from the time they were created. If the script reports that `.venv` does not work, delete the `.venv` folder, repeat the installation above and run the script again.
- The task runs without a time limit and also on battery power.

If the tracker does not run, look at `tracker.log` and `supervisor.log` in the [log folder](#configuration--data-location). Errors that occur before the configuration is read are always logged in the default folder.

### Dashboard

Create the desktop shortcut "Screen Time" once, then double-click it to open the dashboard in your default browser:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_dashboard_shortcut.ps1
```

| Action | Command |
| --- | --- |
| Open without the shortcut | `powershell -ExecutionPolicy Bypass -File scripts\start_dashboard.ps1` |
| Open with messages in the terminal | `.venv\Scripts\python run.py --dashboard` |
| Create the shortcut again, for example for a new icon | `powershell -ExecutionPolicy Bypass -File scripts\install_dashboard_shortcut.ps1` |
| Remove the shortcut | `powershell -ExecutionPolicy Bypass -File scripts\uninstall_dashboard_shortcut.ps1` |

The dashboard has three pages:

- **Screen Time** shows one day or one week (Monday to Sunday): active and idle time, the course of the day, categories and the most used applications.
- **Reports** shows the last 7, 30 or 90 days with the active time per day, the daily average and a comparison with the previous period.
- **System history** shows when the computer was on, your sessions, sleep and why the tracker stopped. These are the values of `--sessions` for one day.

Good to know:

- The dashboard runs at `http://127.0.0.1:8517`. Its server ends by itself about two minutes after the last tab is closed. Opening it again while it runs only opens a new tab. After an update of the code, the server also ends by itself within seconds: open the dashboard again.
- The page does not refresh by itself. Reload it (F5) for new data, which can be up to 15 seconds old. The running interval is counted up to its last checkpoint, so the newest minute may be missing.
- The date, the view and the range are part of the address, so a view can be bookmarked. Language and theme are remembered.
- "Asleep or off" is passive time, plus time in which the Event Log shows that the computer was off. "No record" is time that nothing is known about, for example because the tracker did not run.
- "App switches" counts changes between applications in active use. Windows shell processes and File Explorer are skipped, because they appear briefly while you switch.
- The daily average covers days with a record, but not today, because the day is not over. The change against the previous period is only shown if at least half of its days have a record.
- "Tracked" is the part of your signed-in time that the tracker covered, as in `--sessions`. Time before the first record ever does not count. `≤` means that the signed-in time is only known as a minimum.
- In the list of most used applications, each known site is a row of its own with its category, sorted with the applications by time. The browser's name is below the site's name. The browser's own row, for example "Google Chrome · chrome.exe · other sites", keeps only the time on pages without a known site, in the category Browser.
- Each row of that list has a 20 px icon left of its name: a site its own icon, every other row the icon of its application, also "Google Chrome · other sites". A row without an icon shows the first letter of its name on a grey square. See [Icons](#icons).
- "Other (N)", the last row, combines the applications and sites with less than one minute. It is the only row that opens: open it to see them with their category and time. In the charts they keep their own category. The category "Other" is for applications without a category.
- The menu shows "Signed in" (or "Locked" while the screen is locked) and below it when the session started and for how long, for example "Started 13:10 · 2h 58m", taken from the same history as the System history page. The lines are left out while the start is unknown. When the computer was started is on the System history page.
- The state strips are simplified for drawing: blocks with the same state are joined, a gap of less than 2 minutes between two records is drawn as part of the block before, and blocks too narrow to see are added to their longer neighbour. Point at such a block to see the states it contains. The legend names only the states that are drawn as at least one block, with their exact totals. States that were only folded into other blocks are named in one line below it, for example "Short periods merged into blocks: Idle 6m, Locked <1m". "Show as table" keeps the exact values.
- After an update, until the tracker is restarted, the dashboard reads the older database and shows a note with the restart commands.

**Categories and names**

The default categories are in `config/categories.yaml`. To change them, edit `categories.yaml` in the [data folder](#configuration--data-location), which is created when the dashboard starts for the first time. Your entries win over the defaults:

```yaml
categories:
  Development:
    - example.exe
names:
  example.exe: Example
```

The categories are fixed: Development, Browser, AI, Meeting, Social media, Music, Other and System. The old name "Chat and AI" is still accepted and means AI. By default, AI holds Claude, ChatGPT and Gemini, Meeting holds Slack, Microsoft Teams (new and classic) and Zoom, Social media holds WhatsApp, Telegram and Discord, and Music holds Spotify. Everything else is Other. The category Media of earlier versions was removed: its applications, such as VLC, Photos and Steam, are now Other, and a file that still uses it gets the warning for an unknown category. Categories are applied when the page is shown, so a change also applies to days recorded earlier. Reload the page after a change. If the file has an error, the page shows it and uses the defaults.

### Sites in browsers

The default sites are in `config/sites.yaml`: YouTube, X, LinkedIn, Instagram, Facebook, Reddit and TikTok (Social media), ChatGPT, Gemini and Claude (AI), the Spotify Web Player (Music) and Netflix (Other). Every other page stays "Browser" without a site. To add sites or change one, create `sites.yaml` in the [data folder](#configuration--data-location). A site there replaces the default one with the same name:

```yaml
sites:
  Wikipedia:
    category: Other
    titles: ["- Wikipedia"]
  YouTube:
    category: Music
    titles: ["- YouTube"]
```

- A title pattern that begins with a separator (`- | / • · – — :`), such as `- YouTube`, matches a page title that ends with it, and the page title `YouTube` alone. A pattern that ends with a separator, such as `Spotify -`, matches a page title that begins with it, and `Spotify` alone. Any other pattern matches only the whole page title. Case does not matter.
- The browser's name at the end of the window title and a count of unread items at the start, such as `(3) `, are removed first. For Edge, the profile name before its own name is skipped as well.
- The category must be one of the fixed categories.
- The tracker reads the file when it starts, so restart it after a change. The dashboard reads it for the categories of the sites. If the file has an error, the tracker logs it, the page shows it, and both use the defaults.
- Which browsers are checked is set in `config.yaml` (`tracker.browsers`).

If the dashboard does not open, look at `dashboard.log` in the log folder.

### Commands

**Run manually**

```powershell
.venv\Scripts\python run.py
```

This tracks the foreground application and stores the intervals in the database until you press Ctrl+C. If a tracker is already running, for example through autostart, the command ends without doing anything.

To see system events and closed intervals on the console (stop a tracker that runs in the background first):

```powershell
.venv\Scripts\python run.py --verbose
```

Each interval line shows the process name, state (active, idle, passive or locked), local start and end time, and duration. Passive and locked lines show `-` instead of a process name. Event lines start with `event` and show the event type, source and local time. These lines are not written to the log file.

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
Locked   12 min

Active time by application
Code.exe                  2 h 1 min
YouTube (chrome.exe)      31 min
chrome.exe (other sites)  27 min
System                    5 min
Other                     1 min

1 interval(s) estimated after an unexpected stop
```

- Days start at local midnight. An interval that crosses midnight is split between the two days.
- The application table contains active time only, never idle, passive or locked time.
- Each known site is a row of its own, with its browser in brackets. "(other sites)" is the rest of the browser's time.
- "System" combines Windows shell processes, such as the Start menu and search, with applications that could not be identified.
- Days recorded before v0.2 have no locked time. There, the lock screen counts as the application `LockApp.exe` under "System".
- "Other" combines applications with less than one minute of active time that day.
- The "System" and "Other" rows appear only when they reach one minute. Below that they are hidden, but their time still counts in the Active total.
- Because of hidden rows and rounding to whole minutes, the rows may not add up exactly to the Active total.
- A note appears when the day contains estimated intervals, or an open interval that is counted up to its last checkpoint.

**Sessions**

```powershell
.venv\Scripts\python run.py --sessions
.venv\Scripts\python run.py --sessions --date 2026-01-05
.venv\Scripts\python run.py --sessions --days 7
```

Without an option, the report covers today. `--days N` shows the last N days including today (at most 366). The command imports new events first, and it works whether or not the tracker is running. Example with made-up values:

```text
Sessions for 2026-01-05

Computer on
2026-01-04 18:30 - 00:20  fast startup, power off (fast startup)
           09:00 - 12:30  fast startup, restart
           12:31 - ?      full boot, unexpected shutdown, last sign of activity 15:10
           15:40 - now    full boot, still running

Signed in
2026-01-04 18:31 - 00:20
           09:01 - 12:30
           12:32 - ?      unexpected shutdown, last sign of activity 15:10
           15:41 - now

Sleep            1 time(s), 45 min
Locked           3 time(s), 20 min (only known while the tracker ran)
Tracker running  5 h 2 min of at least 7 h 45 min signed in (at most 65%)

Tracker stops
12:29  restart (recorded as close_request)
```

- `?` means that the time is unknown. After an unexpected shutdown, or if no stop was logged (`unknown end`), the last recorded activity is shown instead, and durations count up to it as "at least".
- "Locked" counts every lock. If the tracker starts on a locked screen, that counts as one lock too.
- "Tracker running" is the part of your signed-in time that the tracker covered, including sleep. Time before the first record ever does not count.
- "Tracker stops" lists stops caused by Windows and stops with an estimated end, not Ctrl+C. The reason comes from an Event Log entry between 10 seconds before and 60 seconds after the stop. The stored record is not changed. `unknown` means that nothing matches, for example because only the terminal was closed.

To import the events without a report:

```powershell
.venv\Scripts\python run.py --import-events
```

**Probe**

To check the raw measurements, print the foreground process name, the time since the last input and whether that application has audio output (`audible`) every second. System events are printed when they arrive:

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

Settings are in `config.yaml`. All of them are required, except the two marked optional.

| Setting | Default | Meaning |
| --- | --- | --- |
| `tracker.poll_interval_seconds` | `1` | Time between checks |
| `tracker.idle_threshold_seconds` | `60` | Time without input or foreground audio before the state becomes idle |
| `tracker.checkpoint_interval_seconds` | `60` | Time between updates of the open interval in the database |
| `tracker.event_import_interval_minutes` | `15` | Optional. Time between Event Log imports while the tracker runs |
| `tracker.browsers` | `chrome.exe`, `msedge.exe` | Optional. Browsers whose window title is compared with `sites.yaml` |
| `dashboard.host` | `127.0.0.1` | Dashboard address, loopback only |
| `paths.data_dir` | `%LOCALAPPDATA%\ScreenTimeTracker\data` | Database folder |
| `paths.log_dir` | `%LOCALAPPDATA%\ScreenTimeTracker\logs` | Log folder |

Paths must be absolute. Environment variables are expanded.

Data and logs are kept outside the project folder. Usage intervals (`usage_intervals`) and system events (`system_events`) are stored in `screen_time.db` in the database folder. While the database is in use, SQLite keeps two more files next to it, `screen_time.db-wal` and `screen_time.db-shm`. The dashboard keeps your categories in `categories.yaml` and its language and theme in `dashboard.json` in the same folder. Your own sites go into `sites.yaml` there. The tracker saves application icons as `<process name>.png` in the `icons` folder there; delete the folder to have them taken again. Your own site icons go into `site-icons` there (see [Icons](#icons)). The tracker writes `tracker.log`, the supervisor `supervisor.log` and the dashboard `dashboard.log`. Each rotates at about 1 MB, and three old files of each are kept.

The first start of v1.1, including `--summary`, adds the column `site` to the intervals. Older rows keep it empty. A backup named `screen_time.v2-backup.db` is created next to the database first; if that file already exists, the new backup gets the UTC time in its name. To go back to v1.0, stop the tracker, delete `screen_time.db`, `screen_time.db-wal` and `screen_time.db-shm`, and rename the backup to `screen_time.db`. Intervals recorded since the update are then lost.

The first start of v0.2, including `--summary`, updates an existing database to the new format. All records are kept, and a backup named `screen_time.db.v1-<UTC time>.bak` is created next to the database first. The backup is never deleted automatically. v0.1.1 cannot open an updated database. To go back, stop the tracker, delete `screen_time.db`, `screen_time.db-wal` and `screen_time.db-shm`, and rename the backup to `screen_time.db`.

Stop the tracker with `run.py --stop` before deleting anything. To delete only the recorded usage, including backups:

```powershell
Remove-Item "$env:LOCALAPPDATA\ScreenTimeTracker\data\screen_time.db*"
```

To delete everything stored in the default location, including logs:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\ScreenTimeTracker"
```

## Icons

- **Applications:** The first time the tracker sees a process name in a run, a background thread finds a running process with that name and takes its icon. A Microsoft Store (MSIX) application gets the logo from the `AppxManifest.xml` of its installed package, in the variant closest to 40 px without a background plate. Any other application gets the icon inside its executable. The icon is saved as a 40 × 40 px PNG with a transparent background in `icons` in the data folder, and shown at 20 px. An icon that exists is not taken again. A logo of one light or dark tone, such as the white logo of ChatGPT, gets a rounded plate of the other tone, so that it can be seen in both themes. Nothing is downloaded.
- **Sites:** The icons of YouTube, X, Instagram, Facebook, Reddit, TikTok, Gemini, Claude, Spotify and Netflix come from [Simple Icons](https://simpleicons.org) 16.41.0 and are part of the project (`app/dashboard/static/site-icons`). They are drawn in the brand colour that Simple Icons gives; in dark mode, a colour that is too dark to see (the black of X and TikTok) takes the text colour. LinkedIn and ChatGPT are not in Simple Icons and show a letter, as do your own sites.
- **Your own site icons:** Put a `.svg` or `.png` file into `site-icons` in the [data folder](#configuration--data-location), named after the site in lower case with spaces as hyphens. It wins over the icon of the project, and is shown after a reload (F5). For example, for LinkedIn:

  ```text
  %LOCALAPPDATA%\ScreenTimeTracker\site-icons\linkedin.png
  ```

  The file names of the default sites are `youtube`, `x`, `linkedin`, `instagram`, `facebook`, `reddit`, `tiktok`, `chatgpt`, `gemini`, `claude`, `netflix` and `spotify`; a site of your own called "My Wiki" is `my-wiki`. If both exist, the `.svg` is used. Only files directly in that folder are read: no sub folders, links or shortcuts, and at most 256 KB. A file that is too large or not a real PNG or SVG is ignored, and the row shows the usual icon or letter. Your SVG is shown as a picture in its own colours, so a script inside it cannot run; in dark mode, a black icon stays black.
- Simple Icons is released under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The logos are trademarks of their owners, and their use here does not mean that any owner endorses this project. Their brand guidelines apply.
- Icons are embedded in the page as data URIs, because Streamlit serves files only from the app folder. The page makes no request to another server.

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
- The first seconds after signing in are not recorded. In tests this took 28 to 32 seconds after a restart, 13 to 15 seconds after a Fast Startup and 2 to 9 seconds after signing out and in. Several test trackers started at the same time, so one tracker may be faster.
- Saving the last interval at sign-out, restart and shutdown was tested on one Windows 11 computer, with five or six attempts for each tested way of starting the tracker. If it fails, the interval is marked as estimated.
- If the supervisor itself is killed, the tracker keeps running but is not restarted after a crash until the next sign-in or start.
- The supervisor starts the Python interpreter directly instead of through `.venv\Scripts\pythonw.exe`, because a tracker behind that launcher was ended at shutdown before it could save. This relies on undocumented behavior of Python that its `multiprocessing` module also uses. A test checks it.
- If you move the project folder, autostart stops working until you run `install_autostart.ps1` again.
- The task name is the same for all Windows users, so only one user of a computer can install autostart.
- If the system clock is set back while the tracker is not running, new intervals can overlap older ones.
- Application usage cannot be reconstructed for periods when the tracker was not running.
- Locks are only known while the tracker runs. The System log does not contain them.
- The Event Log has a limited size, and Windows overwrites the oldest entries. Events that were overwritten or cleared before an import are missing.
- The imported events were checked on one Windows 11 computer with classic sleep (S3) and Fast Startup. Computers with Modern Standby may log sleep differently.
- Unexpected shutdowns (Kernel-Power 41, EventLog 6008) are handled as documented by Microsoft, but none has occurred on the test computer yet.
- The type of a full shutdown comes from Kernel-Power 109. The text of User32 1074 is only a fallback and is recognized in English and Turkish.
- If you sign out and the computer is shut down from the sign-in screen within a minute, a `close_request` is reported as that shutdown.
- Switching to another Windows user is recorded as an event, but its effect on the intervals has not been verified.
- A live shutdown event does not tell a shutdown from a restart. Only `--sessions` can, with the Event Log.
- During a shutdown, restart or logoff, Windows may close the terminal before it notifies the tracker. The event is then stored as `close_request` instead of `shutdown` or `logoff`. The last interval is saved either way, and `--sessions` shows the real reason if the Event Log contains it.
- The dashboard does not refresh by itself. In a test, an automatic refresh took the keyboard focus away from charts that changed.
- The dashboard server counts open browser connections. If the browser suspends a background tab for more than two minutes, the server may end. Open the dashboard again with the shortcut. This case has not been tested.
- The dashboard does not import Event Log entries. Shutdowns and sign-ins since the last tracker start or `--sessions` report can be missing.
- In dark mode, the page can be light for a moment while it loads.
- The look of the dashboard depends on internal names of Streamlit and must be checked after an update. `requirements-lock.txt` keeps the tested version.
- If you move the project folder, run `install_dashboard_shortcut.ps1` again.
- Windows may not report every event during a crash or power loss. Uncertain end times are marked as such, not shown as exact.
- Sites are recognized by the page title only. A page whose title happens to end like a known site is counted as that site, and a site page whose title does not (for example a ChatGPT chat whose tab shows only the chat name) counts as "other sites". The patterns of YouTube, X, LinkedIn, ChatGPT, Gemini and Claude were measured in Chrome on Windows 11, and Spotify's only while nothing played; the others follow the usual titles and are not verified. While the Spotify Web Player plays, its tab shows the song and the artist, so that time counts as "other sites". Edge was not tested.
- Incognito windows were recognized in Chrome with a Turkish interface ("Gizli mod" button). The English names "Incognito" and Edge's "InPrivate" are expected but not verified, and other interface languages are not recognized: there, sites in private windows can be stored. The check uses UI Automation, which takes about 30 to 60 ms per window and is repeated at most once a minute; it can make the browser turn on its accessibility support.
- A tab that is shown for less than a second may be missed, like an application. In a test, 17 of 19 tab changes were seen; the 2 missed ones were loading titles shown for under half a second.
- An icon is only taken while the application runs, so an application seen before v1.1.1 shows its letter until the tracker sees it again. Icons are not updated when an application changes its own; delete the file in `icons` to have it taken again. A process whose executable Windows does not reveal, such as some system processes, keeps its letter. Icons of Store applications whose logo is in a format other than PNG were not tested.
- Sites in a browser that is not in `tracker.browsers` are not recognized. Changing `sites.yaml` needs a tracker restart, and earlier intervals keep the site they were recorded with.
