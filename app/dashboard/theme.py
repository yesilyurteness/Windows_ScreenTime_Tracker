"""Design tokens from docs/DESIGN.md and the only style sheet of the dashboard.

Streamlit cannot switch its own theme while it runs. Its light theme is therefore fixed in
.streamlit/config.toml, and the tokens are applied over it.
"""

from pathlib import Path
from urllib.parse import quote

# Also the icon of the browser tab. scripts/build_icon.py draws the one of the shortcut.
ICON_PATH = Path(__file__).parent / "static" / "icon.svg"

TOKENS = {
    "light": {
        "bg": "#F5F6F8",
        "sidebar": "#FAFBFC",
        "card": "#FFFFFF",
        "ink": "#151A22",
        "muted": "#5A6170",
        "border": "#E2E5EA",
        "track": "#ECEEF2",
        "hover": "#EEF0F3",
        "selected": "#FFFFFF",
        "selected-ink": "#151A22",
        "nav-active": "#E7EAEE",
        "grid": "#E7E9ED",
        "axis": "#B9BEC7",
        "good": "#00873C",
        "warning": "#B45309",
        # Categories, named in charts.CATEGORY_COLORS. Meeting, Social media and Music: v1.1.
        "cat-0": "#257de0",
        "cat-1": "#f47230",
        "cat-2": "#00b894",
        "cat-3": "#f2a600",
        "cat-4": "#ee7fac",
        "cat-5": "#8A919E",
        "cat-social": "#6a4ce2",
        "cat-music": "#008a17",
        "active": "#3A73C0",
        "idle": "#7FA9E6",
        "locked": "#E09A63",
        "locked-stripe": "#EDBB8F",
        "asleep": "#D3D7DD",
    },
    "dark": {
        "bg": "#101318",
        "sidebar": "#13171D",
        "card": "#171B22",
        "ink": "#E8EBF0",
        "muted": "#A3AAB6",
        "border": "#272C35",
        "track": "#232832",
        "hover": "#222731",
        "selected": "#E8EBF0",
        "selected-ink": "#151A22",
        "nav-active": "#2B313D",
        "grid": "#272C35",
        "axis": "#4A515D",
        "good": "#53C556",
        "warning": "#F0B429",
        "cat-0": "#338ced",
        "cat-1": "#e76624",
        "cat-2": "#00a888",
        "cat-3": "#d28e05",
        "cat-4": "#e24d8b",
        "cat-5": "#7A8290",
        "cat-social": "#9887ef",
        "cat-music": "#0aac23",
        "active": "#6A9EE6",
        "idle": "#3A6AAE",
        "locked": "#CC8850",
        "locked-stripe": "#A86E3F",
        "asleep": "#3A404B",
    },
}

# st.html removes SVG elements, and Streamlit downloads the icons of st.Page from Google.
# All icons are therefore masks in the style sheet.
_ICONS = {
    "clock": "<circle cx='12' cy='12' r='9'/><path d='M12 7v5l3 2'/>",
    "bars": "<path d='M4 20V10M10 20V4M16 20v-7M22 20H2'/>",
    "computer": "<rect x='3' y='4' width='18' height='12' rx='2'/><path d='M8 20h8M12 16v4'/>",
    "warning": "<path d='M12 3l10 18H2zM12 10v4M12 18h.01'/>",
    "check": "<path d='M5 12l4 4 10-10'/>",
    "moon": "<path d='M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z'/>",
    "sun": "<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.9 4.9l1.4 1.4"
    "M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'/>",
    "previous": "<path d='M15 5l-7 7 7 7'/>",
    "next": "<path d='M9 5l7 7-7 7'/>",
}
_NAV_ICONS = ("clock", "bars", "computer")  # In the order of the pages.

