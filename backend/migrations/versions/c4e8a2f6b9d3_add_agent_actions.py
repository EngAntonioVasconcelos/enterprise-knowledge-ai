"""Agent actions: the agent proposes, the person confirms (ADR-009, Phase 2a).

One row per proposal. Only the person it was made for can see, confirm or
cancel it; nobody else in the organization, owners and admins included.
The database allows only these status changes, so a double click or a
retried request runs an action once:

    proposed  -> confirmed (before it expires), cancelled or expired
    confirmed -> done or failed

Every status is recorded in the audit log with the kind of action, never
its content. The worker deletes proposals that expired and finished rows
after 30 days; it cannot read them.

Revision ID: c4e8a2f6b9d3
Revises: d9a3f6c2e8b1
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c4e8a2f6b9d3"
down_revision: Union[str, Sequence[str], None] = "d9a3f6c2e8b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "agent_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'proposed'"),
            nullable=False,
        ),
        sa.Column(
            "arguments",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("preview", sa.String(length=300), nullable=False),
        sa.Column("result_upload_id", sa.Uuid(), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_agent_actions"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
            name="fk_agent_actions_organization_id_organizations",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
            name="fk_agent_actions_user_id_users",
        ),
        sa.ForeignKeyConstraint(
            ["result_upload_id"],
            ["file_uploads.id"],
            ondelete="SET NULL",
            name="fk_agent_actions_result_upload_id_file_uploads",
        ),
        sa.CheckConstraint(
            "kind IN ('save_report')",
            name="ck_agent_actions_kind",
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'confirmed', 'done', 'failed', "
            "'cancelled', 'expired')",
            name="ck_agent_actions_status",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(arguments) = 'object'",
            name="ck_agent_actions_arguments",
        ),
        sa.CheckConstraint(
            "octet_length(arguments::text) <= 200000",
            name="ck_agent_actions_arguments_size",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_agent_actions_expiry",
        ),
    )
    op.create_index(
        "ix_agent_actions_owner_created",
        "agent_actions",
        ["organization_id", "user_id", "created_at"],
    )
    op.create_index(
        "ix_agent_actions_expires", "agent_actions", ["status", "expires_at"]
    )

    # The person a proposal was made for is its only reader and the only
    # one who decides it. Nothing is ever deleted by the application.
    op.execute(f"""
        REVOKE ALL ON public.agent_actions FROM PUBLIC;

        GRANT SELECT, INSERT, UPDATE ON public.agent_actions TO eka_runtime;
        GRANT SELECT, DELETE ON public.agent_actions TO eka_rls_helper;

        ALTER TABLE public.agent_actions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.agent_actions FORCE ROW LEVEL SECURITY;

        CREATE POLICY agent_actions_select_policy
        ON public.agent_actions
        FOR SELECT
        TO eka_runtime
        USING (
            user_id = {CURRENT_USER}
            AND app_private.has_active_membership(organization_id)
        );

        CREATE POLICY agent_actions_insert_policy
        ON public.agent_actions
        FOR INSERT
        TO eka_runtime
        WITH CHECK (
            user_id = {CURRENT_USER}
            AND app_private.has_active_membership(organization_id)
            AND status = 'proposed'
        );

        CREATE POLICY agent_actions_update_policy
        ON public.agent_actions
        FOR UPDATE
        TO eka_runtime
        USING (
            user_id = {CURRENT_USER}
            AND app_private.has_active_membership(organization_id)
        )
        WITH CHECK (
            user_id = {CURRENT_USER}
            AND app_private.has_active_membership(organization_id)
        );

        CREATE TRIGGER trg_require_active_organization
        BEFORE INSERT ON public.agent_actions
        FOR EACH ROW
        EXECUTE FUNCTION app_private.require_active_organization();
    """)

    # Only the allowed status changes; who, what and when it was made never
    # change; a proposal is confirmed only before it expires.
    op.execute("""
        CREATE FUNCTION app_private.check_agent_action_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $function$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
               OR NEW.user_id IS DISTINCT FROM OLD.user_id
               OR NEW.kind IS DISTINCT FROM OLD.kind
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
            THEN
                RAISE EXCEPTION 'an agent action keeps who, what and when'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NOT (
                (OLD.status = 'proposed'
                    AND NEW.status IN ('confirmed', 'cancelled', 'expired'))
                OR (OLD.status = 'confirmed'
                    AND NEW.status IN ('done', 'failed'))
            ) THEN
                RAISE EXCEPTION 'agent action cannot go from % to %',
                    OLD.status, NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.status = 'confirmed' AND OLD.expires_at <= clock_timestamp()
            THEN
                RAISE EXCEPTION 'agent action expired'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $function$;

        REVOKE ALL ON FUNCTION app_private.check_agent_action_change()
            FROM PUBLIC;

        CREATE TRIGGER trg_check_agent_action_change
        BEFORE UPDATE ON public.agent_actions
        FOR EACH ROW
        EXECUTE FUNCTION app_private.check_agent_action_change();
    """)

    # Each status in the audit log: the kind, never the content.
    op.execute("""
        CREATE FUNCTION app_private.audit_agent_action()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        BEGIN
            PERFORM app_private.record_audit_event(
                NEW.organization_id, 'agent_action.' || NEW.status,
                'agent_action', NEW.id,
                jsonb_build_object('kind', NEW.kind)
            );
            RETURN NEW;
        END;
        $function$;

        ALTER FUNCTION app_private.audit_agent_action() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.audit_agent_action() FROM PUBLIC;

        CREATE TRIGGER trg_audit_agent_action_insert
        AFTER INSERT ON public.agent_actions
        FOR EACH ROW
        EXECUTE FUNCTION app_private.audit_agent_action();

        CREATE TRIGGER trg_audit_agent_action_status
        AFTER UPDATE OF status ON public.agent_actions
        FOR EACH ROW
        EXECUTE FUNCTION app_private.audit_agent_action();
    """)

    # The worker deletes expired proposals (they hold an answer) and
    # finished rows after 30 days. It only gets a count back.
    op.execute("""
        CREATE FUNCTION app_private.purge_agent_actions()
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        DECLARE
            removed integer;
        BEGIN
            DELETE FROM public.agent_actions AS a
            WHERE (a.status = 'proposed' AND a.expires_at < clock_timestamp())
               OR a.created_at < clock_timestamp() - interval '30 days';
            GET DIAGNOSTICS removed = ROW_COUNT;
            RETURN removed;
        END;
        $function$;

        ALTER FUNCTION app_private.purge_agent_actions() OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.purge_agent_actions() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app_private.purge_agent_actions()
            TO eka_worker;
    """)


def downgrade() -> None:
    op.execute("""
        DROP FUNCTION app_private.purge_agent_actions();
        DROP TRIGGER trg_audit_agent_action_status ON public.agent_actions;
        DROP TRIGGER trg_audit_agent_action_insert ON public.agent_actions;
        DROP FUNCTION app_private.audit_agent_action();
        DROP TRIGGER trg_check_agent_action_change ON public.agent_actions;
        DROP FUNCTION app_private.check_agent_action_change();
    """)
    op.drop_index("ix_agent_actions_expires", table_name="agent_actions")
    op.drop_index("ix_agent_actions_owner_created", table_name="agent_actions")
    op.drop_table("agent_actions")
