# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""GET /api/decisions/queue tests (P17 decision-queue endpoint).

Response envelope: ``{decisions, total_count, next_cursor, status,
posture_context?}``. Fixtures use the ``cdbg`` program id as the
operational workflow; ``10-oversight`` is excluded from the queue.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.engine import Engine

from reasonbook.app import create_app
from reasonbook.decisions import manager
from scripts.seed_dev import DEMO_PASSWORD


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


def _user_id(username: str) -> uuid.UUID:
    from reasonbook.db import session_scope
    from reasonbook.models import User

    with session_scope() as s:
        return s.query(User).filter(User.username == username).one().id


def _seed_decisions(
    workflow_id: str = "cdbg",
    *,
    count: int = 1,
    sla_hours: int = 1,
    owner: str | None = None,
) -> list[uuid.UUID]:
    """Create N decisions. The default ``sla_hours=1`` lands them inside the
    ``at_risk_filter`` 24h cutoff."""
    creator_id = _user_id("sarah.mitchell")
    owner_id = _user_id(owner) if owner else None
    decision_type = (
        "formula_allocation" if workflow_id == "cdbg" else "improper_payment_reduction_target"
    )
    ids: list[uuid.UUID] = []
    for i in range(count):
        d = manager.create_decision(
            tenant_id="us-federal",
            workflow_id=workflow_id,
            decision_type=decision_type,
            title=f"Queue test drawdown review {i}",
            created_by=creator_id,
            priority="high",
            sla_hours=sla_hours,
            owner_id=owner_id,
            signal_source=f"test.queue.{workflow_id}.{i}",
            signal_summary="queue test fixture",
        )
        ids.append(d.id)
    return ids


def _queue(client: FlaskClient, query: str) -> dict:
    resp = client.get(f"/api/decisions/queue?{query}")
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


# ---------------------------------------------------------------------------
# Auth + input validation
# ---------------------------------------------------------------------------


def test_queue_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/decisions/queue").status_code == 401


def test_queue_rejects_unknown_status(client: FlaskClient) -> None:
    _login(client)
    resp = client.get("/api/decisions/queue?status=something_else")
    assert resp.status_code == 400
    assert "status" in resp.get_json()["error"]


def test_queue_rejects_non_integer_paging(client: FlaskClient) -> None:
    _login(client)
    resp = client.get("/api/decisions/queue?status=open&limit=ten")
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# At-risk default
# ---------------------------------------------------------------------------


def test_queue_returns_at_risk_subset_with_canonical_envelope(client: FlaskClient) -> None:
    ids = _seed_decisions(count=2)
    _login(client)
    resp = client.get("/api/decisions/queue")  # status defaults to at_risk
    assert resp.status_code == 200
    body = resp.get_json()
    # Envelope shape — exactly what the drawer depends on (no category /
    # filtered_count; posture_context only on an empty at-risk list).
    assert set(body) == {"decisions", "total_count", "next_cursor", "status"}
    assert body["status"] == "at_risk"
    assert body["next_cursor"] is None
    assert body["total_count"] >= 2
    returned = {r["id"] for r in body["decisions"]}
    assert {str(i) for i in ids} <= returned


def test_queue_row_shape_is_slim_real_fields(client: FlaskClient) -> None:
    """Per D1 (a): real fields only — decision_number, title, SLA, assignee."""
    (did,) = _seed_decisions(count=1, owner="jamie.kim")
    _login(client)
    body = _queue(client, "status=at_risk&limit=200")
    row = next(r for r in body["decisions"] if r["id"] == str(did))
    assert set(row) == {
        "id",
        "decision_number",
        "workflow_id",
        "title",
        "description",
        "sla_deadline",
        "sla_status",
        "status",
        "assignee",
    }
    assert row["workflow_id"] == "cdbg"
    assert row["assignee"] == {
        "id": str(_user_id("jamie.kim")),
        "name": "Jamie Kim",
        "initials": "JK",
    }


def test_queue_at_risk_excludes_far_deadlines_and_non_open(client: FlaskClient) -> None:
    """at_risk = open population AND SLA ≤ 24h away. A 72h-SLA decision is
    open but not at risk; a decided one is neither."""
    (far,) = _seed_decisions(sla_hours=72)
    (decided,) = _seed_decisions(sla_hours=1)
    jamie = _user_id("jamie.kim")
    manager.claim_decision(decision_id=decided, user_id=jamie)
    manager.finalize_decision(
        decision_id=decided,
        user_id=jamie,
        selected_option="release_drawdown",
        rationale="Drawdown supported by subrecipient invoices.",
    )
    _login(client)
    at_risk = {r["id"] for r in _queue(client, "status=at_risk&limit=200")["decisions"]}
    open_ = {r["id"] for r in _queue(client, "status=open&limit=200")["decisions"]}
    assert str(far) not in at_risk
    assert str(far) in open_
    assert str(decided) not in at_risk
    assert str(decided) not in open_


