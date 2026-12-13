"""AgriSense: field planning, saved plantings, and the Labelled satellite map."""
import streamlit as st

from ui.map_picker import AOI_PRESETS
from ui.maps import _build_result_map
from ui.workspace import main


if __name__ == "__main__":
    st.set_page_config(
        page_title="AgriSense — Farmer Crop & Field Assistant",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    main()
