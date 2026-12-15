"""AgriSense: field planning, saved plantings, and the Labelled satellite map."""
import streamlit as st

from ui.map_picker import AOI_PRESETS
from ui.maps import _build_result_map
from ui.workspace import main
from ui.access import require_account
from utils.accounts import account_scope
from utils.storage import StorageError


if __name__ == "__main__":
    st.set_page_config(
        page_title="AgriSense — Farmer Crop & Field Assistant",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    with account_scope(require_account()):
        try:
            main()
        except StorageError as error:
            st.error(str(error))
