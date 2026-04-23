"""production modules: defects, scheme changes, daily reports.

Revision ID: 0002_production_modules
Revises: 0001_initial
Create Date: 2026-04-22
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_production_modules"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "defects",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workshop", sa.String(128), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.Column(
            "photo_file_id",
            sa.BigInteger(),
            sa.ForeignKey("files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_defects_status_created", "defects", ["status", "created_at"])
    op.create_index("ix_defects_workshop", "defects", ["workshop"])
    op.create_index("ix_defects_author_id", "defects", ["author_id"])

    op.create_table(
        "defect_comments",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "defect_id",
            sa.BigInteger(),
            sa.ForeignKey("defects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "author_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status_change", sa.String(16), nullable=True),
        sa.Column(
            "screenshot_file_id",
            sa.BigInteger(),
            sa.ForeignKey("files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_defect_comments_defect_id", "defect_comments", ["defect_id"])

    op.create_table(
        "scheme_changes",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "constructor_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("scheme_link", sa.String(1024), nullable=True),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "current_file_id",
            sa.BigInteger(),
            sa.ForeignKey("files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approval_status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("workshop", sa.String(128), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_scheme_changes_status_created",
        "scheme_changes",
        ["approval_status", "created_at"],
    )
    op.create_index("ix_scheme_changes_constructor_id", "scheme_changes", ["constructor_id"])

    op.create_table(
        "scheme_versions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "scheme_id",
            sa.BigInteger(),
            sa.ForeignKey("scheme_changes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "file_id",
            sa.BigInteger(),
            sa.ForeignKey("files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "uploaded_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_scheme_versions_scheme", "scheme_versions", ["scheme_id", "version_number"])

    op.create_table(
        "daily_reports",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "employee_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("tasks", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_daily_reports_employee_date",
        "daily_reports",
        ["employee_id", "report_date"],
    )
    op.create_index("ix_daily_reports_status", "daily_reports", ["status"])


def downgrade() -> None:
    op.drop_index("ix_daily_reports_status", table_name="daily_reports")
    op.drop_index("ix_daily_reports_employee_date", table_name="daily_reports")
    op.drop_table("daily_reports")
    op.drop_index("ix_scheme_versions_scheme", table_name="scheme_versions")
    op.drop_table("scheme_versions")
    op.drop_index("ix_scheme_changes_constructor_id", table_name="scheme_changes")
    op.drop_index("ix_scheme_changes_status_created", table_name="scheme_changes")
    op.drop_table("scheme_changes")
    op.drop_index("ix_defect_comments_defect_id", table_name="defect_comments")
    op.drop_table("defect_comments")
    op.drop_index("ix_defects_author_id", table_name="defects")
    op.drop_index("ix_defects_workshop", table_name="defects")
    op.drop_index("ix_defects_status_created", table_name="defects")
    op.drop_table("defects")
