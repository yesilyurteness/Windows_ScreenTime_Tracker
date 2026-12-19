"""The script that Streamlit runs for every page. Started by app/dashboard/server.py."""

import streamlit as st

from app.dashboard import components, data, menu, theme
from app.dashboard.settings import Settings
from app.dashboard.views import reports, screen_time, system_history
from app.utils.config import ConfigError

# From a file. Streamlit would download the icon of an emoji or a name from Google.
FAVICON = theme.ICON_PATH
MENU_WIDTH = 220
_LAST_PAGE = "last_page"


def main() -> None:
    try:
        context = data.load_context()
    except ConfigError as error:
        st.set_page_config(page_title="Screen Time Tracker", page_icon=str(FAVICON))
        st.html(f"<style>{theme.css(Settings.theme)}</style>")
        st.html(components.banner("The configuration cannot be read", str(error)))
        return

    locale = context.locale
    st.set_page_config(
        page_title=locale.text("brand"),
        page_icon=str(FAVICON),
        layout="wide",
        initial_sidebar_state=MENU_WIDTH,
    )
    st.html(f"<style>{theme.css(context.settings.theme)}</style>")

    def show_screen_time() -> None:
        screen_time.render(context, opened)

    def show_reports() -> None:
        reports.render(context, opened)

    def show_system_history() -> None:
        system_history.render(context, opened)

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
        menu.render(context)
    page.run()


if __name__ == "__main__":
    main()
