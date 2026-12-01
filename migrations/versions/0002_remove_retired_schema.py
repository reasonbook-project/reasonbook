# Copyright 2026 Data Visuals LLC
# SPDX-License-Identifier: Apache-2.0
"""remove retired schema

- Drop ``pipe_regulatory_compliance``, the staging table for the removed
  CSV-upload → ingestion pipeline.
- Drop the unused tenant columns ``org_type``, ``regulator`` and
  ``asset_size_band``.
- Drop the unused decision columns ``decision_class``, ``governance`` and
  ``slip_notes``.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import reasonbook.db

revision: str = '0002'
down_revision: str | Sequence[str] | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _schema() -> str | None:
    # Column ALTERs bypass env.py's schema_translate_map, so resolve the
    # logical ``platform`` schema here: real on PostgreSQL, flat on SQLite.
    return 'platform' if op.get_bind().dialect.name == 'postgresql' else None


def upgrade() -> None:
    op.drop_column('decisions', 'slip_notes', schema=_schema())
    op.drop_column('decisions', 'governance', schema=_schema())
    op.drop_column('decisions', 'decision_class', schema=_schema())
    op.drop_column('tenants', 'asset_size_band', schema=_schema())
    op.drop_column('tenants', 'regulator', schema=_schema())
    op.drop_column('tenants', 'org_type', schema=_schema())
    op.drop_index(op.f('ix_platform_pipe_regulatory_compliance_tenant_id'), table_name='pipe_regulatory_compliance', schema='platform')
    op.drop_table('pipe_regulatory_compliance', schema='platform')


def downgrade() -> None:
    op.add_column('decisions', sa.Column('decision_class', sa.String(length=40), server_default=sa.text("'operational'"), nullable=False), schema=_schema())
    op.add_column('decisions', sa.Column('governance', sa.JSON(), nullable=True), schema=_schema())
    op.add_column('decisions', sa.Column('slip_notes', sa.JSON(), server_default=sa.text("'[]'"), nullable=False), schema=_schema())
    op.add_column('tenants', sa.Column('org_type', sa.String(length=30), nullable=True), schema=_schema())
    op.add_column('tenants', sa.Column('regulator', sa.String(length=30), nullable=True), schema=_schema())
    op.add_column('tenants', sa.Column('asset_size_band', sa.String(length=20), nullable=True), schema=_schema())
    op.create_table('pipe_regulatory_compliance',
    sa.Column('id', reasonbook.db.GUID(), nullable=False),
    sa.Column('tenant_id', sa.String(length=50), nullable=False),
    sa.Column('period_date', sa.Date(), nullable=False),
    sa.Column('period_type', sa.String(length=20), server_default=sa.text("'monthly'"), nullable=False),
    sa.Column('data', sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('source', sa.String(length=50), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'period_date', 'period_type', name='uq_pipe_regulatory_compliance_tenant_period'),
    schema='platform'
    )
    op.create_index(op.f('ix_platform_pipe_regulatory_compliance_tenant_id'), 'pipe_regulatory_compliance', ['tenant_id'], unique=False, schema='platform')
