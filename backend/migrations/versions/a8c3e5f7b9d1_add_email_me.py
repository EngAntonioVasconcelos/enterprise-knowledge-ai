"""E-mail a checked answer to oneself (ADR-009, Phase 2c).

A new action, email_me: the draft is made from a checked answer, the
person may edit it, and it is sent only when they press Send. The
recipient is always the person's own address, never one the model or a
document wrote: the outbox accepts an agent e-mail only for a confirmed
email_me action of the caller, addressed to the caller's own e-mail, and
only once (one row per action).

Revision ID: a8c3e5f7b9d1
Revises: f2a6c8d4e1b3
"""

from typing import Sequence, Union

from alembic import op


revision: str = "a8c3e5f7b9d1"
down_revision: Union[str, Sequence[str], None] = "f2a6c8d4e1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.drop_constraint("ck_agent_actions_kind", "agent_actions", type_="check")
    op.create_check_constraint(
        "ck_agent_actions_kind", "agent_actions", "kind IN ('save_report', 'email_me')"
    )
    op.drop_constraint("ck_email_outbox_kind", "email_outbox", type_="check")
    op.create_check_constraint(
        "ck_email_outbox_kind", "email_outbox", "kind IN ('invitation', 'agent_email')"
    )
    op.execute(f"""
        CREATE POLICY email_outbox_agent_insert_policy
        ON public.email_outbox
        FOR INSERT
        TO eka_runtime
        WITH CHECK (
            kind = 'agent_email'
            AND sent_at IS NULL
            AND cancelled_at IS NULL
            AND attempts = 0
            AND body IS NOT NULL
            AND app_private.has_active_membership(organization_id)
            AND EXISTS (
                SELECT 1
                FROM public.agent_actions AS a
                WHERE a.id = reference_id
                  AND a.organization_id = email_outbox.organization_id
                  AND a.user_id = {CURRENT_USER}
                  AND a.kind = 'email_me'
                  AND a.status = 'confirmed'
            )
            AND EXISTS (
                SELECT 1
                FROM public.users AS u
                WHERE u.id = {CURRENT_USER}
                  AND u.email = recipient
            )
        );
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM public.email_outbox WHERE kind = 'agent_email';
        DROP POLICY email_outbox_agent_insert_policy ON public.email_outbox;
    """)
    op.drop_constraint("ck_email_outbox_kind", "email_outbox", type_="check")
    op.create_check_constraint("ck_email_outbox_kind", "email_outbox", "kind IN ('invitation')")
    op.execute("DELETE FROM public.agent_actions WHERE kind = 'email_me'")
    op.drop_constraint("ck_agent_actions_kind", "agent_actions", type_="check")
    op.create_check_constraint("ck_agent_actions_kind", "agent_actions", "kind IN ('save_report')")
