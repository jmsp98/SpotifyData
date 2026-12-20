"""Offline DNS rebinding regression tests against real Dash routes."""

import pandas as pd
import pytest

from src.dashboard.app import DashboardApp, NAV_ITEMS


def _render_artists(client, headers):
    outputs = [
        {"id": f"tab-panel-{item['id']}", "property": "children"} for item in NAV_ITEMS
    ] + [{"id": "rendered-tabs", "property": "data"}]
    output = ".." + "...".join(f"{o['id']}.{o['property']}" for o in outputs) + ".."
    return client.post(
        "/_dash-update-component",
        headers=headers,
        json={
            "output": output,
            "outputs": outputs,
            "inputs": [{"id": "active-tab", "property": "data", "value": "artists"}],
            "state": [{"id": "rendered-tabs", "property": "data", "value": ["home"]}],
            "changedPropIds": ["active-tab.data"],
        },
    )


def test_rebinding_cannot_read_layout_or_lazy_tab(pipeline_data):
    pipeline_data["overlong_records"] = pd.DataFrame(
        [
            {
                "trackName": "Private Synthetic Song",
                "msPlayed": 3600001,
                "timestamp": pd.Timestamp("2024-01-01"),
            }
        ]
    )
    client = DashboardApp(pipeline_data).server.test_client()
    trusted = {"Host": "127.0.0.1:8050", "Origin": "http://127.0.0.1:8050"}
    attacker = {"Host": "attacker.test:8050", "Origin": "http://attacker.test:8050"}
    assert "Private Synthetic Song" in client.get(
        "/_dash-layout", headers=trusted
    ).get_data(as_text=True)
    assert "Artist A" in _render_artists(client, trusted).get_data(as_text=True)
    assert client.get("/_dash-layout", headers=attacker).status_code == 403
    assert _render_artists(client, attacker).status_code == 403


@pytest.mark.parametrize(
    "path",
    ["/", "/_dash-layout", "/_dash-dependencies", "/assets/custom.css", "/unknown"],
)
@pytest.mark.parametrize(
    "host",
    [
        "attacker.test:8050",
        "127.0.0.1:8051",
        "127.0.0.1",
        "127.0.0.1:8050.attacker.test",
        "127.0.0.1:8050@attacker.test",
        "127.0.0.1:8050,attacker.test",
        "[::1]:8050",
        "",
        "localhost:80",
    ],
)
def test_all_routes_reject_untrusted_authorities(pipeline_data, path, host):
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.get(
        path, headers={"Host": host, "X-Forwarded-Host": "127.0.0.1:8050"}
    )
    assert response.status_code == 403


@pytest.mark.parametrize("host", ["localhost", "localhost:8050", "127.0.0.1:8050"])
def test_default_authorities_allow_real_dash_routes(pipeline_data, host):
    client = DashboardApp(pipeline_data).server.test_client()
    headers = {"Host": host, "Origin": f"http://{host}"}
    assert client.get("/", headers=headers).status_code == 200
    assert client.get("/_dash-layout", headers=headers).status_code == 200
    assert client.get("/_dash-dependencies", headers=headers).status_code == 200
    assert client.get("/assets/custom.css", headers=headers).status_code == 200
    response = _render_artists(client, headers)
    assert response.status_code == 200
    assert "Artist A" in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "127.0.0.1:8050", "Origin": "http://attacker.test:8050"},
        {"Host": "127.0.0.1:8050", "Origin": "null"},
        {"Host": "127.0.0.1:8050", "Sec-Fetch-Site": "cross-site"},
        {
            "Host": "attacker.test:8050",
            "Origin": "http://attacker.test:8050",
            "Sec-Fetch-Site": "same-origin",
        },
    ],
)
def test_callback_rejects_cross_origin_and_rebound_requests(pipeline_data, headers):
    client = DashboardApp(pipeline_data).server.test_client()
    assert _render_artists(client, headers).status_code == 403


@pytest.mark.parametrize(
    "bind,port,allowed,rejected",
    [
        (
            "127.0.0.1",
            8051,
            ["127.0.0.1:8051", "localhost:8051"],
            ["localhost", "127.0.0.1:8050"],
        ),
        (
            "localhost",
            8051,
            ["localhost:8051", "127.0.0.1:8051"],
            ["localhost", "[::1]:8051"],
        ),
        ("192.0.2.4", 8051, ["192.0.2.4:8051"], ["127.0.0.1:8051", "localhost:8051"]),
        ("::1", 8051, ["[::1]:8051"], ["127.0.0.1:8051", "localhost:8051"]),
        (
            "2001:db8::1",
            8051,
            ["[2001:db8::1]:8051"],
            ["2001:db8::1:8051", "[::1]:8051"],
        ),
        (
            "127.0.0.1",
            80,
            ["127.0.0.1", "127.0.0.1:80", "localhost", "localhost:80"],
            ["127.0.0.1:8050"],
        ),
    ],
)
def test_run_configures_authority_before_serving(
    pipeline_data, monkeypatch, bind, port, allowed, rejected
):
    dashboard = DashboardApp(pipeline_data)
    client = dashboard.server.test_client()

    def serve(**kwargs):
        assert kwargs["host"] == ("127.0.0.1" if bind == "localhost" else bind)
        assert kwargs["port"] == port
        for host in allowed:
            headers = {"Host": host, "Origin": f"http://{host}"}
            assert client.get("/_dash-layout", headers=headers).status_code == 200
            assert _render_artists(client, headers).status_code == 200
        for host in rejected:
            assert (
                client.get("/_dash-layout", headers={"Host": host}).status_code == 403
            )
        assert (
            client.get(
                "/_dash-layout", headers={"Host": f"attacker.test:{port}"}
            ).status_code
            == 403
        )

    monkeypatch.setattr(dashboard._app, "run", serve)
    dashboard.run(host=bind, port=port)


def test_remote_client_can_forge_host_on_explicit_remote_bind(
    pipeline_data, monkeypatch
):
    dashboard = DashboardApp(pipeline_data)
    client = dashboard.server.test_client()

    def serve(**kwargs):
        response = client.get(
            "/_dash-layout",
            headers={"Host": "192.0.2.4:8051"},
            environ_overrides={"REMOTE_ADDR": "198.51.100.10"},
        )
        assert response.status_code == 200

    monkeypatch.setattr(dashboard._app, "run", serve)
    dashboard.run(host="192.0.2.4", port=8051)


@pytest.mark.parametrize(
    "host,port",
    [
        ("0.0.0.0", 8050),
        ("::", 8050),
        ("0:0:0:0:0:0:0:0", 8050),
        ("::ffff:0.0.0.0", 8050),
        (0, 8050),
        (None, 8050),
        ("evil.test", 8050),
        ("127.0.0.1:8050", 8050),
        ("fe80::1%en0", 8050),
        ("127.0.0.1", 0),
        ("127.0.0.1", 65536),
    ],
)
def test_invalid_run_configuration_fails_closed(pipeline_data, monkeypatch, host, port):
    dashboard = DashboardApp(pipeline_data)
    monkeypatch.setattr(
        dashboard._app, "run", lambda **kwargs: pytest.fail("must not start")
    )
    with pytest.raises(ValueError):
        dashboard.run(host=host, port=port)
    assert (
        dashboard.server.test_client()
        .get("/_dash-layout", headers={"Host": "127.0.0.1:8050"})
        .status_code
        == 200
    )
