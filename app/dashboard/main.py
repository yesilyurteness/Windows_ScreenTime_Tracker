"""The script that Streamlit runs for every page. Started by app/dashboard/server.py."""

from pathlib import Path

import streamlit as st

from app.dashboard import components, data, theme
from app.dashboard.layout import show
from app.dashboard.pages import coming_soon, screen_time
from app.dashboard.settings import Settings
from app.utils.config import ConfigError

FAVICON = Path(__file__).parent / "static" / "favicon.svg"
_LAST_PAGE = "last_page"


def main() -> None:
    try:
        context = data.load_context()
    except ConfigError as error:
        st.set_page_config(page_title="Screen Time", page_icon=str(FAVICON))
        st.html(f"<style>{theme.css(Settings.theme)}</style>")
        st.html(components.banner("The configuration cannot be read", str(error)))
        return

    locale = context.locale
    st.set_page_config(page_title=locale.text("brand"), page_icon=str(FAVICON), layout="wide")
    st.html(f"<style>{theme.css(context.settings.theme)}</style>")

    def show_screen_time() -> None:
        screen_time.render(context, opened)

    def show_reports() -> None:
        coming_soon.render(context, "nav_reports")

    def show_system_history() -> None:
        coming_soon.render(context, "nav_system")

    # No icons here: Streamlit would download them from Google. The style sheet adds them.
    pages = [
        st.Page(
            show_screen_time,
            title=locale.text("nav_screen"),
            url_path="screen-time",
            default=True,
        ),
        st.Page(show_reports, title=locale.text("nav_reports"), url_path="reports"),
        st.Page(show_system_history, title=locale.text("nav_system"), url_path="system-history"),
    ]
    page = st.navigation(pages)
    opened = st.session_state.get(_LAST_PAGE) != page.url_path
    st.session_state[_LAST_PAGE] = page.url_path
    with st.sidebar:
        show(context, components.brand(locale))
    page.run()


if __name__ == "__main__":
    main()
