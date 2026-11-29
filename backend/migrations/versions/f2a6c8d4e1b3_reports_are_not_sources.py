"""Reports the agent saved are never sources of answers (ADR-009, Phase 2a).

A saved report repeats a checked answer. Used as a source, the next answer
would cite the report instead of the original document: a circular
citation that keeps an old answer alive after the document changes. Each
upload now says what it is (purpose: file or report); search leaves
reports out. They stay in Documents, private to their author.

Uploads that an agent action saved are marked as reports here.

Revision ID: f2a6c8d4e1b3
Revises: e1f5b3a7c9d2
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2a6c8d4e1b3"
down_revision: Union[str, Sequence[str], None] = "e1f5b3a7c9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "file_uploads",
        sa.Column("purpose", sa.String(length=8), server_default=sa.text("'file'"), nullable=False),
    )
    op.create_check_constraint(
        "ck_file_uploads_purpose", "file_uploads", "purpose IN ('file', 'report')"
    )
    # Reports saved before this column existed (the protect trigger refuses
    # changes to deleted uploads, so only live ones).
    op.execute("""
        UPDATE public.file_uploads AS u
        SET purpose = 'report'
        FROM public.agent_actions AS a
        WHERE a.result_upload_id = u.id
          AND a.kind = 'save_report'
          AND u.status = 'active'
    """)


def downgrade() -> None:
    op.drop_constraint("ck_file_uploads_purpose", "file_uploads", type_="check")
    op.drop_column("file_uploads", "purpose")
