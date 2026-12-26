# Screen Time Tracker – Dashboard Design (v1.1)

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

Validated with the dataviz palette validator (light on `#FFFFFF`, dark on
`#171B22`, all hard checks of adjacent pairs pass in this order; worst adjacent
CVD ΔE 11.8 light, 10.1 dark). Meeting took the token and colour of Media, which
v1.1 removed. Some non-adjacent pairs are close under `--pairs all`; legend and
table views carry identity. Colour follows the category, never
its rank: `charts.CATEGORY_COLORS` maps each name to its own token, so adding a
category changes no other colour. A test pins the mapping.

| # | Category | Token | Light | Dark |
|---|---|---|---|---|
| 1 | Development | `cat-0` | `#257de0` | `#338ced` |
| 2 | Browser | `cat-1` | `#f47230` | `#e76624` |
| 3 | AI (was "Chat and AI") | `cat-2` | `#00b894` | `#00a888` |
| 4 | Meeting (v1.1, token of the removed Media) | `cat-3` | `#f2a600` | `#d28e05` |
| 5 | Social media (v1.1) | `cat-social` | `#6a4ce2` | `#9887ef` |
| 6 | Music (v1.1) | `cat-music` | `#008a17` | `#0aac23` |
| 7 | Other | `cat-4` | `#ee7fac` | `#e24d8b` |
| – | System (context grey) | `cat-5` | `#8A919E` | `#7A8290` |

Light-mode contrast of several slots is below 3:1 (Social media: validator WARN), so
every category chart **must** have a legend and a table view.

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

Every text in the menu is IBM Plex Sans, like the page title (a rule on all
sidebar elements except icons); no Streamlit font remains. The brand name,
"Tracking" and the session title use the weight of the title (700) at a
smaller size.

1. **Brand**: icon (26px), "Screen Time Tracker" in both languages, below it
   "Local · Windows". The name stands on the line of the page title.
2. **Links**: Screen Time, Reports, System history. The active one has a
   background.
3. Hairline.
4. **Tracker state**: running → good-colour dot + "Tracking"; stopped → warning
   icon + "Stopped". Below it "Last record 23:31". Source: the same check as
   `--status`.
5. **Session** (v1.1), in the same style: a title in the weight of the page
   title, 13px, "Signed in" / "Oturum açık", or "Locked" / "Oturum kilitli"
   while the newest interval is an open locked one. Below it, muted:
   "Started 13:10 · 2h 58m" / "Başlangıç 13:10 · 2 sa 58 dk" (with the date if
   the session began on an earlier day). The value comes from
   `sessions.current_status`, the same history as System history. Nothing is
   shown while the start is unknown.
6. **Active today**: active time of today, without a strip. It always shows today,
   whatever date the page shows. "–" without a record.
7. At the bottom: EN|TR, theme button, "v1.1 · local data".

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
4. **Day only: "How the day went" state strip** (card): 00–24 h, blocks placed
   at their real time, hour labels 00/06/12/18/24, legend with totals per state.
   "Asleep or off" is passive time plus time in which the Event Log proves that
   the computer was off. Any other gap is "No record". Hours still to come stay
   empty and are not counted. See "State strips" below for how blocks are drawn.
5. **Day: "Active time by hour"** (card): stacked bars per hour by category,
   category legend above, y axis 0/15/30/45/60 min with hairline grid, 2px gap
   between stacked segments, only the top segment rounded.
   **Week: "Active and idle time this week"**: two bars per day (active, idle),
   hairline grid. The y axis ends at the lowest of 2, 4, 6, 8, 10, 12, 16 and
   24 h that fits the longest day. Days without a record have no bar and show
   "–" in the table.
6. **Categories** and **Most used** (two cards side by side, wrap on narrow
   screens). Titles name the scope ("Categories today" / "Categories this
   week"). Most used is a flat table: App (name + exe), Category (colour chip +
   name), Active. Each known site is a row of its own, sorted with the apps by
   time: site name, browser name below it ("Google Chrome"), the site's
   category. The browser's row keeps only the time without a known site:
   "Google Chrome", below it "chrome.exe · other sites", category Browser.
   Below them, one row "System" combines the system processes, and a last row
   "Other (N)" without a category combines apps and sites under 1 min. It is
   not the category Other.
   - v1.1.1: a 20 px icon (`<img alt="">`, decoration only) left of the name
     in every row, inside the row header, 10 px gap. Site rows: the Simple
     Icons SVG in its brand colour; in dark mode a brand colour below 3:1
     against the card takes the ink colour. Other rows: the PNG the tracker
     saved for the process (40 px, 2x). No icon: the first letter, 12px/600, ink
     on `track`, 5px radius, `aria-hidden`. The triangle of "Other (N)" takes
     the same 20 px, so all names line up. Icons are data URIs. A site's own
     file in `<data_dir>/site-icons` (`.svg`, then `.png`, ≤ 256 KB, regular file
     directly in the folder) wins over the Simple Icons file, in its own colours.
   - "Other (N)" is the only row that opens. It lists those apps and sites
     with name, detail, category and duration.
   - The table is one CSS grid with three columns (`minmax(0, 1fr) auto
     auto`) and ARIA table roles (table, row, columnheader, rowheader, cell).
     Every row and the `<details>` use `grid-template-columns: subgrid`; the
     content box of the disclosure (`::details-content`) is `display:
     contents`, so the rows inside it are items of the same subgrid and line
     up with the columns. Closed, they are hidden by `display: none`. A
     `<table>` cannot share its columns across a `<details>`. A browser test
     measures the cell edges closed and open, at 1400 and 600 px.
   - It opens with a native `<details>`/`<summary>`: no script, Enter or
     Space on the focused summary toggles it, and the browser reports the
     expanded state. A triangle rotates 90° when open (no motion with
     `prefers-reduced-motion`).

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

## State strips (v1.1)

Applies to "How the day went" and the System history strip. **Only the
drawing is simplified** (`activity.strip_blocks`); legend totals, tooltips'
durations and "Show as table" use the raw runs.

- Neighbouring runs with the same state are one block, so a gap appears only
  between different states.
- "No record" shorter than 2 min between two records joins the block before.
- A block that would be narrower than 3 px joins its longer neighbour. The
  server does not know the drawn width, so the sizes assume 800 px (the
  narrow end of the usual layouts).
- A joined block keeps the colour of the block that took it in, and its tooltip
  lists the states inside, longest first: "14:02–14:31 · Active 27m, Idle 2m".
- The legend names only the states drawn as at least one block, with their
  raw totals. States that only joined other blocks follow in one line below:
  "Short periods merged into blocks: Idle 6m, Locked <1m" / "Kısa dönemler
  bloklara katıldı: Boşta 6 dk, Kilitli <1 dk". Without such states, the line
  is not shown.
- "No record" is named only from 1 min.

## Old database

Until the tracker is restarted after an update, the database can still have
the previous schema (v2). The dashboard then reads it as it is (no sites) and
shows a banner "Restart the tracker for the new version" with the stop and
start commands, instead of an error page.

## Charts: interaction and accessibility (all charts)

- Every mark has a tooltip on hover **and** on keyboard focus.
- A **"Show as table" / "Show as chart"** toggle on every chart card.
- Visible focus ring (2px, ink colour) on every control; hover state on every
  button and nav link.
- Text never wears a series colour; colour chips sit beside text.
- Contrast: text ≥ 4.5:1; chart marks ≥ 3:1 or relieved by legend + table.
- Real buttons and links; icon-only buttons have an accessible label.
- Dark mode sets `color-scheme: dark`.
