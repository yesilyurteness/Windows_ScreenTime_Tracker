"""Streamlit parts shared by the pages: header controls, chart cards and problems."""

from collections.abc import Callable
from html import escape

import streamlit as st

from app.dashboard import components
from app.dashboard.data import Context, change_settings
from app.dashboard.settings import LANGUAGES

STATUS_COMMAND = r".venv\Scripts\python run.py --status"


def show(context: Context, html: str) -> None:
    """The document language cannot be changed, so every part names its own."""
    st.html(f'<div lang="{context.locale.language}">{html}</div>')


def title(context: Context, key: str) -> None:
    show(context, f"<h1>{escape(context.locale.text(key))}</h1>")


def setting_controls(context: Context) -> None:
    """Language and theme. They are the same on every page and apply to the whole app."""
    locale = context.locale
    st.session_state["language"] = context.settings.language
    st.segmented_control(
        locale.text("language"),
        LANGUAGES,
        format_func=str.upper,
        key="language",
        required=True,
        label_visibility="collapsed",
        on_change=lambda: change_settings(context, language=st.session_state["language"]),
    )
    other = "light" if context.settings.theme == "dark" else "dark"
    st.button(
        locale.text(f"to_{other}"),
        key="icon_theme",
        on_click=lambda: change_settings(context, theme=other),
    )


def problems(context: Context) -> None:
    locale = context.locale
    if context.settings_unsaved:
        show(context, components.banner(locale.text("settings_error"), ""))
    if context.category_problems:
        details = "\n".join(map(locale.problem, context.category_problems))
        show(context, components.banner(locale.text("categories_error"), details))


def empty(context: Context, key: str, is_current: bool) -> None:
    """Replaces the page if there is no record. is_current: the period contains today."""
    locale = context.locale
    guidance = locale.text("empty_current" if is_current else "empty_past")
    show(context, components.empty_state(locale.text(key), guidance, STATUS_COMMAND))


def hint(context: Context, key: str) -> str:
    return f'<p class="stt-note">{escape(context.locale.text(key))}</p>'


def chart_card(
    context: Context,
    name: str,
    heading: str,
    chart: Callable[[], str],
    table: Callable[[], str],
    note: str | None = None,
) -> None:
    """A card with a button that replaces the chart by a table with the same values."""
    locale = context.locale
    state = f"shows_table_{name}"
    as_table = st.session_state.get(state, False)

    def toggle() -> None:
        st.session_state[state] = not as_table

    with st.container(key=f"card_{name}"):
        with st.container(key=f"head_{name}", horizontal=True, vertical_alignment="center"):
            below = f'<div class="stt-note">{escape(note)}</div>' if note else ""
            show(context, f"<h2>{escape(heading)}</h2>{below}")
            st.button(
                locale.text("show_chart" if as_table else "show_table"),
                key=f"table_{name}",
                on_click=toggle,
            )
        show(context, table() if as_table else chart())
