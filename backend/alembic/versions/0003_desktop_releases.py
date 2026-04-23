"""desktop release table for auto-update.

Revision ID: 0003_desktop_releases
Revises: 0002_production_modules
Create Date: 2026-04-22
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_desktop_releases"
down_revision: Union[str, None] = "0002_production_modules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "desktop_releases",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("windows_download_url", sa.String(length=1024), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_mandatory", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_desktop_releases_active_created",
        "desktop_releases",
        ["is_active", "created_at"],
    )
    op.create_unique_constraint(
        "uq_desktop_releases_version",
        "desktop_releases",
        ["version"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_desktop_releases_version", "desktop_releases", type_="unique")
    op.drop_index("ix_desktop_releases_active_created", table_name="desktop_releases")
    op.drop_table("desktop_releases")
