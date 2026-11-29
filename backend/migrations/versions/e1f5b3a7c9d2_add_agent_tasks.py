"""Scheduled tasks, their runs and alerts (ADR-009, Phase 2b).

A task is a question its owner asked to have asked again, daily or
weekly. Only the owner sees, pauses or deletes it; nobody else in the
organization, owners and admins included. Runs and alerts are private to
the owner in the same way, and an alert never holds the answer.

The scheduler runs with the runtime login and acts only as the owner of a
due task: app_private.claim_due_task hands out one at a time, moves its
next run forward in the same statement, and first stops tasks whose owner
left the organization.

Revision ID: e1f5b3a7c9d2
Revises: c4e8a2f6b9d3
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e1f5b3a7c9d2"
down_revision: Union[str, Sequence[str], None] = "c4e8a2f6b9d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWNER = f"user_id = {CURRENT_USER} AND app_private.has_active_membership(organization_id)"


def _owner_only(table: str, verbs: str) -> str:
    """Row-level security: the owner, while an active member, only."""
    statements = [
        f"REVOKE ALL ON public.{table} FROM PUBLIC;",
        f"GRANT {verbs} ON public.{table} TO eka_runtime;",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON public.{table} TO eka_rls_helper;",
        f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY;",
        f"""CREATE POLICY {table}_owner_policy ON public.{table}
            FOR ALL TO eka_runtime USING ({OWNER}) WITH CHECK ({OWNER});""",
        f"""CREATE TRIGGER trg_require_active_organization
            BEFORE INSERT ON public.{table} FOR EACH ROW
            EXECUTE FUNCTION app_private.require_active_organization();""",
    ]
    return "\n".join(statements)


def upgrade() -> None:
    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("language", sa.String(length=2), nullable=False),
        sa.Column("frequency", sa.String(length=8), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=True),
        sa.Column("hour", sa.SmallInteger(), nullable=False),
        sa.Column("time_zone", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("stopped_reason", sa.String(length=16), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_tasks"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE",
            name="fk_agent_tasks_organization_id_organizations",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE",
            name="fk_agent_tasks_user_id_users",
        ),
        sa.CheckConstraint("char_length(question) BETWEEN 1 AND 500", name="ck_agent_tasks_question"),
        sa.CheckConstraint("language IN ('pt', 'en', 'fr')", name="ck_agent_tasks_language"),
        sa.CheckConstraint(
            "(frequency = 'daily' AND weekday IS NULL) "
            "OR (frequency = 'weekly' AND weekday BETWEEN 0 AND 6)",
            name="ck_agent_tasks_schedule",
        ),
        sa.CheckConstraint("hour BETWEEN 0 AND 23", name="ck_agent_tasks_hour"),
        sa.CheckConstraint(
            "stopped_reason IS NULL OR stopped_reason IN ('membership')",
            name="ck_agent_tasks_stopped_reason",
        ),
    )
    op.create_index("ix_agent_tasks_owner", "agent_tasks", ["organization_id", "user_id"])
    op.create_index("ix_agent_tasks_due", "agent_tasks", ["enabled", "next_run_at"])

    op.create_table(
        "task_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("answer", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("language", sa.String(length=2), nullable=False),
        sa.Column("sources", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_task_runs"),
        sa.ForeignKeyConstraint(
            ["task_id"], ["agent_tasks.id"], ondelete="CASCADE",
            name="fk_task_runs_task_id_agent_tasks",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE",
            name="fk_task_runs_organization_id_organizations",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE",
            name="fk_task_runs_user_id_users",
        ),
        sa.CheckConstraint(
            "status IN ('answered', 'no_answer', 'failed')", name="ck_task_runs_status"
        ),
        sa.CheckConstraint("char_length(answer) <= 20000", name="ck_task_runs_answer"),
        sa.CheckConstraint("language IN ('pt', 'en', 'fr')", name="ck_task_runs_language"),
        sa.CheckConstraint("jsonb_typeof(sources) = 'array'", name="ck_task_runs_sources"),
    )
    op.create_index("ix_task_runs_task_created", "task_runs", ["task_id", "created_at"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE",
            name="fk_notifications_organization_id_organizations",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE",
            name="fk_notifications_user_id_users",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["agent_tasks.id"], ondelete="CASCADE",
            name="fk_notifications_task_id_agent_tasks",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["task_runs.id"], ondelete="CASCADE",
            name="fk_notifications_run_id_task_runs",
        ),
        sa.CheckConstraint(
            "kind IN ('task_done', 'task_failed')", name="ck_notifications_kind"
        ),
    )
    op.create_index(
        "ix_notifications_owner_created", "notifications", ["organization_id", "user_id", "created_at"]
    )

    op.execute(_owner_only("agent_tasks", "SELECT, INSERT, UPDATE, DELETE"))
    op.execute(_owner_only("task_runs", "SELECT, INSERT, DELETE"))
    op.execute(_owner_only("notifications", "SELECT, INSERT, UPDATE, DELETE"))

    # When a schedule runs next, in the owner's time zone: daily at the hour,
    # or weekly on the weekday (0 is Monday) at the hour, strictly after p_after.
    op.execute("""
        CREATE FUNCTION app_private.next_task_run(
            p_frequency text, p_weekday integer, p_hour integer,
            p_time_zone text, p_after timestamptz
        )
        RETURNS timestamptz
        LANGUAGE plpgsql
        STABLE
        SET search_path = pg_catalog
        AS $function$
        DECLARE
            local_after timestamp := p_after AT TIME ZONE p_time_zone;
            candidate timestamp :=
                date_trunc('day', p_after AT TIME ZONE p_time_zone)
                + make_interval(hours => p_hour);
        BEGIN
            IF p_frequency = 'weekly' THEN
                candidate := candidate + make_interval(days =>
                    ((p_weekday - (extract(isodow FROM candidate)::integer - 1)) + 7) % 7);
                IF candidate <= local_after THEN
                    candidate := candidate + interval '7 days';
                END IF;
            ELSIF candidate <= local_after THEN
                candidate := candidate + interval '1 day';
            END IF;
            RETURN candidate AT TIME ZONE p_time_zone;
        END;
        $function$;
        REVOKE ALL ON FUNCTION
            app_private.next_task_run(text, integer, integer, text, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION
            app_private.next_task_run(text, integer, integer, text, timestamptz)
            TO eka_runtime, eka_rls_helper;
    """)

    # The schedule is set by the database: on insert and when a paused task
    # starts again. Who, what and when it was made never change, and a
    # person has at most five enabled tasks in an organization.
    op.execute("""
        CREATE FUNCTION app_private.check_agent_task()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        BEGIN
            IF TG_OP = 'UPDATE' AND (
                NEW.id IS DISTINCT FROM OLD.id
                OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
                OR NEW.user_id IS DISTINCT FROM OLD.user_id
                OR NEW.question IS DISTINCT FROM OLD.question
                OR NEW.language IS DISTINCT FROM OLD.language
                OR NEW.frequency IS DISTINCT FROM OLD.frequency
                OR NEW.weekday IS DISTINCT FROM OLD.weekday
                OR NEW.hour IS DISTINCT FROM OLD.hour
                OR NEW.time_zone IS DISTINCT FROM OLD.time_zone
                OR NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'a task keeps its question and schedule'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = NEW.time_zone) THEN
                RAISE EXCEPTION 'unknown time zone' USING ERRCODE = 'check_violation';
            END IF;
            IF TG_OP = 'INSERT' OR (NEW.enabled AND NOT OLD.enabled) THEN
                NEW.next_run_at := app_private.next_task_run(
                    NEW.frequency, NEW.weekday, NEW.hour, NEW.time_zone, clock_timestamp());
                NEW.stopped_reason := NULL;
            END IF;
            IF NEW.enabled AND (TG_OP = 'INSERT' OR NOT OLD.enabled) AND (
                SELECT count(*) FROM public.agent_tasks AS t
                WHERE t.organization_id = NEW.organization_id
                  AND t.user_id = NEW.user_id
                  AND t.enabled
                  AND t.id <> NEW.id
            ) >= 5 THEN
                RAISE EXCEPTION 'at most five enabled tasks per person'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $function$;
        ALTER FUNCTION app_private.check_agent_task() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.check_agent_task() FROM PUBLIC;

        CREATE TRIGGER trg_check_agent_task
        BEFORE INSERT OR UPDATE ON public.agent_tasks
        FOR EACH ROW EXECUTE FUNCTION app_private.check_agent_task();
    """)

    # Each task created, paused, started again or deleted is audited with its
    # schedule, never its question.
    op.execute("""
        CREATE FUNCTION app_private.audit_agent_task()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        DECLARE
            row_ public.agent_tasks := CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
            what text;
        BEGIN
            what := CASE
                WHEN TG_OP = 'INSERT' THEN 'agent_task.created'
                WHEN TG_OP = 'DELETE' THEN 'agent_task.deleted'
                WHEN NEW.enabled AND NOT OLD.enabled THEN 'agent_task.resumed'
                WHEN NOT NEW.enabled AND OLD.enabled THEN 'agent_task.paused'
                ELSE NULL
            END;
            IF what IS NOT NULL THEN
                PERFORM app_private.record_audit_event(
                    row_.organization_id, what, 'agent_task', row_.id,
                    jsonb_build_object('frequency', row_.frequency,
                                       'stopped_reason', row_.stopped_reason));
            END IF;
            RETURN NULL;
        END;
        $function$;
        ALTER FUNCTION app_private.audit_agent_task() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.audit_agent_task() FROM PUBLIC;

        CREATE TRIGGER trg_audit_agent_task
        AFTER INSERT OR UPDATE OF enabled OR DELETE ON public.agent_tasks
        FOR EACH ROW EXECUTE FUNCTION app_private.audit_agent_task();
    """)

    # The scheduler's only way to act as a person: one due task at a time,
    # of an active member of an active organization, with an identity to act
    # as; its next run moves forward before the task is returned.
    op.execute("""
        CREATE FUNCTION app_private.claim_due_task()
        RETURNS TABLE (
            task_id uuid, organization_id uuid, user_id uuid,
            issuer text, subject text, question text, language text
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        BEGIN
            UPDATE public.agent_tasks AS t
            SET enabled = false, stopped_reason = 'membership'
            WHERE t.enabled
              AND NOT EXISTS (
                SELECT 1
                FROM public.organization_memberships AS m
                JOIN public.organizations AS o ON o.id = m.organization_id
                WHERE m.organization_id = t.organization_id
                  AND m.user_id = t.user_id
                  AND m.is_active
                  AND o.status = 'active'
              );

            RETURN QUERY
            WITH due AS (
                SELECT t.id
                FROM public.agent_tasks AS t
                WHERE t.enabled AND t.next_run_at <= clock_timestamp()
                ORDER BY t.next_run_at
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            ), moved AS (
                UPDATE public.agent_tasks AS t
                SET next_run_at = app_private.next_task_run(
                        t.frequency, t.weekday, t.hour, t.time_zone,
                        greatest(clock_timestamp(), t.next_run_at)),
                    last_run_at = clock_timestamp()
                FROM due
                WHERE t.id = due.id
                RETURNING t.id, t.organization_id, t.user_id, t.question, t.language
            )
            SELECT moved.id, moved.organization_id, moved.user_id,
                   i.issuer::text, i.subject::text, moved.question, moved.language::text
            FROM moved
            JOIN LATERAL (
                SELECT a.issuer, a.subject
                FROM public.authentication_identities AS a
                WHERE a.user_id = moved.user_id AND a.is_active
                ORDER BY a.last_authenticated_at DESC NULLS LAST
                LIMIT 1
            ) AS i ON true;
        END;
        $function$;
        ALTER FUNCTION app_private.claim_due_task() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.claim_due_task() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app_private.claim_due_task() TO eka_runtime;
    """)

    # Old runs and alerts go: runs follow the organization's history setting
    # (with none kept, the latest run of each task stays), alerts after 90
    # days. The worker gets a count back, never a row.
    op.execute("""
        CREATE FUNCTION app_private.purge_task_runs()
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        DECLARE
            removed integer;
            alerts integer;
        BEGIN
            DELETE FROM public.task_runs AS r
            USING public.organizations AS o
            WHERE o.id = r.organization_id
              AND (
                (o.history_retention_days > 0
                 AND r.created_at < clock_timestamp()
                     - make_interval(days => o.history_retention_days))
                OR (o.history_retention_days = 0 AND EXISTS (
                    SELECT 1 FROM public.task_runs AS newer
                    WHERE newer.task_id = r.task_id
                      AND newer.created_at > r.created_at))
              );
            GET DIAGNOSTICS removed = ROW_COUNT;
            DELETE FROM public.notifications AS n
            WHERE n.created_at < clock_timestamp() - interval '90 days';
            GET DIAGNOSTICS alerts = ROW_COUNT;
            RETURN removed + alerts;
        END;
        $function$;
        ALTER FUNCTION app_private.purge_task_runs() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.purge_task_runs() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app_private.purge_task_runs() TO eka_worker;
    """)


def downgrade() -> None:
    op.execute("""
        DROP FUNCTION app_private.purge_task_runs();
        DROP FUNCTION app_private.claim_due_task();
        DROP TRIGGER trg_audit_agent_task ON public.agent_tasks;
        DROP FUNCTION app_private.audit_agent_task();
        DROP TRIGGER trg_check_agent_task ON public.agent_tasks;
        DROP FUNCTION app_private.check_agent_task();
        DROP FUNCTION app_private.next_task_run(text, integer, integer, text, timestamptz);
    """)
    op.drop_index("ix_notifications_owner_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_task_runs_task_created", table_name="task_runs")
    op.drop_table("task_runs")
    op.drop_index("ix_agent_tasks_due", table_name="agent_tasks")
    op.drop_index("ix_agent_tasks_owner", table_name="agent_tasks")
    op.drop_table("agent_tasks")
