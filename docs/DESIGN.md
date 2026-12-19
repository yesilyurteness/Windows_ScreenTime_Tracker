# Screen Time Tracker – Dashboard Design (v1.0)

This is the design spec for the Streamlit dashboard. The mockups in
`docs/design/mockups/` (local only, not in the repo) are the visual reference:
their `S` dictionaries hold the exact EN/TR copy, their `t` objects the exact
colors. Where this file and a mockup disagree, this file wins.

## Direction

A quiet, monochrome measurement panel. **Colour is used only for data.**
The signature element is the **"How the day went" state strip**: the computer's
day drawn like a machine-state chart on a production line (active, idle,
locked, asleep/off, no record).

- Audience: the owner (daily use) and portfolio readers (recruiters, industrial
  engineering / data science readers). Data must be readable at first glance.
- Mode: Operate. Scanability and consistency over decoration.

## Global behaviour

- Pages: **Screen Time** (Day/Week), **Reports** (7/30/90 days), **System history**.
- Default page: Screen Time, today.
- **Language EN/TR** and **light/dark theme**: two controls side by side at the
  bottom of the menu. One setting for the whole app; it applies to every page
  and is remembered between runs.
- Page, date, view (day/week) and range (7/30/90) are reflected in the URL
  (`st.query_params`) so a view can be reopened or bookmarked.
- The dashboard is **read-only** on the database.
- Dates, times, durations and percentages come from **one locale layer**
  (no hand-built strings in pages):
  - EN: `6h 12m`, `47m`, `9%`, `Sat 19 Dec`
  - TR: `6 sa 12 dk`, `47 dk`, `%9`, `19 Ara Cmt`
  - Hour axis: `00 04 08 12 16 20` in both languages.
- Sentence case everywhere. No ALL-CAPS labels, no eyebrow labels above headings.
- One line under the page header when sample data is shown; never in real use.

## Tokens

Font: **IBM Plex Sans** (400/500/600/700). `font-variant-numeric: tabular-nums`
on numbers that align (tables, axes, stat rows), not on the hero number.

| Token | Light | Dark |
|---|---|---|
| bg | `#F5F6F8` | `#101318` |
| sidebar | `#FAFBFC` | `#13171D` |
| card | `#FFFFFF` | `#171B22` |
| text / ink | `#151A22` | `#E8EBF0` |
| muted text | `#5A6170` | `#A3AAB6` |
| border | `#E2E5EA` | `#272C35` |
| track (control bg, bar track) | `#ECEEF2` | `#232832` |
| hover | `#EEF0F3` | `#222731` |
| selected segment / active nav | `#FFFFFF` / `#E7EAEE` | `#E8EBF0` / `#2B313D` |
| text of the selected segment | `#151A22` | `#151A22` |
| grid line | `#E7E9ED` | `#272C35` |
| axis / baseline | `#B9BEC7` | `#4A515D` |
| status good (icon only) | `#00873C` | `#53C556` |
| status warning (icon only) | `#B45309` | `#F0B429` |

Radii: cards 12px, stat tiles 10px, controls 7–8px, chart marks 2–4px.
Touch targets ≥ 44px. Spacing: page padding 28/32px, section gap 24px.

### Category palette (fixed order, validated)

Validated with the dataviz palette validator (light and dark, all hard checks
pass). Colour follows the category, never its rank.

| # | Category | Light | Dark |
|---|---|---|---|
| 1 | Development | `#257de0` | `#338ced` |
| 2 | Browser | `#f47230` | `#e76624` |
| 3 | Chat and AI | `#00b894` | `#00a888` |
| 4 | Media | `#f2a600` | `#d28e05` |
| 5 | Other | `#ee7fac` | `#e24d8b` |
| – | System (context grey) | `#8A919E` | `#7A8290` |

Light-mode contrast of slots 2–5 is below 3:1, so every category chart **must**
have a legend and a table view.

### State palette (validated)

| State | Light | Dark | Secondary encoding |
|---|---|---|---|
| Active | `#3A73C0` | `#6A9EE6` | – |
| Idle | `#7FA9E6` | `#3A6AAE` | – |
| Locked | `#E09A63` + stripes `#EDBB8F` | `#CC8850` + stripes `#A86E3F` | 135° stripes, 3px |
| Asleep or off | `#D3D7DD` | `#3A404B` | – |
| No record | transparent | transparent | 1px inset outline in axis colour |

"Blue = active" holds across the app: state strip, weekly chart and the Reports
trend all use the Active blue.

## Icon

