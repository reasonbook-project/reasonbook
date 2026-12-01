# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""Settings API tests — users, workflow overrides, PDF export, tenant."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.engine import Engine

from reasonbook.app import create_app
from scripts.seed_dev import DEMO_PASSWORD

# 10-oversight is the only loaded workflow with an overridable_keys allowlist.
OVERSIGHT_ID = "10-oversight"


@pytest.fixture()
def app(seeded: Engine) -> Iterator[Flask]:  # noqa: ARG001
    app = create_app()
    app.config.update(TESTING=True)
    yield app


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def _login(client: FlaskClient, username: str = "sarah.mitchell") -> None:
    resp = client.post("/api/auth/login", json={"username": username, "password": DEMO_PASSWORD})
    assert resp.status_code == 200, resp.get_json()


def _invite(client: FlaskClient, username: str) -> dict[str, object]:
    """Invite a throwaway user (as the logged-in admin) so mutation tests
    never touch the seeded personas other tests log in as."""
    resp = client.post(
        "/api/settings/users",
        json={"username": username, "email": f"{username}@example.org", "name": username},
    )
    assert resp.status_code == 201, resp.get_json()
    body: dict[str, object] = resp.get_json()
    return body


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


def test_list_users_admin_only(client: FlaskClient) -> None:
    _login(client, "jamie.kim")  # member
    assert client.get("/api/settings/users").status_code == 403


