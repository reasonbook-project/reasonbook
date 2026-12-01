# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""Seed-script integration tests (federal seed, ``scripts/seed_dev.py``)."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

from reasonbook.db import schema_prefix, session_scope
from reasonbook.oversight import DECISION_DOMAINS, OVERSIGHT_WORKFLOW_ID
from scripts.seed_dev import seed

FEDERAL_PERSONAS = {
    "sarah.mitchell",
    "jamie.kim",
    "marcus.webb",
    "david.park",
    "priya.shah",
    "daniel.ortiz",
    "walter.knox",
    "linda.peters",
    "gerald.tan",
}


def _counts() -> dict[str, int]:
    p = schema_prefix()
    sql = text(f"""
        SELECT 'tenants' AS k, count(*) AS v FROM {p}tenants
        UNION ALL SELECT 'users',       count(*) FROM {p}users
        UNION ALL SELECT 'authorities', count(*) FROM {p}user_workflow_authority
        UNION ALL SELECT 'supervisors', count(*) FROM {p}user_supervisors
        UNION ALL SELECT 'decisions',   count(*) FROM {p}decisions
        UNION ALL SELECT 'matters',     count(*) FROM {p}matters
    """)
    with session_scope() as conn:
        return {row.k: int(row.v) for row in conn.execute(sql)}


def _oversight_grants(engine: Engine) -> dict[str, tuple[str, int, bool]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(f"""
                SELECT u.username, a.oversight_role, a.level,
                       a.oversight_can_record_committee_action AS can_record
                FROM {schema_prefix()}user_workflow_authority a
                JOIN {schema_prefix()}users u ON u.id = a.user_id
                WHERE a.workflow_id = :wf AND a.revoked_at IS NULL
            """),
            {"wf": OVERSIGHT_WORKFLOW_ID},
        ).all()
    return {r.username: (r.oversight_role, int(r.level), bool(r.can_record)) for r in rows}


def test_seed_produces_expected_row_counts(clean_db: Engine) -> None:  # noqa: ARG001
    seed()
    counts = _counts()
    # The single organization tenant (US Federal Government).
    assert counts["tenants"] == 1
    # 9 federal personas + 2 state program directors + 1 recipient officer.
    assert counts["users"] == 12
    # Oversight grants only: Sarah, Marcus, Priya, Daniel, Walter, Linda,
    # Gerald. Program-level authority is not seeded (G5 lite).
    assert counts["authorities"] == 7
    # No supervisor chains are seeded.
    assert counts["supervisors"] == 0
    assert counts["decisions"] > 0
    assert counts["matters"] > 0


def test_seed_is_idempotent(clean_db: Engine) -> None:  # noqa: ARG001
    seed()
    first = _counts()
    seed()
    second = _counts()
    assert first == second


def test_seed_creates_us_federal_tenant(clean_db: Engine) -> None:
    seed()
    with clean_db.connect() as conn:
        rows = conn.execute(text(f"SELECT tenant_id, name FROM {schema_prefix()}tenants")).all()
    assert [(r.tenant_id, r.name) for r in rows] == [
        ("us-federal", "United States Federal Government")
    ]


def test_seed_assigns_user_tiers(clean_db: Engine) -> None:
    """Federal personas are federal tier with no participant org; the
    state / recipient demo users carry their tier + participant org."""
    seed()
    with clean_db.connect() as conn:
        rows = conn.execute(
            text(f"SELECT username, tier, participant_org_id FROM {schema_prefix()}users")
        ).all()
    by_user = {r.username: (r.tier, r.participant_org_id) for r in rows}
    for username in FEDERAL_PERSONAS:
        assert by_user[username] == ("federal", None), username
    for username, tier in (
        ("elena.ross", "state"),
        ("paul.tate", "state"),
        ("rita.alvarez", "recipient"),
    ):
        assert by_user[username][0] == tier, username
        assert by_user[username][1] is not None, username


def test_seed_grants_oversight_authorities(clean_db: Engine) -> None:
    """Executive owners vs. committee recorders on 10-oversight."""
    seed()
    assert _oversight_grants(clean_db) == {
        "sarah.mitchell": ("agency_head", 5, False),
        "marcus.webb": ("cpio", 4, False),
        "priya.shah": ("cco", 4, False),
        "daniel.ortiz": ("cfo", 4, False),
        # Inspector General + audit committee chair record committee action
        # but own no domains; the liaison does neither.
        "walter.knox": ("inspector_general", 7, True),
        "linda.peters": ("audit_committee_chair", 6, True),
        "gerald.tan": ("oversight_liaison", 3, False),
    }


def test_seed_agency_head_owns_every_oversight_domain(clean_db: Engine) -> None:  # noqa: ARG001
    seed()
    from reasonbook.models import User, UserWorkflowAuthority

    with session_scope() as s:
        row = (
            s.query(UserWorkflowAuthority)
            .join(User, User.id == UserWorkflowAuthority.user_id)
            .filter(
                User.username == "sarah.mitchell",
                UserWorkflowAuthority.workflow_id == OVERSIGHT_WORKFLOW_ID,
            )
            .one()
        )
        owned = set(row.oversight_domains_owned or [])
    assert owned == set(DECISION_DOMAINS)


def test_seed_without_oversight_skips_oversight_grants_and_decisions(clean_db: Engine) -> None:
    seed(include_oversight=False)
    assert _oversight_grants(clean_db) == {}
    with clean_db.connect() as conn:
        n = conn.execute(
            text(f"SELECT count(*) FROM {schema_prefix()}decisions WHERE workflow_id = :wf"),
            {"wf": OVERSIGHT_WORKFLOW_ID},
        ).scalar_one()
    assert n == 0


def test_seed_decisions_use_program_ids_or_oversight(clean_db: Engine) -> None:
    """Every seeded decision's workflow_id is a federal program profile id
    or the oversight workflow — no retired banking workflow ids."""
    seed()
    from reasonbook.semantic.engine import get_engine

    allowed = set(get_engine().program_ids()) | {OVERSIGHT_WORKFLOW_ID}
    with clean_db.connect() as conn:
        workflow_ids = set(
            conn.execute(
                text(f"SELECT DISTINCT workflow_id FROM {schema_prefix()}decisions")
            ).scalars()
        )
    assert workflow_ids
    assert workflow_ids <= allowed, workflow_ids - allowed
