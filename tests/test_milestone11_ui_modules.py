"""Ensure the split views and previously importable map API remain available."""
import importlib

import pytest


@pytest.mark.parametrize("module,entry", [
    ("theme", "_inject_theme_css"), ("session", "_sync_state_defaults"),
    ("maps", "_build_result_map"), ("sidebar", "_render_sidebar_technical_panel"),
    ("map_picker", "_render_map_and_field_picker"), ("results", "_render_area_result"),
    ("planner_view", "_render_crop_planner_view"), ("monitoring_view", "_render_monitoring_view"),
    ("fields_view", "_render_my_fields_view"), ("assistant_panel", "_render_field_assistant_panel"),
    ("workspace", "main"),
])
def test_view_entry_point(module, entry):
    assert callable(getattr(importlib.import_module(f"ui.{module}"), entry))