_CSS = """
.stApp, .stMain { background: var(--bg); color: var(--ink); }
.stApp, .stApp button, .stApp p { font-family: "IBM Plex Sans", system-ui, sans-serif; }
/* Streamlit sets its own font on many elements of the menu. Its icons are a font as well. */
[data-testid="stSidebar"] *:not(code, [data-testid="stIconMaterial"]) {
  font-family: "IBM Plex Sans", system-ui, sans-serif !important; }
.stMainBlockContainer { padding: 28px 32px 48px; max-width: none; }
.stMainBlockContainer > .stVerticalBlock { gap: 24px; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stDecoration"], [data-testid="stStatusWidget"] { display: none; }
/* Streamlit fades old content during a run, which would flicker at every click. */
[data-stale="true"] { opacity: 1 !important; }

.stApp h1, .stApp h2 { padding: 0; margin: 0; color: var(--ink); letter-spacing: normal; }
.stApp h1 { font-size: 28px; font-weight: 700; line-height: 1.3; }
.stApp h2 { font-size: 16px; font-weight: 600; line-height: 1.4; }
.stt-muted { color: var(--muted); font-size: 14px; }
.stApp .stt-note { margin: 0; color: var(--muted); font-size: 13px; }
.stt-num { font-variant-numeric: tabular-nums; }
.stApp code { font-size: 13px; color: var(--ink); background: var(--track); padding: 3px 8px;
  border-radius: 6px; }
.stt-icon { display: inline-block; flex: none; width: 20px; height: 20px;
  background: currentColor; }

/* Focus and hover */
.stMain:focus-visible { outline: 2px solid var(--ink); outline-offset: -2px; }
.stApp a:focus-visible, .stApp button:focus-visible, .stt-mark:focus-visible,
.stt-tall:focus-visible {
  outline: 2px solid var(--ink) !important; outline-offset: 2px; box-shadow: none !important; }
.stApp button:hover:enabled, [data-testid="stSidebarNavLink"]:hover {
  background: var(--hover) !important; }

/* The button that opens the closed menu lies over the top of the page. */
.stApp:has([data-testid="stExpandSidebarButton"]) .stMainBlockContainer { padding-top: 60px; }
/* Below this width the menu is closed at first. */
@media (max-width: 768px) { .stMainBlockContainer { padding: 60px 16px 48px; } }

/* Menu. Streamlit puts its links before all other content, so the wrappers are dissolved and
   the parts are ordered here: brand, links, state, and the settings at the bottom. */
[data-testid="stSidebar"] { background: var(--sidebar); border-right: 1px solid var(--border); }
[data-testid="stSidebarContent"] { position: relative; display: flex; flex-direction: column;
  scrollbar-gutter: auto; padding: 28px 12px 20px; background: var(--sidebar); color: var(--ink); }
[data-testid="stSidebarHeader"] { position: absolute; top: 0; right: 4px; height: 28px;
  min-height: 0; margin: 0; padding: 0; }
[data-testid="stSidebarUserContent"], [data-testid="stSidebarUserContent"] > div,
[data-testid="stSidebarUserContent"] > div > .stVerticalBlock,
[data-testid="stSidebarUserContent"] [data-testid="stLayoutWrapper"]:has(> [class*="st-key-menu_"])
  { display: contents; }
.st-key-menu_brand { order: 1; margin-bottom: 18px; }
[data-testid="stSidebarNav"] { order: 2; flex: none; padding: 0; }
[data-testid="stSidebarNavItems"] { max-height: none; padding: 0; margin: 0; }
.st-key-menu_state { order: 3; margin: 16px 0 24px; padding: 18px 8px 0;
  border-top: 1px solid var(--border); }
.st-key-menu_settings { order: 4; margin-top: auto; padding: 0 8px; gap: 10px; }
.st-key-settings { gap: 8px; flex-wrap: nowrap; justify-content: space-between; }
[class*="st-key-menu_"] { flex: none; width: 100%; }
[data-testid="stSidebarNavSeparator"] { display: none; }
[data-testid="stHeader"] button, [data-testid="stSidebarHeader"] button,
[data-testid="stHeader"] button *, [data-testid="stSidebarHeader"] button * {
  color: var(--ink) !important; }
/* The name stands on the line of the page title, which is centered in a row of 44px. */
.stt-brand { display: flex; align-items: flex-start; gap: 8px; min-height: 44px;
  padding: 9px 0 0 8px; }
.stt-logo { flex: none; width: 26px; height: 26px; background: @icon@; }
.stt-brand strong { display: block; font-size: 15px; line-height: 26px; font-weight: 700;
  white-space: nowrap; }
.stt-brand div > span { display: block; font-size: 12px; line-height: 16px; }
/* The weight of the page title, smaller. */
.stt-state strong { display: flex; align-items: center; gap: 8px; font-size: 14px;
  font-weight: 700; }
.stt-state > span, .stt-today > span, .stt-version { display: block; font-size: 13px;
  color: var(--muted); }
.stt-state > span { margin: 2px 0 0 18px; }
.stt-state strong:has(.stt-icon) + span { margin-left: 24px; }
.stt-state .stt-icon { width: 16px; height: 16px; background: var(--warning); }
.stt-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--good); }
.stt-session { margin-top: 12px; }
.stt-session strong { font-size: 13px; font-weight: 700; }
.stt-today { margin-top: 18px; }
.stt-today strong { display: block; font-size: 20px; line-height: 1.4; font-weight: 700; }
[data-testid="stSidebarNavLink"] { min-height: 44px; gap: 10px; padding: 0 8px;
  border-radius: 8px; background: transparent; }
[data-testid="stSidebarNavLink"] p { font-size: 15px; font-weight: 500; color: var(--muted); }
[data-testid="stSidebarNavLink"]::before { content: ""; flex: none; width: 18px; height: 18px;
  background: var(--muted); }
[data-testid="stSidebarNavLink"][aria-current="page"] { background: var(--nav-active); }
[data-testid="stSidebarNavLink"][aria-current="page"] p { color: var(--ink); font-weight: 600; }
[data-testid="stSidebarNavLink"][aria-current="page"]::before { background: var(--ink); }

/* Controls */
.stApp .stButton button { min-height: 44px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--card); color: var(--ink); }
.stApp .stButton button:disabled { opacity: 0.5; color: var(--muted); }
.stApp .stButton button p { font-size: 14px; font-weight: 500; }
.stApp [class*="st-key-icon_"] button { width: 44px; padding: 0; position: relative; }
/* The text of an icon button stays available to screen readers. */
[class*="st-key-icon_"] button > * { position: absolute; width: 1px; height: 1px;
  overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
[class*="st-key-icon_"] button::before { content: ""; width: 20px; height: 20px;
  background: currentColor; }
.stApp .stButtonGroup > [role="radiogroup"] { padding: 4px; gap: 0; border-radius: 10px;
  background: var(--track); flex-wrap: nowrap; }
.stApp .stButtonGroup button { min-height: 36px; min-width: 44px; border: 0; border-radius: 7px;
  background: transparent; color: var(--muted); }
.stApp .stButtonGroup button p { font-size: 14px; font-weight: 600; }
.stApp .stButtonGroup button[aria-checked="true"] { background: var(--selected) !important;
  color: var(--selected-ink); }
.st-key-header { gap: 12px 16px; min-height: 44px; }
.st-key-header > *, .st-key-settings > *, .st-key-date > * { flex: 0 0 auto; width: auto; }
.st-key-date { gap: 6px; }
.st-key-header > .st-key-view, .st-key-header > :has(> .st-key-view) { margin-left: auto; }
.stt-date { min-width: 170px; text-align: center; font-weight: 600; font-size: 15px; }

/* Messages */
.stt-banner { display: flex; gap: 12px; padding: 14px 18px; border: 1px solid var(--border);
  border-radius: 10px; background: var(--card); font-size: 14px; line-height: 1.7; }
.stt-banner .stt-icon { margin-top: 2px; background: var(--warning); }
.stt-banner strong { display: block; font-weight: 600; }
.stt-banner div > span { color: var(--muted); white-space: pre-wrap; }
.stt-empty { display: flex; flex-direction: column; align-items: center; gap: 10px;
  padding: 48px 24px; text-align: center; border: 1px solid var(--border); border-radius: 12px;
  background: var(--card); }
.stt-empty .stt-icon { width: 36px; height: 36px; background: var(--muted); }
.stApp .stt-empty h2 { font-size: 20px; }
.stApp .stt-empty p { margin: 0; max-width: 520px; font-size: 15px; line-height: 1.5;
  color: var(--muted); }

/* Summary */
.stt-summary { display: flex; flex-wrap: wrap; align-items: flex-end;
  justify-content: space-between; gap: 24px; }
.stt-hero span { display: block; font-size: 15px; color: var(--muted); margin-bottom: 4px; }
.stt-hero strong { font-size: 56px; line-height: 1; font-weight: 700; letter-spacing: -0.02em; }
.stApp .stt-summary dl { display: flex; flex-wrap: wrap; gap: 28px; margin: 0; padding: 0; }
.stt-summary dt { font-size: 13px; font-weight: 400; color: var(--muted); }
.stt-summary dd { margin: 2px 0 0; font-size: 20px; font-weight: 600; }

.stApp .stt-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px; margin: 0; padding: 0; }
.stt-tiles > div { padding: 16px 18px; border: 1px solid var(--border); border-radius: 10px;
  background: var(--card); }
.stt-tiles dt { font-size: 14px; font-weight: 400; color: var(--muted); }
.stt-tiles dd { margin: 4px 0 0; font-size: 24px; font-weight: 700; }
.stApp .stt-tiles .stt-note { margin-top: 4px; font-weight: 400; }

/* Cards */
[class*="st-key-card_"] { padding: 20px 24px; border: 1px solid var(--border);
  border-radius: 12px; background: var(--card); gap: 14px; }
[class*="st-key-head_"] { gap: 8px; }
[class*="st-key-head_"] > :first-child { flex: 1 1 200px; }
.stApp [class*="st-key-head_"] .stButton button { min-height: 36px; padding: 0 14px; }
[class*="st-key-pair"] { gap: 24px; }
[class*="st-key-pair"] > * { flex: 1 1 360px; min-width: 0; }
.stApp .stt-legend { display: flex; flex-wrap: wrap; gap: 6px 20px; margin: 8px 0;
  padding: 0; list-style: none; }
.stApp .stt-legend li { display: flex; align-items: center; gap: 8px; margin: 0; padding: 0;
  font-size: 14px; }
.stt-legend strong { font-weight: 600; }
.stt-chip { display: inline-block; flex: none; width: 12px; height: 12px; border-radius: 2px; }

/* Charts */
.stt-locked { background: repeating-linear-gradient(135deg, var(--locked) 0 3px,
  var(--locked-stripe) 3px 6px); }
.stt-none { box-shadow: inset 0 0 0 1px var(--axis); }
.stt-tip { display: none; position: absolute; z-index: 10; bottom: calc(100% + 6px); left: 50%;
  transform: translateX(-50%); width: max-content; max-width: 280px; padding: 6px 10px;
  border: 1px solid var(--border); border-radius: 8px; background: var(--card);
  color: var(--ink); font-size: 13px; line-height: 1.4; pointer-events: none;
  box-shadow: 0 2px 8px rgb(0 0 0 / 0.18); font-variant-numeric: tabular-nums; }
.stt-left .stt-tip { left: 0; transform: none; }
.stt-right .stt-tip { left: auto; right: 0; transform: none; }
.stt-mark:hover .stt-tip, .stt-mark:focus-visible .stt-tip { display: block; }
.stt-strip { position: relative; height: 44px; margin-top: 10px; }
.stt-strip .stt-mark { position: absolute; top: 0; height: 100%; min-width: 1px;
  border-radius: 2px; }
.st-key-card_states .stt-strip { height: 56px; }
.stt-hours { position: relative; height: 20px; margin-top: 6px; font-size: 13px;
  color: var(--muted); }
.stt-hours span { position: absolute; transform: translateX(-50%); }
.stt-hours span:first-child { transform: none; }
.stt-hours span:last-child { transform: translateX(-100%); }
.stt-plot { display: flex; gap: 8px; margin-top: 10px; }
.stt-axis { position: relative; flex: none; width: 40px; font-size: 12px; color: var(--muted); }
.stt-axis span { position: absolute; right: 0; transform: translateY(50%); white-space: nowrap; }
.stt-area { position: relative; flex: 1 1 auto; min-width: 0; }
.stt-grid { position: absolute; left: 0; right: 0; border-top: 1px solid var(--grid); }
.stt-grid:first-child { border-color: var(--axis); }
.stt-bars { position: relative; display: flex; height: 100%; gap: 4px; }
.stt-bars .stt-mark { position: relative; flex: 1 1 0; min-width: 0; display: flex;
  border-radius: 4px; }
.stt-bars .stt-mark:hover, .stt-bars .stt-mark:focus-visible { background: var(--hover); }
.stt-stack .stt-mark { flex-direction: column-reverse; gap: 2px; }
.stt-seg { display: block; flex: none; }
.stt-top { border-radius: 4px 4px 0 0; }
.stt-week .stt-mark { align-items: flex-end; justify-content: center; gap: 2px; }
.stt-labels { display: flex; gap: 4px; margin: 6px 0 0 48px; font-size: 12px;
  color: var(--muted); }
.stt-labels span { flex: 1 1 0; min-width: 0; white-space: nowrap; }
.stt-labels.stt-week { font-size: 13px; text-align: center; }
.stt-week { gap: 12px; }
.stt-trend .stt-mark { align-items: flex-end; justify-content: center; }
.stt-trend .stt-seg { width: 100%; max-width: 28px; }
.stt-trend-7 { gap: 16px; }
.stt-trend-90 { gap: 2px; }
.stt-labels.stt-trend { justify-content: space-between; font-size: 13px; }
.stt-labels.stt-trend span { flex: none; }
.stt-average { position: absolute; left: 0; right: 0; transform: translateY(50%);
  border-top: 2px solid var(--ink); }
.stt-line { width: 18px; height: 2px; border-radius: 0; background: var(--ink); }
.stt-share { margin-bottom: 14px; font-size: 15px; }
.stt-share > div:first-child { display: flex; justify-content: space-between;
  margin-bottom: 6px; }
.stt-share strong { font-weight: 600; }
.stt-name { display: inline-flex; align-items: center; gap: 8px; }
.stt-bar { height: 6px; border-radius: 3px; background: var(--track); overflow: hidden; }
.stt-bar div { height: 100%; border-radius: 3px; }

/* Tables */
.stt-scroll { overflow-x: auto; }
.stApp .stt-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 14px;
  margin: 0; color: var(--ink); }
.stApp .stt-table th, .stApp .stt-table td { padding: 8px 12px; text-align: left; border: 0;
  border-bottom: 1px solid var(--border); color: var(--ink); font-weight: 400; }
.stApp .stt-table thead th { font-weight: 600; color: var(--muted); }
.stApp .stt-table tbody th { font-weight: 500; }
.stApp .stt-table tbody tr:last-child > * { border-bottom: 0; }
.stApp .stt-table .stt-value { text-align: right; font-variant-numeric: tabular-nums; }
.stApp .stt-table tbody .stt-value { font-weight: 600; }
.stt-tall { max-height: 360px; overflow: auto; }
.stt-recent th:first-child { width: 22%; }
.stt-recent th:last-child { width: 18%; }
.stt-recent .stt-bar { height: 8px; border-radius: 4px; }
.stt-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip-path: inset(50%); white-space: nowrap; }
.stt-table .stt-icon { width: 16px; height: 16px; }
.stt-table .stt-check { background: var(--good); }
.stt-table .stt-warning { background: var(--warning); }
.stt-table small { display: block; font-size: 13px; font-weight: 400; color: var(--muted); }
/* Most used: one grid. Every row, the disclosure and its content take the same three
   columns (subgrid), so the rows inside "Other (N)" line up with the others. */
.stApp .stt-apps { display: grid; grid-template-columns: minmax(0, 1fr) auto auto;
  font-size: 14px; color: var(--ink); }
.stt-apps .stt-row, .stt-more { display: grid; grid-column: 1 / -1;
  grid-template-columns: subgrid; }
/* The box that holds the content of the disclosure takes no columns of its own: its rows
   are items of the disclosure's subgrid. Closed, they are hidden here. */
.stt-more::details-content { display: contents; }
.stt-more:not([open]) > .stt-sub { display: none; }
.stt-apps .stt-row { align-items: center; border-bottom: 1px solid var(--border); }
.stt-apps .stt-row > * { padding: 8px 12px; overflow-wrap: anywhere; }
/* The icon stands left of the name and its detail. */
.stt-apps [role="rowheader"] { display: flex; align-items: center; gap: 10px; }
.stt-app-icon { flex: none; width: 20px; height: 20px; }
.stt-letter { display: inline-flex; align-items: center; justify-content: center;
  border-radius: 5px; background: var(--track); color: var(--ink); font-size: 12px;
  font-weight: 600; line-height: 1; }
.stt-apps .stt-head > * { font-weight: 600; color: var(--muted); }
.stt-apps [role="rowheader"] { font-weight: 500; }
.stt-apps .stt-value { text-align: right; font-variant-numeric: tabular-nums; }
.stt-apps .stt-row:not(.stt-head) .stt-value { font-weight: 600; }
.stt-apps small { display: block; font-size: 13px; font-weight: 400; color: var(--muted); }
.stt-apps > .stt-row:last-child, .stt-more:last-child:not([open]) summary,
.stt-more:last-child .stt-row:last-child { border-bottom: 0; }
.stt-apps .stt-sub [role="rowheader"] { padding-left: 31px; font-weight: 400; }
/* Rows that open: a native disclosure, so the keyboard and screen readers need no script. */
.stt-more summary { min-height: 24px; cursor: pointer; list-style: none; }
.stt-more summary::-webkit-details-marker { display: none; }
.stt-more summary > :first-child { display: flex; align-items: center; gap: 10px;
  font-weight: 500; }
/* The triangle takes the place of an icon (20 px), so that the name lines up. */
.stt-more summary > :first-child::before { content: ""; flex: none; width: 0; height: 0;
  margin: 0 6.5px;
  border-style: solid; border-width: 5px 0 5px 7px;
  border-color: transparent transparent transparent currentColor; transition: transform 0.15s; }
.stt-more[open] summary > :first-child::before { transform: rotate(90deg); }
.stt-more summary:focus-visible { outline: 2px solid var(--ink); outline-offset: -2px; }
.stt-more summary:hover { background: var(--hover); }
@media (prefers-reduced-motion: reduce) {
  .stt-more summary > :first-child::before { transition: none; } }
"""


def css(theme: str) -> str:
    tokens = " ".join(f"--{name}: {value};" for name, value in TOKENS[theme].items())
    nav = '[data-testid="stSidebarNavItems"] li:nth-child({}) a::before'
    icons = {f".stt-{name}": name for name in ("check", "clock", "warning")}
    icons |= {nav.format(place): name for place, name in enumerate(_NAV_ICONS, start=1)}
    icons |= {
        ".st-key-icon_previous button::before": "previous",
        ".st-key-icon_next button::before": "next",
        ".st-key-icon_theme button::before": "sun" if theme == "dark" else "moon",
    }
    masks = "\n".join(f"{target} {{ mask: {_mask(name)}; }}" for target, name in icons.items())
    root = f":root, .stApp {{ {tokens} color-scheme: {theme} !important; }}"
    icon = f'url("data:image/svg+xml,{quote(ICON_PATH.read_text(encoding="utf-8"))}")'
    return f"{root}\n{_CSS.replace('@icon@', icon)}\n{masks}"


def _mask(name: str) -> str:
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' "
        f"stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>{_ICONS[name]}</svg>"
    )
    return f'url("data:image/svg+xml,{quote(svg)}") center / contain no-repeat'
