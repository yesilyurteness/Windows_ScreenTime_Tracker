"""Placeholder for the pages that are not available yet."""

import streamlit as st

from app.dashboard import components
from app.dashboard.data import Context
from app.dashboard.layout import problems, setting_controls, show, title

SESSIONS_COMMAND = r".venv\Scripts\python run.py --sessions"


def render(context: Context, title_key: str) -> None:
    locale = context.locale
    with st.container(key="header", horizontal=True, vertical_alignment="center"):
        title(context, title_key)
        with st.container(
            key="controls", horizontal=True, vertical_alignment="center", width="content"
        ):
            setting_controls(context)
    problems(context)
    show(
        context,
        components.empty_state(
            locale.text("soon_title"), locale.text("soon_body"), SESSIONS_COMMAND
        ),
    )
