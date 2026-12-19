"""Synthetic navigation checks for classification availability."""

import json

import pytest

from src.dashboard.app import DashboardApp
from src.pipeline.discogs_enrichment import WARNING


@pytest.mark.parametrize("classification", ["available", "unavailable", "missing"])
def test_classification_warning_stays_in_genres_during_navigation(
    pipeline_data: dict, classification: str
) -> None:
    """Warnings follow the Genres panel; other views and import warnings remain usable."""
    records = pipeline_data["records"].copy()
    if classification == "available":
        records["genres"] = [["Rock"]] * len(records)
        records["styles"] = [["Indie"]] * len(records)
        warning = None
    elif classification == "unavailable":
        records["genres"] = [[] for _ in range(len(records))]
        records["styles"] = [[] for _ in range(len(records))]
        warning = WARNING
    else:
        records = records.drop(columns=["genres", "styles"], errors="ignore")
        warning = None

    data = {
        **pipeline_data,
        "records": records,
        "discogs_warning": warning,
        "import_overlap": {
            "files": [{"file": 1, "unassessed_rows": 1, "unparseable_timestamps": 0}],
            "identical_groups": [],
            "overlapping_pairs": [],
        },
    }
    client = DashboardApp(data).server.test_client()
    initial = client.get("/_dash-layout")
    assert initial.status_code == 200
    assert b"import-overlap-warning" in initial.data
    assert b"Discogs classifications may be incomplete" not in initial.data
    assert b"Discogs classification data is not available" not in initial.data

    dependencies = client.get("/_dash-dependencies").get_json()
    rendered = ["home"]
    panels = {"home": initial.get_data(as_text=True)}
    for tab in ("overview", "genres", "lookup", "genres", "home"):
        for prop in ("children", "style"):
            output = next(
                item["output"]
                for item in dependencies
                if f"tab-panel-genres.{prop}" in item["output"]
            )
            outputs = [
                {"id": part.rsplit(".", 1)[0], "property": part.rsplit(".", 1)[1]}
                for part in output.strip(".").split("...")
            ]
            response = client.post(
                "/_dash-update-component",
                json={
                    "output": output,
                    "outputs": outputs,
                    "inputs": [{"id": "active-tab", "property": "data", "value": tab}],
                    "state": (
                        [{"id": "rendered-tabs", "property": "data", "value": rendered}]
                        if prop == "children"
                        else []
                    ),
                    "changedPropIds": ["active-tab.data"],
                },
            )
            assert response.status_code in (200, 204)
            if response.status_code == 204:
                assert prop == "children" and tab in rendered
                continue
            result = response.get_json()["response"]
            if prop == "children":
                if tab in rendered:
                    assert not result
                else:
                    panels[tab] = json.dumps(result[f"tab-panel-{tab}"]["children"])
                    rendered = result["rendered-tabs"]["data"]
            else:
                for panel in ("home", "overview", "genres", "lookup"):
                    assert result[f"tab-panel-{panel}"]["style"]["display"] == (
                        "block" if panel == tab else "none"
                    )

        visible = panels[tab]
        if tab == "genres":
            assert (WARNING in visible) == (classification == "unavailable")
            assert ("Discogs classification data is not available." in visible) == (
                classification == "missing"
            )
            assert "Unclassified" in visible
            if classification == "available":
                assert "Indie" in visible and "100.0%" in visible
            else:
                assert "0.0%" in visible
        else:
            assert WARNING not in visible
            assert "Discogs classification data is not available." not in visible
