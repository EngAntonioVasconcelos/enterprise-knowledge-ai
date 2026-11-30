"""Feedback on answers: useful or not, with a reason and a comment (AL50).

One row per answer, given by the person who got it. It hangs on the
answer's anonymous event (answer_events), so the dashboard can count it the
same way: never who asked.

- The person writes and changes their own feedback, for an answer of their
  organization from the last 7 days (a trigger checks the event).
- Owners and admins read it only through app_private.answer_feedback_report,
  which never returns who gave it. The question and the answer are there
  only when the person chose to share them.
- It goes when its event goes (365 days, purge_old_answer_events).

Revision ID: c3e7a9b1d5f2
Revises: b6d4f8a2c5e7
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "c3e7a9b1d5f2"
down_revision: Union[str, Sequence[str], None] = "b6d4f8a2c5e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "answer_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("answer_event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rating", sa.String(length=4), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("shared_question", sa.Text(), nullable=True),
        sa.Column("shared_answer", sa.Text(), nullable=True),
        sa.Column(
            "given_on", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
            name="fk_answer_feedback_organization_id_organizations",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
            name="fk_answer_feedback_user_id_users",
        ),
        sa.ForeignKeyConstraint(
            ["answer_event_id"],
            ["answer_events.id"],
            ondelete="CASCADE",
            name="fk_answer_feedback_answer_event_id_answer_events",
        ),
        sa.UniqueConstraint("answer_event_id", name="uq_answer_feedback_answer_event_id"),
        sa.CheckConstraint("rating IN ('up', 'down')", name="ck_answer_feedback_rating"),
        sa.CheckConstraint(
            "reason IS NULL OR (rating = 'down' AND reason IN "
            "('wrong', 'incomplete', 'sources', 'language', 'other'))",
            name="ck_answer_feedback_reason",
        ),
        sa.CheckConstraint(
            "comment IS NULL OR length(comment) BETWEEN 1 AND 500",
            name="ck_answer_feedback_comment",
        ),
        sa.CheckConstraint(
            "(shared_question IS NULL) = (shared_answer IS NULL) "
            "AND (shared_question IS NULL OR length(shared_question) BETWEEN 1 AND 500) "
            "AND (shared_answer IS NULL OR length(shared_answer) BETWEEN 1 AND 4000)",
            name="ck_answer_feedback_shared",
        ),
    )
    op.create_index(
        "ix_answer_feedback_organization_day",
        "answer_feedback",
        ["organization_id", "given_on"],
    )

    op.execute(f"""
        GRANT SELECT, INSERT, UPDATE ON public.answer_feedback TO eka_runtime;
        GRANT SELECT ON public.answer_feedback TO eka_rls_helper;
        ALTER TABLE public.answer_feedback ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.answer_feedback FORCE ROW LEVEL SECURITY;

        -- Only the person's own feedback, in an organization they belong to.
        CREATE POLICY answer_feedback_own_select_policy
        ON public.answer_feedback FOR SELECT TO eka_runtime
        USING (user_id = {CURRENT_USER} AND app_private.has_active_membership(organization_id));

        CREATE POLICY answer_feedback_own_insert_policy
        ON public.answer_feedback FOR INSERT TO eka_runtime
        WITH CHECK (
            user_id = {CURRENT_USER}
            AND app_private.has_active_membership(organization_id)
            AND given_on = CURRENT_DATE
        );

        CREATE POLICY answer_feedback_own_update_policy
        ON public.answer_feedback FOR UPDATE TO eka_runtime
        USING (user_id = {CURRENT_USER} AND app_private.has_active_membership(organization_id))
        WITH CHECK (user_id = {CURRENT_USER} AND given_on = CURRENT_DATE);

        -- The answer is of the same organization and at most 7 days old; the
        -- answer, the organization and the person never change afterwards.
        CREATE FUNCTION app_private.check_answer_feedback()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        BEGIN
            IF TG_OP = 'UPDATE' AND (
                NEW.answer_event_id <> OLD.answer_event_id
                OR NEW.organization_id <> OLD.organization_id
                OR NEW.user_id <> OLD.user_id
            ) THEN
                RAISE EXCEPTION 'feedback belongs to one answer and one person'
                    USING ERRCODE = '23514';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM public.answer_events AS e
                WHERE e.id = NEW.answer_event_id
                  AND e.organization_id = NEW.organization_id
                  AND e.answered_on >= CURRENT_DATE - 7
            ) THEN
                RAISE EXCEPTION 'no recent answer to give feedback on'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $function$;

        ALTER FUNCTION app_private.check_answer_feedback() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.check_answer_feedback() FROM PUBLIC;

        CREATE TRIGGER trg_check_answer_feedback
        BEFORE INSERT OR UPDATE ON public.answer_feedback
        FOR EACH ROW EXECUTE FUNCTION app_private.check_answer_feedback();

        -- For owners and admins: the feedback of the last days, never who
        -- gave it. The question and the answer only when shared.
        CREATE FUNCTION app_private.answer_feedback_report(
            p_organization_id uuid,
            p_since date
        )
        RETURNS TABLE (
            rating text,
            reason text,
            comment text,
            shared_question text,
            shared_answer text,
            given_on date
        )
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
            SELECT f.rating::text, f.reason::text, f.comment, f.shared_question,
                   f.shared_answer, f.given_on
            FROM public.answer_feedback AS f
            WHERE f.organization_id = p_organization_id
              AND f.given_on >= p_since
              AND app_private.can_manage_organization(p_organization_id)
            ORDER BY f.given_on DESC, f.id;
        $function$;

        ALTER FUNCTION app_private.answer_feedback_report(uuid, date) OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.answer_feedback_report(uuid, date) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app_private.answer_feedback_report(uuid, date) TO eka_runtime;
    """)


def downgrade() -> None:
    op.execute("""
        DROP FUNCTION app_private.answer_feedback_report(uuid, date);
        DROP TRIGGER trg_check_answer_feedback ON public.answer_feedback;
        DROP FUNCTION app_private.check_answer_feedback();
    """)
    op.drop_index("ix_answer_feedback_organization_day", table_name="answer_feedback")
    op.drop_table("answer_feedback")
