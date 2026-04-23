"""add release hashes and android fields.

Revision ID: 0005_release_hashes_and_android
Revises: 0004_message_replies
Create Date: 2026-04-22
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_release_hashes_and_android"
down_revision: Union[str, None] = "0004_message_replies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "desktop_releases",
        sa.Column("windows_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "desktop_releases",
        sa.Column("android_download_url", sa.String(length=1024), nullable=False, server_default=""),
    )
    op.add_column(
        "desktop_releases",
        sa.Column("android_sha256", sa.String(length=64), nullable=False, server_default=""),
    )

    conn = op.get_bind()
    conn.execute(sa.text("UPDATE desktop_releases SET windows_sha256 = '' WHERE windows_sha256 IS NULL"))

    op.alter_column(
        "desktop_releases",
        "windows_sha256",
        existing_type=sa.String(length=64),
        nullable=False,
        server_default="",
    )


def downgrade() -> None:
    op.drop_column("desktop_releases", "android_sha256")
    op.drop_column("desktop_releases", "android_download_url")
    op.drop_column("desktop_releases", "windows_sha256")