- Hourglass "hourglass-high" from [Tabler Icons](https://tabler.io/icons) (MIT),
  white on `#3A73C0`, corner radius 22% of the size.
- `app/dashboard/static/icon.svg`: browser tab and brand in the menu.
- `app/dashboard/static/screen_time.ico`: desktop shortcut, 16 to 256 px. The
  small sizes have a larger hourglass with thicker lines. Drawn by
  `scripts/build_icon.py`; change it together with the SVG.

## Menu

The same on every page, 220px wide, from top to bottom:

1. **Brand**: icon (26px), "Screen Time Tracker" in both languages, below it
   "Local · Windows". The name stands on the line of the page title.
2. **Links**: Screen Time, Reports, System history. The active one has a
   background.
3. Hairline.
4. **Tracker state**: running → good-colour dot + "Tracking"; stopped → warning
   icon + "Stopped". Below it "Last record 23:31". Source: the same check as
   `--status`.
5. **Active today**: active time of today and a 6px strip with the same states
   as "How the day went", without gaps and texts (`aria-hidden`). It always
   shows today, whatever date the page shows. "–" without a record.
6. At the bottom: EN|TR, theme button, "v1.0 · local data".

The page header holds only the title and the controls of that page. While the
menu is closed, the page starts below the button that opens it.

## Category mapping

A user-editable mapping file (process name → category), case-insensitive.
Unknown processes → **Other**. System processes (`unknown`, `LockApp.exe`,
`SearchHost.exe`, `StartMenuExperienceHost.exe`, `ShellExperienceHost.exe`,
`ApplicationFrameHost.exe`) → **System**. Category totals count every app in
its own category, however short its use. The 1 min limit (`MIN_LISTED_SECONDS`)
applies only to the Most used table. The hourly chart, Categories and Most used
always have the same total.

## Page: Screen Time

Header row: page title, date navigation (previous / date label / next, next
disabled on today), then on the right: Day|Week.

1. **Stopped banner** (only when stopped): icon, "The tracker is not running",
   last record time, and the start command.
2. **Empty state** (no data for the day): clock icon, "Nothing recorded for this
   day", one sentence of guidance and the `--status` command. Replaces the
   rest of the page.
3. **Summary (no card, on the page background)**: label + hero number (56px)
   on the left; stat row on the right.
   - Day: Idle, Locked, App switches, Tracked % (tracked time ÷ signed-in
     time, both since the first record ever). An app switch is a change of the
     app between consecutive active intervals of a day. System processes and `explorer.exe` are skipped:
     Code → Start menu → Chrome is one switch.
   - Week: Daily average (days with a record, without today), Idle, App switches.
4. **Day only: "How the day went" state strip** (card): 00–24 h, one block per
   state run, placed at its real time, 2px gaps, hour labels 00/06/12/18/24,
   legend with totals per state. "Asleep or off" is passive time plus time in
   which the Event Log proves that the computer was off. Any other gap is
   "No record". Hours still to come stay empty and are not counted.
5. **Day: "Active time by hour"** (card): stacked bars per hour by category,
   category legend above, y axis 0/15/30/45/60 min with hairline grid, 2px gap
   between stacked segments, only the top segment rounded.
   **Week: "Active and idle time this week"**: two bars per day (active, idle),
   hairline grid. The y axis ends at the lowest of 2, 4, 6, 8, 10, 12, 16 and
   24 h that fits the longest day. Days without a record have no bar and show
   "–" in the table.
6. **Categories** and **Most used** (two cards side by side, wrap on narrow
   screens). Titles name the scope ("Categories today" / "Categories this
   week"). Most used is a table: App (name + exe), Category (colour chip +
   name), Active. Below the apps, one row "System" combines the system
   processes, and a last row "Other apps (N)" without a category combines apps
   under 1 min. It is not the category Other.

## Page: Reports

- Range control 7 / 30 / 90 days next to the title.
- Stat tiles: Total active (with change vs previous period, if at least half
  of its days have a record), Daily average (days with a record, without today),
  Tracked %, Busiest day, Idle share.
- **Active time per day**: one bar per day (Active blue). Y axis and days
  without a record as in the weekly chart. Solid average line in ink colour
  behind the bars. The legend names its value: "Average 6h 05m".
- **Last 7 days**: table – Day (weekday + date), a proportional bar, Active.

## Page: System history

- Date navigation.
- **Computer states through the day**: the state strip at 56px height with
  legend and totals.
- Stat tiles: Signed in, Sleep (count + duration), Locked (count + total; a tracker
  start on a locked screen counts as one),
  Tracked %.
- **Computer on** table: Period, Started by (full boot / fast startup),
  Ended by (power off / restart / still running).
- **Sessions** table: Period, Duration, Ended by.
- **Sleep and wake-up** table: Asleep from, Woke up, Duration.
- **Why the tracker stopped** table: When, Reason, Last record (good icon +
  "Closed cleanly" or warning icon + "1 interval estimated").
- All values are those of `run.py --sessions`.

## Charts: interaction and accessibility (all charts)

- Every mark has a tooltip on hover **and** on keyboard focus.
- A **"Show as table" / "Show as chart"** toggle on every chart card.
- Visible focus ring (2px, ink colour) on every control; hover state on every
  button and nav link.
- Text never wears a series colour; colour chips sit beside text.
- Contrast: text ≥ 4.5:1; chart marks ≥ 3:1 or relieved by legend + table.
- Real buttons and links; icon-only buttons have an accessible label.
- Dark mode sets `color-scheme: dark`.
