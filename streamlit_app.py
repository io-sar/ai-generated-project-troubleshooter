"""Entry point: page config, navigation and sidebar.

Run with: uv run streamlit run streamlit_app.py
"""

import streamlit as st

from troubleshooter import config
from troubleshooter.app_logging import configure_app_logging, log_unexpected
from troubleshooter.i18n import t
from troubleshooter.llm.logs import quiet_sdk_loggers
from troubleshooter.ui import state
from troubleshooter.ui.about import render_about_sidebar
from troubleshooter.ui.language import apply_language, render_language_switch, update_link

quiet_sdk_loggers()
configure_app_logging()
apply_language()
st.set_page_config(page_title=t("app.title"), layout="wide")

page = st.navigation(
    [
        st.Page(config.ANALYZE_PAGE, title=t("nav.analyze"), default=True),
        st.Page(config.HOW_BUILT_PAGE, title=t("nav.how_built")),
    ]
)
render_about_sidebar()
render_language_switch(busy=state.pending_live_action() is not None)
try:
    page.run()
except Exception as error:
    # Streamlit would log the full traceback, whose message can hold the visitor's text.
    log_unexpected("Page", error)
    st.error(t("errors.unexpected"))
update_link()
