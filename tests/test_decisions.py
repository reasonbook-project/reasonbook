# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""Decision lifecycle tests — manager + API + authority + scope/density.

Two authority paths are exercised:

- **Program decisions** (``workflow_id`` is a federal program id such as
  ``cdbg``). Create / finalize are tenant-permissive today (G5 lite, see
  ``reasonbook.decisions.authority._tenant_can_originate_on_program``), but
  stage edits, comments and attachments still require an active
  ``user_workflow_authority`` row on the program. The seed grants none, so
  the autouse ``program_authority`` fixture gives Jamie level 3 on ``cdbg``
  and makes Marcus her supervisor there.
- **YAML-gated decisions** (``10-oversight``) — the only workflow whose
  decision types carry ``authority_required`` / ``authoring_authority_level``.
  Seeded levels: Marcus cpio=4, Gerald oversight_liaison=3, Jamie/David none.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.engine import Engine

from reasonbook.app import create_app
from reasonbook.db import schema_prefix, session_scope
from reasonbook.decisions import manager
from reasonbook.models import Decision, User, UserSupervisor, UserWorkflowAuthority
from scripts.seed_dev import DEMO_PASSWORD

PROGRAM_ID = "cdbg"
OVERSIGHT_ID = "10-oversight"

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def app(seeded: Engine) -> Iterator[Flask]:  # noqa: ARG001
    app = create_app()
    app.config.update(TESTING=True)
    yield app


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture(autouse=True)
def program_authority(seeded: Engine) -> None:  # noqa: ARG001
    """Jamie: level 3 on ``cdbg``; Marcus supervises her on ``cdbg``.

    Rolled back with the rest of the test transaction.
    """
    jamie = _user_id("jamie.kim")
    marcus = _user_id("marcus.webb")
    sarah = _user_id("sarah.mitchell")
    with session_scope() as s:
        s.add(
            UserWorkflowAuthority(
                id=uuid.uuid4(),
                user_id=jamie,
                workflow_id=PROGRAM_ID,
                level=3,
                granted_by=sarah,
            )
        )
        s.add(
            UserSupervisor(
                id=uuid.uuid4(),
                tenant_id="us-federal",
                user_id=jamie,
                supervisor_id=marcus,
                workflow_id=PROGRAM_ID,
            )
        )


def _login(client: FlaskClient, username: str = "jamie.kim") -> dict[str, Any]:
    resp = client.post("/api/auth/login", json={"username": username, "password": DEMO_PASSWORD})
    assert resp.status_code == 200, resp.get_json()
    body: dict[str, Any] = resp.get_json()
    return body


def _user_id(username: str) -> uuid.UUID:
    with session_scope() as s:
        user = s.query(User).filter(User.username == username).one()
        return user.id


def _create_drawdown_review(*, owner: str | None = None) -> uuid.UUID:
    """Insert a CDBG drawdown-review decision via the manager directly."""
    creator = _user_id("sarah.mitchell")
    owner_id = _user_id(owner) if owner else None
    d = manager.create_decision(
        tenant_id="us-federal",
        workflow_id=PROGRAM_ID,
        decision_type="formula_allocation",
        title="Sample drawdown review",
        created_by=creator,
        priority="critical",
        sla_hours=24,
        owner_id=owner_id,
        signal_source="test.cdbg.drawdown",
        signal_summary="Synthetic drawdown signal for tests",
        trigger_data={"award_id": "B-26-MC-13-0001"},
    )
    return d.id


def _create_oversight_decision(
    decision_type: str = "improper_payment_reduction_target",
) -> uuid.UUID:
    """Insert an oversight decision (YAML-gated: ``approve`` needs cpio=4)."""
    d = manager.create_decision(
        tenant_id="us-federal",
        workflow_id=OVERSIGHT_ID,
        decision_type=decision_type,
        title="FY27 improper-payment reduction target",
        created_by=_user_id("sarah.mitchell"),
        priority="high",
    )
    return d.id


def _decide(did: uuid.UUID, username: str = "jamie.kim") -> uuid.UUID:
    """claim → finalize on a program decision; returns the actor id."""
    actor = _user_id(username)
    manager.claim_decision(decision_id=did, user_id=actor)
    manager.finalize_decision(
        decision_id=did,
        user_id=actor,
        selected_option="hold_drawdown",
        rationale="Drawdown exceeds documented need; hold pending subrecipient ledger review.",
    )
    return actor


