# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""Organization settings — basics + organization profile.

Reasonbook is single-tenant: there is one Organization row. This surface
exposes the small set of organization-level fields an admin can edit:
the organization name and the ``tenant_profile`` JSON (fiscal year,
risk-appetite statement).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from flask import Blueprint, Response, g, jsonify, request

from reasonbook.auth.decorators import require_admin, require_auth
from reasonbook.db import session_scope
from reasonbook.models import Tenant

bp = Blueprint("settings_tenant", __name__)

# tenant_profile JSONB schema. Authoritative key list lives here so the
# PATCH validator can reject unknown top-level keys without locking the
# shape — values inside the known keys are passed through as-is.
PROFILE_KEYS = frozenset(
    {
        "fiscal_year_start_month",
        "risk_appetite_statement",
    }
)


def _tenant_dict(t: Tenant) -> dict[str, Any]:
    return {
        "tenant_id": t.tenant_id,
        "name": t.name,
        "tenant_profile": dict(t.tenant_profile or {}),
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
    }


@bp.get("/settings/tenant")
@require_auth
def get_tenant() -> tuple[Response, int]:
    """Return the tenant context — basics + profile."""
    auth = g.auth
    with session_scope() as session:
        t = session.get(Tenant, auth.tenant)
        if t is None:
            return jsonify({"error": "tenant not found"}), 404
        return jsonify(_tenant_dict(t)), 200


@bp.patch("/settings/tenant")
@require_admin
def patch_tenant() -> tuple[Response, int]:
    """Partial update. Body keys map to two storage locations:

    - ``name`` → organization column.
    - ``tenant_profile`` → JSON on the organization row. Top-level keys
      validated against ``PROFILE_KEYS``; values are pass-through.
    """
    auth = g.auth
    body = cast(dict[str, Any], request.get_json(silent=True) or {})

    with session_scope() as session:
        t = session.get(Tenant, auth.tenant)
        if t is None:
            return jsonify({"error": "tenant not found"}), 404

        if "name" in body:
            name = (body.get("name") or "").strip()
            if not name:
                return jsonify({"error": "name cannot be empty"}), 400
            t.name = name

        if "tenant_profile" in body:
            profile = body["tenant_profile"]
            if not isinstance(profile, dict):
                return jsonify({"error": "tenant_profile must be an object"}), 400
            unknown = set(profile.keys()) - PROFILE_KEYS
            if unknown:
                return (
                    jsonify(
                        {
                            "error": "unknown tenant_profile keys",
                            "unknown_keys": sorted(unknown),
                            "allowed": sorted(PROFILE_KEYS),
                        }
                    ),
                    400,
                )
            month = profile.get("fiscal_year_start_month")
            if month is not None and (not isinstance(month, int) or not 1 <= month <= 12):
                return jsonify({"error": "fiscal_year_start_month must be an integer 1-12"}), 400
            merged = dict(t.tenant_profile or {})
            merged.update(profile)
            t.tenant_profile = merged

        t.updated_at = datetime.now(UTC)
        session.flush()
        return jsonify(_tenant_dict(t)), 200
