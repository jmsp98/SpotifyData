"""Regression tests for the mobile sidebar overlay CSS and toggle callback wiring."""

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from src.dashboard.app import DashboardApp
from src.dashboard.theme import SIDEBAR_WIDTH_COLLAPSED

CSS_PATH = Path(__file__).resolve().parents[1] / "assets" / "custom.css"
TRUSTED = {"Host": "127.0.0.1:8050", "Origin": "http://127.0.0.1:8050"}


def _mobile_block() -> str:
    css = CSS_PATH.read_text(encoding="utf-8")
    match = re.search(r"@media \(max-width: 700px\)\s*\{(.*)\}", css, re.DOTALL)
    assert match, "mobile media query missing"
    return match.group(1)


def _rule_body(block: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", block)
    assert match, f"rule for {selector!r} missing from mobile block"
    return match.group(1)


def test_mobile_page_margin_is_fixed_at_collapsed_width():
    body = _rule_body(_mobile_block(), "#page-content")
    assert re.search(
        rf"margin-left:\s*{SIDEBAR_WIDTH_COLLAPSED}\s*!important", body
    ), "page margin must stay at the collapsed width on mobile"


def test_mobile_css_does_not_force_sidebar_width():
    assert not re.search(r"\bwidth:[^;]*!important", _mobile_block())
    assert "#sidebar {" not in _mobile_block()


def test_mobile_labels_hide_only_for_collapsed_class():
    block = _mobile_block()
    assert "#sidebar.sidebar--collapsed .sidebar-label" in block
    assert "#sidebar.sidebar--collapsed #sidebar-title" in block
    assert "style*=" not in block, "no fragile style-attribute selectors"


def test_mobile_block_does_not_hide_labels_unconditionally():
    block = _mobile_block()
    assert re.search(r"(?m)^\s*#sidebar-title,\s*\.sidebar-label\s*\{", block) is None


@pytest.fixture
def toggle_client(pipeline_data):
    return DashboardApp(pipeline_data).server.test_client()


def _toggle(client, collapsed: bool) -> dict:
    outputs = [
        {"id": "sidebar", "property": "style"},
        {"id": "sidebar", "property": "className"},
        {"id": "page-content", "property": "style"},
        {"id": "collapse-icon", "property": "className"},
        {"id": "sidebar-collapsed", "property": "data"},
    ]
    output = ".." + "...".join(f"{o['id']}.{o['property']}" for o in outputs) + ".."
    response = client.post(
        "/_dash-update-component",
        headers=TRUSTED,
        json={
            "output": output,
            "outputs": outputs,
            "inputs": [{"id": "sidebar-toggle", "property": "n_clicks", "value": 1}],
            "state": [
                {"id": "sidebar-collapsed", "property": "data", "value": collapsed}
            ],
            "changedPropIds": ["sidebar-toggle.n_clicks"],
        },
    )
    assert response.status_code == 200
    return json.loads(response.get_data(as_text=True))


def test_toggle_callback_sets_collapsed_class_and_width(toggle_client):
    body = json.dumps(_toggle(toggle_client, collapsed=False))
    assert "sidebar--collapsed" in body
    assert f'"width": "{SIDEBAR_WIDTH_COLLAPSED}"' in body


def test_toggle_callback_clears_collapsed_class_when_expanding(toggle_client):
    body = json.dumps(_toggle(toggle_client, collapsed=True))
    assert "sidebar--collapsed" not in body