# ---------------------------------------------------------------------------
# DecisionManager — direct (no HTTP)
# ---------------------------------------------------------------------------


def test_create_decision_open_when_no_owner(seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    d = manager.get_decision(did)
    assert d is not None
    assert d.status == "open"
    assert d.signal_captured_at is not None
    assert d.decision_number is not None
    assert d.decision_number.startswith("DEC-")


def test_create_decision_assigned_when_owner_provided(
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review(owner="jamie.kim")
    d = manager.get_decision(did)
    assert d is not None
    assert d.status == "assigned"
    assert d.assigned_at is not None


def test_claim_decision_sets_in_progress_and_authority_snapshot(
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    d = manager.claim_decision(decision_id=did, user_id=_user_id("jamie.kim"))
    assert d.status == "in_progress"
    assert d.owner_authority_level == 3  # program_authority fixture
    # Marcus supervises Jamie on cdbg, so escalation_path has him.
    assert d.escalation_path
    names = [step["name"] for step in d.escalation_path]
    assert "Marcus Webb" in names


def test_claim_is_idempotent_for_existing_owner(seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=did, user_id=jamie)
    again = manager.claim_decision(decision_id=did, user_id=jamie)
    assert again.status == "in_progress"


def test_finalize_program_decision_succeeds(seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=did, user_id=jamie)
    d = manager.finalize_decision(
        decision_id=did,
        user_id=jamie,
        selected_option="hold_drawdown",
        rationale="Drawdown pattern front-loads 80% of the award in Q1.",
        evidence_refs=[{"type": "drawdown_ledger", "id": "ledger-1"}],
        alternatives=[{"id": "release_drawdown", "rejected_reason": "need not documented"}],
    )
    assert d.status == "decided"
    assert d.selected_option == "hold_drawdown"
    assert d.rationale is not None
    assert d.rationale.startswith("Drawdown pattern")


@pytest.mark.parametrize(
    ("username", "expected_error"),
    [
        ("david.park", "no active authority"),  # no oversight grant at all
        ("gerald.tan", "below the required"),  # oversight_liaison level 3 < cpio 4
    ],
)
def test_finalize_with_insufficient_authority_rejected(
    seeded: Engine,  # noqa: ARG001
    username: str,
    expected_error: str,
) -> None:
    did = _create_oversight_decision()
    actor = _user_id(username)
    # Claim does not check authority; the gate is at finalize.
    manager.claim_decision(decision_id=did, user_id=actor)

    with pytest.raises(manager.DecisionAuthorityError, match=expected_error):
        manager.finalize_decision(
            decision_id=did,
            user_id=actor,
            selected_option="approve",
            rationale="Attempting to approve without cpio authority.",
        )


def test_finalize_oversight_decision_with_required_authority(
    seeded: Engine,  # noqa: ARG001
) -> None:
    """Marcus (cpio, level 4) meets ``approve``'s cpio requirement."""
    did = _create_oversight_decision()
    marcus = _user_id("marcus.webb")
    manager.claim_decision(decision_id=did, user_id=marcus)
    d = manager.finalize_decision(
        decision_id=did,
        user_id=marcus,
        selected_option="approve",
        rationale="Target aligns with the PIIA reduction plan.",
    )
    assert d.status == "decided"


def test_full_lifecycle_creates_event_log(seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    jamie = _decide(did)
    manager.record_action(
        decision_id=did,
        user_id=jamie,
        artifacts=[{"type": "drawdown_hold_notice", "id": "HOLD-1"}],
    )
    manager.record_outcome(
        decision_id=did,
        user_id=jamie,
        outcome_text="Grantee supplied subrecipient ledger; hold released.",
        outcome_impact="positive",
    )

    events = manager.get_events(did)
    actions = [e.action for e in events]
    assert actions == [
        "created",
        "claimed",
        "finalized",
        "action_recorded",
        "outcome_recorded",
    ]
    # Final state
    d = manager.get_decision(did)
    assert d is not None
    assert d.status == "closed"
    assert d.outcome_recorded_at is not None


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------


def test_get_decisions_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/decisions").status_code == 401


def test_scope_mine_only_shows_owned(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    unowned = _create_drawdown_review()
    mine = _create_drawdown_review(owner="jamie.kim")

    _login(client, "jamie.kim")
    resp = client.get("/api/decisions?scope=mine&density=active&limit=200")
    assert resp.status_code == 200
    items = resp.get_json()["items"]
    ids = {d["id"] for d in items}
    assert str(mine) in ids
    assert str(unowned) not in ids
    # The seed also assigns Jamie some in-flight decisions; every row is hers.
    jamie_id = str(_user_id("jamie.kim"))
    assert {d["owner_id"] for d in items} == {jamie_id}


def test_scope_team_for_supervisor_shows_reports(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    reports = _create_drawdown_review(owner="jamie.kim")
    unowned = _create_drawdown_review()
    _login(client, "marcus.webb")  # supervises Jamie on cdbg
    resp = client.get("/api/decisions?scope=team&limit=200")
    assert resp.status_code == 200
    items = resp.get_json()["items"]
    ids = {d["id"] for d in items}
    assert str(reports) in ids
    assert str(unowned) not in ids
    assert {d["owner_id"] for d in items} == {str(_user_id("jamie.kim"))}


def test_scope_team_empty_without_reports(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    _create_drawdown_review(owner="jamie.kim")
    _login(client, "david.park")  # supervises nobody
    body = client.get("/api/decisions?scope=team").get_json()
    assert body["items"] == []
    assert body["total"] == 0


def test_density_active_excludes_closed(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    jamie = _decide(did)
    manager.record_outcome(
        decision_id=did, user_id=jamie, outcome_text="done", outcome_impact="positive"
    )

    _login(client, "jamie.kim")
    active = client.get("/api/decisions?density=active&limit=200").get_json()
    all_ = client.get("/api/decisions?density=all&limit=200").get_json()
    assert str(did) not in {d["id"] for d in active["items"]}
    assert str(did) in {d["id"] for d in all_["items"]}
    assert all(d["status"] not in ("closed", "deferred") for d in active["items"])


def test_default_sort_is_severity_then_due_date(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """Default list order is severity DESC (critical → high → medium → low),
    sla_deadline ASC nulls-last within tier, created_at DESC tiebreak.
    Round 2 of inbox UX — supersedes the round-1 'due today' pin."""
    from datetime import UTC, datetime, timedelta

    crit = _create_drawdown_review()
    hi = _create_drawdown_review()
    med = _create_drawdown_review()
    now = datetime.now(UTC)
    with session_scope() as s:
        # Critical with the LATEST deadline; medium with the EARLIEST.
        # Severity wins regardless of date — proves severity is the
        # primary sort key, not just a tiebreak.
        for did, severity, deadline in (
            (crit, "critical", now + timedelta(days=10)),
            (hi, "high", now + timedelta(days=5)),
            (med, "medium", now + timedelta(hours=1)),
        ):
            row = s.get(Decision, did)
            assert row is not None
            row.severity = severity
            row.sla_deadline = deadline

    _login(client, "jamie.kim")
    items = client.get("/api/decisions?density=active&limit=200").get_json()["items"]
    ids = [d["id"] for d in items]
    assert ids.index(str(crit)) < ids.index(str(hi)) < ids.index(str(med))


def test_claim_via_api_then_finalize(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    claim_resp = client.post(f"/api/decisions/{did}/claim")
    assert claim_resp.status_code == 200
    assert claim_resp.get_json()["status"] == "in_progress"

    finalize_resp = client.post(
        f"/api/decisions/{did}/finalize",
        json={
            "selected_option": "hold_drawdown",
            "rationale": "Drawdown front-loads the award ahead of documented need.",
            "evidence_refs": [],
        },
    )
    assert finalize_resp.status_code == 200
    body = finalize_resp.get_json()
    assert body["status"] == "decided"
    assert body["selected_option"] == "hold_drawdown"


def test_finalize_requires_option_and_rationale(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    manager.claim_decision(decision_id=did, user_id=_user_id("jamie.kim"))
    _login(client, "jamie.kim")
    resp = client.post(f"/api/decisions/{did}/finalize", json={"selected_option": "hold"})
    assert resp.status_code == 400


def test_finalize_blocks_unauthorised_user_via_api(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_oversight_decision()
    # David has no oversight authority. Claim does not check authority, so
    # he can own it; the gate is at finalize.
    manager.claim_decision(decision_id=did, user_id=_user_id("david.park"))
    _login(client, "david.park")

    finalize_resp = client.post(
        f"/api/decisions/{did}/finalize",
        json={"selected_option": "approve", "rationale": "Trying anyway."},
    )
    assert finalize_resp.status_code == 403


def test_finalize_on_decided_decision_conflicts(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    _decide(did)
    _login(client, "jamie.kim")
    resp = client.post(
        f"/api/decisions/{did}/finalize",
        json={"selected_option": "release_drawdown", "rationale": "Second finalize."},
    )
    assert resp.status_code == 409


def test_decision_detail_404_when_other_tenant(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    from sqlalchemy import text

    from reasonbook.auth.users import hash_password

    did = _create_drawdown_review()

    # Create a stranger tenant + user with a freshly hashed password.
    spy_hash = hash_password(DEMO_PASSWORD)
    with session_scope() as conn:
        conn.execute(
            text(f"""
                INSERT INTO {schema_prefix()}tenants (tenant_id, name)
                VALUES ('stranger', 'Stranger Co')
            """)
        )
        conn.execute(
            text(f"""
                INSERT INTO {schema_prefix()}users
                  (id, tenant_id, username, email, password_hash, name, role, status)
                VALUES
                  (gen_random_uuid(), 'stranger', 'spy',
                   's@x.com', :ph, 'Spy', 'admin', 'active')
            """),
            {"ph": spy_hash},
        )

    resp = client.post("/api/auth/login", json={"username": "spy", "password": DEMO_PASSWORD})
    assert resp.status_code == 200, resp.get_json()
    detail_resp = client.get(f"/api/decisions/{did}")
    assert detail_resp.status_code == 404


def test_events_endpoint_returns_full_log(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=did, user_id=jamie)

    _login(client, "jamie.kim")
    resp = client.get(f"/api/decisions/{did}/events")
    assert resp.status_code == 200
    actions = [e["action"] for e in resp.get_json()["items"]]
    assert actions == ["created", "claimed"]


# ---------------------------------------------------------------------------
# Phase 7.5 Gate 4 — manual decision creation via POST /api/decisions
# ---------------------------------------------------------------------------


def test_manual_create_on_program_succeeds(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """Program decisions are tenant-permissive to originate (G5 lite)."""
    _login(client, "jamie.kim")
    resp = client.post(
        "/api/decisions",
        json={
            "workflow_id": PROGRAM_ID,
            "decision_type": "formula_allocation",
            "title": "Manual review — subrecipient drawdown spike",
            "signal_summary": "Program officer noticed three same-day drawdowns",
            "priority": "critical",
        },
    )
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()

    # Server-generated signal_source carries the manual.{user_id}.{uuid} shape.
    jamie_id = str(_user_id("jamie.kim"))
    assert body["signal_source"].startswith(f"manual.{jamie_id}.")

    with session_scope() as s:
        d = s.get(Decision, uuid.UUID(body["id"]))
        assert d is not None
        assert d.signal_source is not None
        assert d.signal_source.startswith(f"manual.{jamie_id}.")
        assert d.created_by == _user_id("jamie.kim")


def test_manual_create_oversight_with_authoring_authority(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """Marcus (cpio=4) meets improper_payment_reduction_target's
    authoring_authority_level (cpio)."""
    _login(client, "marcus.webb")
    resp = client.post(
        "/api/decisions",
        json={
            "workflow_id": OVERSIGHT_ID,
            "decision_type": "improper_payment_reduction_target",
            "title": "FY27 improper-payment reduction target",
        },
    )
    assert resp.status_code == 201, resp.get_json()
    assert resp.get_json()["workflow_id"] == OVERSIGHT_ID


@pytest.mark.parametrize(
    ("username", "decision_type", "expected_error"),
    [
        # Gerald is oversight_liaison (3); authoring needs cpio (4).
        ("gerald.tan", "improper_payment_reduction_target", "below the required"),
        # Jamie holds no oversight authority at all.
        ("jamie.kim", "improper_payment_reduction_target", "no active authority"),
        ("marcus.webb", "ghost_type", "not defined"),
    ],
    ids=["below_required_level", "no_authority", "unknown_type"],
)
def test_manual_create_oversight_rejections(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    username: str,
    decision_type: str,
    expected_error: str,
) -> None:
    _login(client, username)
    resp = client.post(
        "/api/decisions",
        json={"workflow_id": OVERSIGHT_ID, "decision_type": decision_type, "title": "x"},
    )
    assert resp.status_code == 403
    assert expected_error in resp.get_json()["error"]


def test_manual_create_overrides_client_supplied_signal_source(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """If the body sets signal_source, the server discards it and writes the
    manual.{user_id}.{uuid} value. Prevents callers from spoofing
    machine-originated signal_source values."""
    _login(client, "jamie.kim")
    resp = client.post(
        "/api/decisions",
        json={
            "workflow_id": PROGRAM_ID,
            "decision_type": "formula_allocation",
            "title": "Override test",
            "signal_source": "federal_seed_dev",
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["signal_source"] != "federal_seed_dev"
    assert body["signal_source"].startswith("manual.")


def test_manual_create_requires_workflow_id(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    _login(client, "jamie.kim")
    resp = client.post("/api/decisions", json={"decision_type": "formula_allocation"})
    assert resp.status_code == 400


def test_manual_create_requires_title(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    _login(client, "jamie.kim")
    resp = client.post(
        "/api/decisions",
        json={"workflow_id": PROGRAM_ID, "decision_type": "formula_allocation"},
    )
    assert resp.status_code == 400
    assert "title" in resp.get_json()["error"]


# ---------------------------------------------------------------------------
# Phase 7.5 Gate 5 — PATCH stage edits
# ---------------------------------------------------------------------------


def test_patch_signal_records_diff_event(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    resp = client.patch(
        f"/api/decisions/{did}/signal",
        json={"signal_summary": "Updated — pattern includes a second subrecipient"},
    )
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["signal_summary"].startswith("Updated")

    events = manager.get_events(did)
    edits = [e for e in events if e.action == "stage_edit"]
    assert len(edits) == 1
    meta = edits[0].event_metadata
    assert meta is not None
    assert meta["stage"] == "signal"
    assert meta["diff"]["signal_summary"]["old"] == "Synthetic drawdown signal for tests"
    assert meta["diff"]["signal_summary"]["new"].startswith("Updated")


def test_patch_signal_rejects_signal_source_immutable(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/signal",
        json={"signal_source": "spoofed.collector.something"},
    )
    assert resp.status_code == 400
    assert "immutable" in resp.get_json()["error"]


def test_patch_decision_rejected_before_claim(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """Decision stage isn't reached until claim → in_progress."""
    did = _create_drawdown_review()  # status: open
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/decision",
        json={"rationale": "Too early"},
    )
    assert resp.status_code == 409
    assert "not yet editable" in resp.get_json()["error"]


def test_patch_decision_works_after_claim(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=did, user_id=jamie)  # → in_progress

    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/decision",
        json={
            "selected_option": "hold_drawdown",
            "rationale": "Working draft of rationale before finalizing",
            "evidence_refs": [{"type": "drawdown_ledger", "id": "L-1"}],
        },
    )
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    # Status unchanged — PATCH never advances the lifecycle.
    assert body["status"] == "in_progress"
    assert body["selected_option"] == "hold_drawdown"


def test_patch_action_rejected_before_finalize(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=did, user_id=jamie)
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/action",
        json={"action_artifacts": [{"type": "drawdown_hold_notice", "id": "X"}]},
    )
    assert resp.status_code == 409


def test_patch_action_works_after_finalize(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    _decide(did)
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/action",
        json={
            "action_started_at": "2026-04-29T10:00:00+00:00",
            "action_artifacts": [{"type": "drawdown_hold_notice", "id": "HOLD-7788"}],
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["action_started_at"] is not None


def test_patch_outcome_rejected_before_recorded(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    _decide(did)
    # status is now decided — outcome stage not yet reached.
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/outcome",
        json={"outcome_text": "Premature"},
    )
    assert resp.status_code == 409


def test_patch_outcome_works_after_recorded(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    jamie = _decide(did)
    manager.record_outcome(decision_id=did, user_id=jamie, outcome_text="Initial outcome captured.")
    # status now closed — outcome stage reached.
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/outcome",
        json={
            "outcome_text": "Revised outcome — improper payment recovered from subrecipient.",
            "outcome_impact": "positive",
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["outcome_text"].startswith("Revised")


def test_patch_rejects_user_without_workflow_authority(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """David has no authority on cdbg — can't patch even stage 1 fields."""
    did = _create_drawdown_review()
    _login(client, "david.park")
    resp = client.patch(
        f"/api/decisions/{did}/signal",
        json={"signal_summary": "Should be blocked"},
    )
    assert resp.status_code == 403
    assert "no active authority" in resp.get_json()["error"]


def test_patch_no_op_when_value_unchanged(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """If the new value equals the existing value, no event is written."""
    did = _create_drawdown_review()
    _login(client, "jamie.kim")
    resp = client.patch(
        f"/api/decisions/{did}/signal",
        json={"signal_summary": "Synthetic drawdown signal for tests"},  # unchanged
    )
    assert resp.status_code == 200

    events = manager.get_events(did)
    edits = [e for e in events if e.action == "stage_edit"]
    assert edits == []


# ---------------------------------------------------------------------------
# Phase 7.5 Gate 7 — attachments + comments
# ---------------------------------------------------------------------------


@pytest.fixture()
def storage_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> Iterator[Any]:
    """Point AttachmentStorage at a tmp directory for the duration of the test."""
    from reasonbook.config import get_settings

    monkeypatch.setenv("REASONBOOK_ATTACHMENT_BACKEND", "local")
    monkeypatch.setenv("REASONBOOK_ATTACHMENT_LOCAL_ROOT", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_attachment_upload_creates_row_and_event(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    storage_root: Any,  # noqa: ARG001
) -> None:
    import io

    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    payload = b"subrecipient drawdown ledger"
    resp = client.post(
        f"/api/decisions/{did}/attachments",
        data={
            "stage": "evidence",
            "description": "Subrecipient drawdown ledger for review",
            "file": (io.BytesIO(payload), "drawdowns.csv"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert body["filename"] == "drawdowns.csv"
    assert body["stage"] == "evidence"
    assert body["size_bytes"] == len(payload)
    assert body["storage_backend"] == "local"

    events = manager.get_events(did, include="all")
    actions = [e.action for e in events]
    assert "attachment_added" in actions
    added = [e for e in events if e.action == "attachment_added"][0]
    assert added.event_metadata is not None
    assert added.event_metadata["filename"] == "drawdowns.csv"
    assert added.event_metadata["attachment_id"] == body["id"]


def test_attachment_list_excludes_superseded(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    storage_root: Any,  # noqa: ARG001
) -> None:
    import io

    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    upload = client.post(
        f"/api/decisions/{did}/attachments",
        data={"stage": "evidence", "file": (io.BytesIO(b"x"), "a.txt")},
        content_type="multipart/form-data",
    )
    aid = upload.get_json()["id"]

    listed = client.get(f"/api/decisions/{did}/attachments").get_json()["items"]
    assert len(listed) == 1

    delete_resp = client.delete(f"/api/decisions/{did}/attachments/{aid}")
    assert delete_resp.status_code == 200

    listed = client.get(f"/api/decisions/{did}/attachments").get_json()["items"]
    assert listed == []

    events = manager.get_events(did, include="all")
    actions = [e.action for e in events]
    assert "attachment_removed" in actions


def test_attachment_download_streams_bytes_for_local_backend(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    storage_root: Any,  # noqa: ARG001
) -> None:
    import io

    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    upload = client.post(
        f"/api/decisions/{did}/attachments",
        data={"stage": "evidence", "file": (io.BytesIO(b"hello world"), "greet.txt")},
        content_type="multipart/form-data",
    )
    aid = upload.get_json()["id"]

    resp = client.get(f"/api/decisions/{did}/attachments/{aid}/download")
    assert resp.status_code == 200
    assert resp.data == b"hello world"
    assert "greet.txt" in resp.headers["Content-Disposition"]


def test_attachment_download_redirects_when_backend_mints_signed_url(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    storage_root: Any,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the storage backend can produce a presigned URL (e.g. DO Spaces
    in production), the API responds with a 302 redirect so the browser
    follows it natively. The frontend's <a target="_blank"> opens the PDF
    in a new tab — no JSON parsing required."""
    import io

    from reasonbook.api import decisions as decisions_api

    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    upload = client.post(
        f"/api/decisions/{did}/attachments",
        data={"stage": "evidence", "file": (io.BytesIO(b"x"), "x.pdf")},
        content_type="multipart/form-data",
    )
    aid = upload.get_json()["id"]

    fake_url = (
        "https://s3.nyc3.amazonaws.com/reasonbook-test/decision-uuid/key.pdf?X-Amz-Signature=abc"
    )

    class _SignedStorage:
        backend_name = "local"

        def signed_url(self, *_args: Any, **_kwargs: Any) -> str:
            return fake_url

        def get(self, *_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("get should not be called when signed_url returns")

    monkeypatch.setattr(decisions_api, "get_storage", lambda: _SignedStorage())

    resp = client.get(
        f"/api/decisions/{did}/attachments/{aid}/download",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"] == fake_url


def test_attachment_upload_rejects_user_without_authority(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    storage_root: Any,  # noqa: ARG001
) -> None:
    import io

    did = _create_drawdown_review()
    _login(client, "david.park")
    resp = client.post(
        f"/api/decisions/{did}/attachments",
        data={"stage": "evidence", "file": (io.BytesIO(b"x"), "a.txt")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 403


def test_attachment_invalid_stage_rejected(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
    storage_root: Any,  # noqa: ARG001
) -> None:
    import io

    did = _create_drawdown_review()
    _login(client, "jamie.kim")
    resp = client.post(
        f"/api/decisions/{did}/attachments",
        data={"stage": "ghost_stage", "file": (io.BytesIO(b"x"), "a.txt")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert "invalid attachment stage" in resp.get_json()["error"]


def test_comment_posts_event_with_metadata(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    _login(client, "jamie.kim")

    resp = client.post(
        f"/api/decisions/{did}/comments",
        json={
            "body": "Reviewing as part of Friday batch",
            "stage_context": "decision",
            "mentions": [str(_user_id("marcus.webb"))],
        },
    )
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert body["action"] == "comment"
    assert body["comment"] == "Reviewing as part of Friday batch"
    assert body["metadata"]["stage_context"] == "decision"
    assert body["metadata"]["mentions"] == [str(_user_id("marcus.webb"))]


def test_comment_rejects_user_without_authority(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    _login(client, "david.park")
    resp = client.post(
        f"/api/decisions/{did}/comments",
        json={"body": "Should not work"},
    )
    assert resp.status_code == 403


def test_events_include_filter(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    did = _create_drawdown_review()
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=did, user_id=jamie)
    manager.post_comment(
        decision_id=did,
        user_id=jamie,
        body="Quick note before finalizing.",
        stage_context="decision",
    )

    _login(client, "jamie.kim")

    audit = client.get(f"/api/decisions/{did}/events").get_json()["items"]
    audit_actions = [e["action"] for e in audit]
    assert "comment" not in audit_actions
    assert "created" in audit_actions
    assert "claimed" in audit_actions

    comments = client.get(f"/api/decisions/{did}/events?include=comments").get_json()["items"]
    assert [e["action"] for e in comments] == ["comment"]

    everything = client.get(f"/api/decisions/{did}/events?include=all").get_json()["items"]
    actions = [e["action"] for e in everything]
    assert actions == ["created", "claimed", "comment"]


# ---------------------------------------------------------------------------
# Phase 8.5 — bulk operations
# ---------------------------------------------------------------------------


def test_bulk_claim_succeeds_for_all_visible_decisions(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    a = _create_drawdown_review()
    b = _create_drawdown_review()
    c = _create_drawdown_review()
    _login(client, "jamie.kim")

    resp = client.post(
        "/api/decisions/bulk/claim",
        json={"decision_ids": [str(a), str(b), str(c)]},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["succeeded"] == 3
    assert body["failed"] == 0
    assert all(r["ok"] for r in body["results"])
    assert "bulk_operation_id" in body

    # Each decision now belongs to Jamie and is in_progress.
    jamie = _user_id("jamie.kim")
    for did in (a, b, c):
        d = manager.get_decision(did)
        assert d is not None
        assert d.status == "in_progress"
        assert d.owner_id == jamie


def test_bulk_claim_writes_events_with_correlated_bulk_operation_id(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """The whole point of bulk_operation_id — audit can reconstruct the
    fleet of decisions touched by a single request via one query."""
    from sqlalchemy import text as sql_text

    a = _create_drawdown_review()
    b = _create_drawdown_review()
    _login(client, "jamie.kim")

    resp = client.post(
        "/api/decisions/bulk/claim",
        json={"decision_ids": [str(a), str(b)]},
    )
    assert resp.status_code == 200
    bulk_op_id = resp.get_json()["bulk_operation_id"]

    # Both claim events carry the same bulk_operation_id in metadata.
    with session_scope() as s:
        rows = (
            s.execute(
                sql_text(
                    f"SELECT decision_id FROM {schema_prefix()}decision_events "
                    "WHERE action='claimed' "
                    "AND metadata->>'bulk_operation_id' = :bid"
                ),
                {"bid": bulk_op_id},
            )
            .mappings()
            .all()
        )
    decision_ids = {uuid.UUID(str(r["decision_id"])) for r in rows}
    assert decision_ids == {a, b}


def test_bulk_claim_partial_success_when_one_decision_already_decided(
    client: FlaskClient,
    seeded: Engine,  # noqa: ARG001
) -> None:
    """When some ids fail, the request still succeeds and the per-id
    results carry the specific reason."""
    a = _create_drawdown_review()  # claimable
    b = _create_drawdown_review(owner="jamie.kim")  # assigned to Jamie
    _decide(b)  # claim → finalize; now 'decided'
    _login(client, "jamie.kim")

    resp = client.post(
        "/api/decisions/bulk/claim",
        json={"decision_ids": [str(a), str(b)]},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["succeeded"] == 1
    assert body["failed"] == 1
    by_id = {r["decision_id"]: r for r in body["results"]}
    assert by_id[str(a)]["ok"] is True
    assert by_id[str(b)]["ok"] is False
    assert "transition" in by_id[str(b)]["error"].lower()


def test_bulk_claim_rejects_unknown_decision_id(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    """Nonexistent / cross-tenant ids never sneak in via the bulk endpoint."""
    a = _create_drawdown_review()
    fake_id = uuid.uuid4()
    _login(client, "jamie.kim")

    resp = client.post(
        "/api/decisions/bulk/claim",
        json={"decision_ids": [str(a), str(fake_id)]},
    )
    body = resp.get_json()
    assert body["succeeded"] == 1
    assert body["failed"] == 1
    by_id = {r["decision_id"]: r for r in body["results"]}
    assert by_id[str(fake_id)]["ok"] is False


def test_bulk_comment_posts_one_event_per_decision(client: FlaskClient, seeded: Engine) -> None:  # noqa: ARG001
    from sqlalchemy import text as sql_text

    a = _create_drawdown_review()
    b = _create_drawdown_review()
    _login(client, "jamie.kim")

    resp = client.post(
        "/api/decisions/bulk/comment",
        json={
            "decision_ids": [str(a), str(b)],
            "body": "Reviewing as part of the Friday batch.",
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["succeeded"] == 2
    assert body["failed"] == 0
    bulk_op_id = body["bulk_operation_id"]

    # One comment event per decision, both correlated.
    with session_scope() as s:
        rows = (
            s.execute(
                sql_text(
                    f"SELECT decision_id, comment FROM {schema_prefix()}decision_events "
                    "WHERE action='comment' "
                    "AND metadata->>'bulk_operation_id' = :bid"
                ),
                {"bid": bulk_op_id},
            )
            .mappings()
            .all()
        )
    assert len(rows) == 2
    assert all(r["comment"] == "Reviewing as part of the Friday batch." for r in rows)
