# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""GET /api/workflows + /api/workflows/:id/config + schema/catalog exports.

Only two workflow YAMLs are loaded: ``00-signal-vocabulary`` and
``10-oversight``. Federal program ids (``cdbg``, ``nih-r01``, …) are
program profiles, not workflows, and are not served here.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.engine import Engine

from reasonbook.app import create_app
from scripts.seed_dev import DEMO_PASSWORD

OVERSIGHT_ID = "10-oversight"
SIGNALS_ID = "00-signal-vocabulary"


@pytest.fixture()
def app(seeded: Engine) -> Iterator[Flask]:  # noqa: ARG001
    app = create_app()
    app.config.update(TESTING=True)
    yield app


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def _login(client: FlaskClient, username: str = "jamie.kim") -> None:
    resp = client.post("/api/auth/login", json={"username": username, "password": DEMO_PASSWORD})
    assert resp.status_code == 200, resp.get_json()


def test_list_workflows_returns_loaded_set(client: FlaskClient) -> None:
    _login(client)
    resp = client.get("/api/workflows")
    assert resp.status_code == 200
    workflows = resp.get_json()["workflows"]
    assert sorted(w["id"] for w in workflows) == [SIGNALS_ID, OVERSIGHT_ID]
    # Compact summary only.
    for w in workflows:
        assert set(w) == {"id", "name", "description", "icon", "color", "version"}


def test_list_workflows_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/workflows").status_code == 401


def test_get_workflow_config_returns_merged_config(client: FlaskClient) -> None:
    _login(client)
    resp = client.get(f"/api/workflows/{OVERSIGHT_ID}/config")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["workflow"]["id"] == OVERSIGHT_ID
    # Sanity check — a metric and a decision type are present.
    metric_ids = {m["id"] for m in body.get("metrics", [])}
    assert "improper_payment_target_attainment" in metric_ids
    decision_ids = {d["id"] for d in body.get("decision_types", [])}
    assert "oig_finding_response" in decision_ids


def test_get_workflow_config_404_for_unknown_workflow(client: FlaskClient) -> None:
    _login(client)
    assert client.get("/api/workflows/99-nope/config").status_code == 404


# test_get_workflow_config_403_when_not_entitled removed — per-workflow
# entitlements were retired; every authenticated user sees every workflow.


# ---------------------------------------------------------------------------
# Phase 14 — Schema Explorer export endpoint
# ---------------------------------------------------------------------------


def test_schema_export_yaml_returns_workflow_config(client: FlaskClient) -> None:
    """YAML export round-trips the merged config — same data the explorer renders."""
    _login(client)
    resp = client.get(f"/api/workflows/{OVERSIGHT_ID}/schema/export?format=yaml")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/yaml")
    assert f"{OVERSIGHT_ID}-config.yaml" in resp.headers["Content-Disposition"]
    body = resp.data.decode("utf-8")
    assert f"id: {OVERSIGHT_ID}" in body
    assert "improper_payment_target_attainment" in body


def test_schema_export_json_returns_workflow_config(client: FlaskClient) -> None:
    """JSON export round-trips the same merged config as YAML, just in JSON."""
    _login(client)
    resp = client.get(f"/api/workflows/{OVERSIGHT_ID}/schema/export?format=json")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/json")
    body = json.loads(resp.data)
    assert body["workflow"]["id"] == OVERSIGHT_ID
    metric_ids = {m["id"] for m in body.get("metrics", [])}
    assert "improper_payment_target_attainment" in metric_ids


def test_schema_export_default_format_is_yaml(client: FlaskClient) -> None:
    _login(client)
    resp = client.get(f"/api/workflows/{OVERSIGHT_ID}/schema/export")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/yaml")


def test_schema_export_rejects_unknown_format(client: FlaskClient) -> None:
    _login(client)
    resp = client.get(f"/api/workflows/{OVERSIGHT_ID}/schema/export?format=xml")
    assert resp.status_code == 400


def test_schema_export_404_for_unknown_workflow(client: FlaskClient) -> None:
    _login(client)
    assert client.get("/api/workflows/99-nope/schema/export?format=yaml").status_code == 404


# ---------------------------------------------------------------------------
# Semantic Layer Catalog — aggregated multi-workflow export
# ---------------------------------------------------------------------------


def test_catalog_export_yaml_includes_all_workflows(
    client: FlaskClient,
) -> None:
    """Default (no workflow_ids param) returns every loaded workflow
    wrapped in the catalog: {version, workflows: [...]} structure."""
    _login(client)
    resp = client.get("/api/catalog/export?format=yaml")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/yaml")
    assert "reasonbook-catalog-all-v1.0.yaml" in resp.headers["Content-Disposition"]
    body = resp.data.decode("utf-8")
    assert "catalog:" in body
    assert "version: v1.0" in body
    assert "workflows:" in body
    assert SIGNALS_ID in body
    assert OVERSIGHT_ID in body


def test_catalog_export_json_returns_structured_catalog(
    client: FlaskClient,
) -> None:
    """JSON shape: {catalog: {version, workflows: [{workflow_id, config}]}}."""
    _login(client)
    resp = client.get("/api/catalog/export?format=json")
    assert resp.status_code == 200
    body = json.loads(resp.data)
    assert body["catalog"]["version"] == "v1.0"
    workflow_ids = {w["workflow_id"] for w in body["catalog"]["workflows"]}
    assert workflow_ids == {SIGNALS_ID, OVERSIGHT_ID}
    # Each workflow carries its full merged config
    oversight = next(w for w in body["catalog"]["workflows"] if w["workflow_id"] == OVERSIGHT_ID)
    assert oversight["config"]["workflow"]["id"] == OVERSIGHT_ID


def test_catalog_export_preserves_requested_order(client: FlaskClient) -> None:
    """workflow_ids param controls inclusion and order."""
    _login(client)
    resp = client.get(f"/api/catalog/export?format=json&workflow_ids={OVERSIGHT_ID},{SIGNALS_ID}")
    assert resp.status_code == 200
    body = json.loads(resp.data)
    workflow_ids = [w["workflow_id"] for w in body["catalog"]["workflows"]]
    assert workflow_ids == [OVERSIGHT_ID, SIGNALS_ID]


def test_catalog_export_single_workflow_uses_id_in_filename(
    client: FlaskClient,
) -> None:
    """workflow_ids with one entry uses that id as the filename slug."""
    _login(client)
    resp = client.get(f"/api/catalog/export?format=yaml&workflow_ids={OVERSIGHT_ID}")
    assert resp.status_code == 200
    assert f"reasonbook-catalog-{OVERSIGHT_ID}-v1.0.yaml" in resp.headers["Content-Disposition"]


def test_catalog_export_silently_drops_unknown_workflows(
    client: FlaskClient,
) -> None:
    """Unknown ids in workflow_ids drop silently — catalog is a discovery
    surface. Program ids (``cdbg``) are not workflows and drop too."""
    _login(client)
    resp = client.get(f"/api/catalog/export?format=json&workflow_ids={OVERSIGHT_ID},99-fake,cdbg")
    assert resp.status_code == 200
    body = json.loads(resp.data)
    workflow_ids = [w["workflow_id"] for w in body["catalog"]["workflows"]]
    assert workflow_ids == [OVERSIGHT_ID]


def test_catalog_export_rejects_unknown_format(client: FlaskClient) -> None:
    _login(client)
    assert client.get("/api/catalog/export?format=xml").status_code == 400


def test_catalog_export_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/catalog/export?format=yaml").status_code == 401
