"""Regression tests for the mobile sidebar overlay CSS and toggle callback wiring."""

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from src.dashboard.app import DashboardApp, NAV_ITEMS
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
    block = CSS_PATH.read_text(encoding="utf-8")
    assert "#sidebar.sidebar--collapsed .sidebar-label" in block
    assert "#sidebar.sidebar--collapsed #sidebar-title" in block
    assert "style*=" not in block, "no fragile style-attribute selectors"


def test_mobile_block_does_not_hide_labels_unconditionally():
    block = _mobile_block()
    assert re.search(r"(?m)^\s*#sidebar-title,\s*\.sidebar-label\s*\{", block) is None


def test_collapsed_labels_and_focus_indicator_apply_at_all_widths():
    css = CSS_PATH.read_text(encoding="utf-8")
    before_mobile = css.split("@media (max-width: 700px)")[0]
    assert "#sidebar.sidebar--collapsed .sidebar-label" in before_mobile
    assert ".sidebar-nav-button:focus-visible" in before_mobile
    assert "#sidebar-toggle:focus-visible" in before_mobile
    assert "overflow-y: auto" in _rule_body(before_mobile, "#sidebar-navigation")


@pytest.fixture
def toggle_client(pipeline_data):
    return DashboardApp(pipeline_data).server.test_client()


def _component(node, component_id):
    if isinstance(node, dict):
        if node.get("props", {}).get("id") == component_id:
            return node
        for value in node.values():
            found = _component(value, component_id)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _component(value, component_id)
            if found:
                return found
    return None


def test_sidebar_controls_have_native_buttons_and_offline_indicators(toggle_client):
    layout = toggle_client.get("/_dash-layout", headers=TRUSTED).get_json()
    indicators = []
    for tab, label in [
        ("home", "Home"),
        ("overview", "Overview"),
        ("music_in_full", "Your Music in Full"),
        ("artists", "Artists"),
        ("songs", "Songs"),
        ("rediscover", "Rediscover"),
        ("albums", "Albums"),
        ("genres", "Genres"),
        ("lookup", "Lookup"),
    ]:
        control = _component(layout, f"nav-{tab}")
        assert control["type"] == "Button"
        assert control["props"]["aria-label"] == label
        assert control["props"]["aria-current"] == (
            "page" if tab == "home" else "false"
        )
        indicator = control["props"]["children"][0]["props"]
        assert indicator["aria-hidden"] == "true"
        indicators.append(indicator["children"])

    assert all(indicators)
    assert len(set(indicators)) == len(indicators)

    toggle = _component(layout, "sidebar-toggle")
    assert toggle["type"] == "Button"
    assert toggle["props"]["aria-label"] == "Collapse sidebar"
    assert toggle["props"]["aria-expanded"] == "true"
    assert _component(layout, "collapse-icon")["props"]["children"]


def test_navigation_button_click_selects_tab(toggle_client):
    tabs = [
        "home",
        "overview",
        "music_in_full",
        "artists",
        "songs",
        "rediscover",
        "albums",
        "genres",
        "lookup",
    ]
    response = toggle_client.post(
        "/_dash-update-component",
        headers=TRUSTED,
        json={
            "output": "active-tab.data",
            "outputs": {"id": "active-tab", "property": "data"},
            "inputs": [
                {
                    "id": f"nav-{tab}",
                    "property": "n_clicks",
                    "value": int(tab == "songs"),
                }
                for tab in tabs
            ],
            "changedPropIds": ["nav-songs.n_clicks"],
        },
    )
    assert response.status_code == 200
    assert response.get_json()["response"]["active-tab"]["data"] == "songs"


@pytest.mark.parametrize("active", ["home", "songs", "lookup"])
def test_active_navigation_is_exposed_as_current_page(toggle_client, active):
    outputs = [
        {"id": f"nav-{item['id']}", "property": "aria-current"} for item in NAV_ITEMS
    ]
    response = toggle_client.post(
        "/_dash-update-component",
        headers=TRUSTED,
        json={
            "output": ".."
            + "...".join(f"{o['id']}.{o['property']}" for o in outputs)
            + "..",
            "outputs": outputs,
            "inputs": [{"id": "active-tab", "property": "data", "value": active}],
            "changedPropIds": ["active-tab.data"],
        },
    )
    assert response.status_code == 200
    result = response.get_json()["response"]
    for item in NAV_ITEMS:
        assert result[f"nav-{item['id']}"]["aria-current"] == (
            "page" if item["id"] == active else "false"
        )


def _toggle(client, collapsed: bool) -> dict:
    outputs = [
        {"id": "sidebar", "property": "style"},
        {"id": "sidebar", "property": "className"},
        {"id": "page-content", "property": "style"},
        {"id": "sidebar-collapsed", "property": "data"},
        {"id": "collapse-icon", "property": "children"},
        {"id": "sidebar-toggle", "property": "aria-label"},
        {"id": "sidebar-toggle", "property": "aria-expanded"},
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
    result = _toggle(toggle_client, collapsed=False)["response"]
    body = json.dumps(result)
    assert "sidebar--collapsed" in body
    assert f'"width": "{SIDEBAR_WIDTH_COLLAPSED}"' in body
    assert result["sidebar-toggle"] == {
        "aria-label": "Expand sidebar",
        "aria-expanded": "false",
    }
    assert result["collapse-icon"]["children"] == ">"


def test_toggle_callback_clears_collapsed_class_when_expanding(toggle_client):
    result = _toggle(toggle_client, collapsed=True)["response"]
    body = json.dumps(result)
    assert "sidebar--collapsed" not in body
    assert result["sidebar-toggle"] == {
        "aria-label": "Collapse sidebar",
        "aria-expanded": "true",
    }
    assert result["collapse-icon"]["children"] == "<"