def test_list_users_returns_tenant_set(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    resp = client.get("/api/settings/users")
    assert resp.status_code == 200
    items = resp.get_json()["items"]
    assert {u["tenant_id"] for u in items} == {"us-federal"}
    # 9 federal personas + the state / recipient tier demo users. Subset,
    # not equality: other tests may invite users into the same tenant.
    assert {
        "daniel.ortiz",
        "david.park",
        "elena.ross",
        "gerald.tan",
        "jamie.kim",
        "linda.peters",
        "marcus.webb",
        "paul.tate",
        "priya.shah",
        "rita.alvarez",
        "sarah.mitchell",
        "walter.knox",
    } <= {u["username"] for u in items}


def test_invite_user_creates_pending_invite(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    resp = client.post(
        "/api/settings/users",
        json={
            "username": f"new.{uuid.uuid4().hex[:8]}",
            "email": "new.user@example.org",
            "name": "New User",
            "role": "member",
        },
    )
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert body["status"] == "pending_invite"
    assert "temp_password" in body and len(body["temp_password"]) == 16


def test_invite_user_rejects_duplicate_username(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    resp = client.post(
        "/api/settings/users",
        json={
            "username": "jamie.kim",
            "email": "x@example.org",
            "name": "X",
        },
    )
    assert resp.status_code == 409


def test_update_user_changes_role(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    user = _invite(client, f"po.{uuid.uuid4().hex[:8]}")
    resp = client.put(
        f"/api/settings/users/{user['id']}",
        json={"role": "admin", "title": "Senior Program Officer"},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["role"] == "admin"
    assert body["title"] == "Senior Program Officer"


def test_deactivate_user_sets_inactive(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    user = _invite(client, f"analyst.{uuid.uuid4().hex[:8]}")
    resp = client.delete(f"/api/settings/users/{user['id']}")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "inactive"


def test_deactivate_self_blocked(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    list_resp = client.get("/api/settings/users").get_json()
    sarah = next(u for u in list_resp["items"] if u["username"] == "sarah.mitchell")
    resp = client.delete(f"/api/settings/users/{sarah['id']}")
    assert resp.status_code == 400


# No entitlements tests: single-tenant, no per-workflow gating.


# ---------------------------------------------------------------------------
# Overrides
# ---------------------------------------------------------------------------


def test_get_workflow_config_returns_merged_plus_allowlist(
    client: FlaskClient,
) -> None:
    _login(client, "sarah.mitchell")
    resp = client.get(f"/api/settings/workflows/{OVERSIGHT_ID}/config")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["config"]["workflow"]["id"] == OVERSIGHT_ID
    assert body["overridable_keys"]["sla.warning_window_hours"] == "int"


def test_workflow_config_admin_only(client: FlaskClient) -> None:
    _login(client, "jamie.kim")
    assert client.get(f"/api/settings/workflows/{OVERSIGHT_ID}/config").status_code == 403


def test_workflow_config_404_for_unknown_workflow(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    assert client.get("/api/settings/workflows/99-nope/config").status_code == 404


def test_set_override_applies_then_supersede(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    key = "sla.warning_window_hours"
    set_resp = client.post(
        f"/api/settings/workflows/{OVERSIGHT_ID}/overrides",
        json={
            "config_key": key,
            "config_value": 96,
            "change_note": "tighter warning window per OIG recommendation",
        },
    )
    assert set_resp.status_code == 201, set_resp.get_json()

    merged = client.get(f"/api/settings/workflows/{OVERSIGHT_ID}/config").get_json()["config"]
    assert merged["sla"]["warning_window_hours"] == 96

    history_resp = client.get(f"/api/settings/workflows/{OVERSIGHT_ID}/overrides/history")
    items = history_resp.get_json()["items"]
    assert any(i["config_key"] == key and i["config_value"] == 96 for i in items)

    drop_resp = client.delete(f"/api/settings/workflows/{OVERSIGHT_ID}/overrides/{key}")
    assert drop_resp.status_code == 200

    merged = client.get(f"/api/settings/workflows/{OVERSIGHT_ID}/config").get_json()["config"]
    assert merged["sla"]["warning_window_hours"] == 168  # YAML base value


@pytest.mark.parametrize(
    ("config_key", "config_value"),
    [
        ("sla.business_hours_start", "07:00"),  # not in the allowlist
        ("sla.warning_window_hours", "ninety-six"),  # allowlisted as int
    ],
    ids=["non_overridable_key", "wrong_type"],
)
def test_set_override_rejects_invalid(
    client: FlaskClient, config_key: str, config_value: object
) -> None:
    _login(client, "sarah.mitchell")
    resp = client.post(
        f"/api/settings/workflows/{OVERSIGHT_ID}/overrides",
        json={"config_key": config_key, "config_value": config_value},
    )
    assert resp.status_code == 400


def test_supersede_without_current_override_is_404(client: FlaskClient) -> None:
    _login(client, "sarah.mitchell")
    resp = client.delete(
        f"/api/settings/workflows/{OVERSIGHT_ID}/overrides/sla.critical_window_hours"
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# PDF export
# ---------------------------------------------------------------------------


def test_decision_pdf_export(client: FlaskClient) -> None:
    """Create a decision via the manager, then export it as PDF."""
    from reasonbook.db import session_scope as scope
    from reasonbook.decisions import manager
    from reasonbook.models import User

    with scope() as s:
        sarah = s.query(User).filter_by(username="sarah.mitchell").one()
        sarah_id = sarah.id

    decision = manager.create_decision(
        tenant_id="us-federal",
        workflow_id="cdbg",
        decision_type="formula_allocation",
        title="Test drawdown hold for PDF export",
        created_by=sarah_id,
        priority="urgent",
        sla_hours=4,
        signal_summary="Synthetic drawdown signal",
    )

    _login(client, "sarah.mitchell")
    resp = client.get(f"/api/decisions/{decision.id}/export")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"] == "application/pdf"
    assert resp.data[:4] == b"%PDF"
    assert decision.decision_number in resp.headers["Content-Disposition"]


# ---------------------------------------------------------------------------
# Tenant settings
# ---------------------------------------------------------------------------


def test_get_tenant_returns_basics_and_profile(client: FlaskClient) -> None:
    """Members can read tenant settings: basics plus the JSON profile."""
    _login(client, "jamie.kim")  # member
    resp = client.get("/api/settings/tenant")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["tenant_id"] == "us-federal"
    assert body["name"] == "United States Federal Government"
    assert isinstance(body["tenant_profile"], dict)
    # Retired banking identifiers must not resurface.
    assert not {"org_type", "regulator", "asset_size_band"} & body.keys()


def test_patch_tenant_admin_only(client: FlaskClient) -> None:
    _login(client, "jamie.kim")  # member
    resp = client.patch("/api/settings/tenant", json={"name": "Renamed"})
    assert resp.status_code == 403


@pytest.fixture()
def restore_tenant_name(client: FlaskClient) -> Iterator[None]:
    """Put the seeded tenant name back afterwards (the SQLite test DB does
    not reliably roll back API writes between tests)."""
    _login(client, "sarah.mitchell")
    original = client.get("/api/settings/tenant").get_json()["name"]
    yield
    _login(client, "sarah.mitchell")
    client.patch("/api/settings/tenant", json={"name": original})


def test_patch_tenant_basics_and_profile_merges(
    client: FlaskClient,
    restore_tenant_name: None,  # noqa: ARG001
) -> None:
    resp = client.patch(
        "/api/settings/tenant",
        json={
            "name": "U.S. Department of Health and Human Services",
            "tenant_profile": {
                "fiscal_year_start_month": 10,
                "risk_appetite_statement": "Low tolerance for improper payments.",
            },
        },
    )
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["name"] == "U.S. Department of Health and Human Services"
    assert body["tenant_profile"]["fiscal_year_start_month"] == 10
    assert body["tenant_profile"]["risk_appetite_statement"].startswith("Low tolerance")

    # Second PATCH only updates one profile key — others survive (merge semantics).
    resp2 = client.patch(
        "/api/settings/tenant",
        json={"tenant_profile": {"risk_appetite_statement": "Zero tolerance for fraud."}},
    )
    assert resp2.status_code == 200
    profile = resp2.get_json()["tenant_profile"]
    assert profile["risk_appetite_statement"] == "Zero tolerance for fraud."
    assert profile["fiscal_year_start_month"] == 10


@pytest.mark.parametrize(
    "payload",
    [
        {"tenant_profile": {"not_a_known_key": "x"}},
        {"tenant_profile": {"peer_group": "x"}},
        {"tenant_profile": {"fiscal_year_start_month": 13}},
        {"tenant_profile": "not-an-object"},
        {"name": "   "},
    ],
    ids=[
        "unknown_profile_key",
        "retired_profile_key",
        "invalid_fiscal_month",
        "profile_not_object",
        "blank_name",
    ],
)
def test_patch_tenant_rejects_invalid_payload(
    client: FlaskClient, payload: dict[str, object]
) -> None:
    _login(client, "sarah.mitchell")
    resp = client.patch("/api/settings/tenant", json=payload)
    assert resp.status_code == 400


# The tenant settings surface carries only name + tenant_profile
# (single-tenant; oversight always on).