def test_queue_count_matches_dashboard_at_risk_total(client: FlaskClient) -> None:
    """Invariant: ``total_count`` for ``status=at_risk`` equals
    ``dashboard.operational.totals.at_risk``. The two surfaces share
    ``at_risk_filter()`` so they must never drift."""
    _seed_decisions(count=3)
    _login(client)
    dash = client.get("/api/dashboard").get_json()
    q = _queue(client, "status=at_risk")
    assert q["total_count"] == dash["operational"]["totals"]["at_risk"]


def test_queue_excludes_oversight(client: FlaskClient) -> None:
    """Oversight decisions never appear in the operational queue, even when
    one is at risk — they surface under /oversight/... instead."""
    (oversight_id,) = _seed_decisions("10-oversight", sla_hours=1)
    _login(client)
    for status in ("at_risk", "open"):
        body = _queue(client, f"status={status}&limit=200")
        assert "10-oversight" not in {r["workflow_id"] for r in body["decisions"]}
        assert str(oversight_id) not in {r["id"] for r in body["decisions"]}


# ---------------------------------------------------------------------------
# Status=open variant (powers the "All clear → show all open" CTA)
# ---------------------------------------------------------------------------


def test_queue_status_open_returns_full_open_population(client: FlaskClient) -> None:
    _login(client)
    dash = client.get("/api/dashboard").get_json()
    body = _queue(client, "status=open")
    # Same status filter as the dashboard's "open" total.
    assert body["total_count"] == dash["operational"]["totals"]["open"]


# ---------------------------------------------------------------------------
# Posture context (empty at-risk = "All clear" empty state)
# ---------------------------------------------------------------------------


def test_queue_posture_context_present_when_at_risk_empty(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When status=at_risk and the list is empty, the response includes the
    three-stat posture context that powers the All Clear empty state.

    The seed (and earlier tests) leave at-risk decisions behind, so the
    empty state is forced by swapping the queue's at-risk predicate for one
    that matches nothing."""
    from sqlalchemy import false

    from reasonbook.api import decisions as decisions_api

    _seed_decisions(count=1, sla_hours=36)  # open, due inside (24h, 48h]
    monkeypatch.setattr(decisions_api, "at_risk_filter", false)
    _login(client)
    body = _queue(client, "status=at_risk")
    assert body["decisions"] == []
    assert body["total_count"] == 0
    pc = body["posture_context"]
    assert set(pc) == {"open_count", "avg_cycle_days", "upcoming_count_48h"}
    assert isinstance(pc["open_count"], int) and pc["open_count"] >= 1
    assert isinstance(pc["upcoming_count_48h"], int) and pc["upcoming_count_48h"] >= 1
    # avg_cycle_days is float | None depending on whether any decisions
    # have been resolved in the trailing 30 days.
    assert pc["avg_cycle_days"] is None or isinstance(pc["avg_cycle_days"], float)


def test_queue_posture_context_absent_when_results_present(client: FlaskClient) -> None:
    """When the at-risk list isn't empty, posture_context is omitted."""
    _seed_decisions(count=1)
    _login(client)
    body = _queue(client, "status=at_risk")
    assert body["total_count"] >= 1
    assert "posture_context" not in body


def test_queue_posture_context_absent_for_status_open(client: FlaskClient) -> None:
    """posture_context only fires on the at-risk variant — the "All clear"
    empty state doesn't apply to the "show all open" widened view."""
    _login(client)
    body = _queue(client, "status=open")
    assert "posture_context" not in body


# ---------------------------------------------------------------------------
# Pagination + sort
# ---------------------------------------------------------------------------


def test_queue_pagination_limit_and_offset(client: FlaskClient) -> None:
    _seed_decisions(count=2)
    _login(client)
    first = _queue(client, "status=at_risk&limit=1&offset=0")
    second = _queue(client, "status=at_risk&limit=1&offset=1")
    assert len(first["decisions"]) == 1
    assert len(second["decisions"]) == 1
    assert first["decisions"][0]["id"] != second["decisions"][0]["id"]
    # total_count is the full population, not the page size.
    assert first["total_count"] >= 2


def test_queue_pagination_clamps_out_of_range_values(client: FlaskClient) -> None:
    _seed_decisions(count=2)
    _login(client)
    # limit floors at 1, offset floors at 0.
    body = _queue(client, "status=at_risk&limit=0&offset=-5")
    assert len(body["decisions"]) == 1
    assert (
        body["decisions"][0]["id"] == _queue(client, "status=at_risk&limit=1")["decisions"][0]["id"]
    )


def test_queue_sort_is_sla_deadline_ascending(client: FlaskClient) -> None:
    """The drawer's "most urgent first" reads as sla_deadline ASC nulls last."""
    _seed_decisions(count=3)
    _login(client)
    body = _queue(client, "status=open&limit=200")
    deadlines = [r["sla_deadline"] for r in body["decisions"]]
    dated = [d for d in deadlines if d]
    assert dated == sorted(dated), "expected SLA deadlines in ascending order"
    # Nulls last: once a null appears, no dated row follows.
    if None in deadlines:
        assert all(d is None for d in deadlines[deadlines.index(None) :])
