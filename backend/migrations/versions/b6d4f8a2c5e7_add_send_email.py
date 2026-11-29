"""E-mail with context to colleagues and contacts (ADR-009, Phase 2d).

A new action, send_email: the agent writes a professional e-mail from a
checked answer, and the person chooses who receives it. The database
keeps the rules that matter most:

- the outbox takes an agent e-mail of a send_email action only when that
  action of the caller is confirmed, only to an address the person chose
  (kept in the action), and only to an active member of the organization
  or an address in a domain the owners and admins allowed
  (organizations.email_domains, empty by default: nobody outside);
- one row per recipient: the outbox key becomes (reference, kind,
  recipient), so each recipient gets it once;
- app_private.email_recipients tells, for each address or member id the
  person chose, whether it is a member and how many of the person's
  sources that member may not open; it never reports documents the
  person cannot read themselves;
- the audit log of a confirmed e-mail records the recipients' domains
  and how it left (the platform or the person's own e-mail), never the
  addresses or the text.

Revision ID: b6d4f8a2c5e7
Revises: a8c3e5f7b9d1
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "b6d4f8a2c5e7"
down_revision: Union[str, Sequence[str], None] = "a8c3e5f7b9d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"

AUDIT_KIND_ONLY = """
        CREATE OR REPLACE FUNCTION app_private.audit_agent_action()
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
"""


def upgrade() -> None:
    op.drop_constraint("ck_agent_actions_kind", "agent_actions", type_="check")
    op.create_check_constraint(
        "ck_agent_actions_kind",
        "agent_actions",
        "kind IN ('save_report', 'email_me', 'send_email')",
    )

    op.add_column(
        "organizations",
        sa.Column(
            "email_domains",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_organizations_email_domains",
        "organizations",
        "cardinality(email_domains) <= 20",
    )

    op.drop_constraint("uq_email_outbox_reference", "email_outbox", type_="unique")
    op.create_unique_constraint(
        "uq_email_outbox_reference", "email_outbox", ["reference_id", "kind", "recipient"]
    )

    op.execute(f"""
        CREATE FUNCTION app_private.email_recipient_allowed(
            p_organization_id uuid,
            p_email text
        )
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
            SELECT app_private.has_active_membership(p_organization_id)
               AND (
                   EXISTS (
                       SELECT 1
                       FROM public.organization_memberships AS m
                       JOIN public.users AS u ON u.id = m.user_id
                       WHERE m.organization_id = p_organization_id
                         AND m.is_active
                         AND u.is_active
                         AND lower(u.email::text) = lower(p_email)
                   )
                   OR EXISTS (
                       SELECT 1
                       FROM public.organizations AS o
                       WHERE o.id = p_organization_id
                         -- chr(64) is the at sign: the address's domain.
                         AND lower(split_part(p_email, chr(64), 2))
                             = ANY (o.email_domains)
                   )
               );
        $function$;

        ALTER FUNCTION app_private.email_recipient_allowed(uuid, text)
            OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.email_recipient_allowed(uuid, text)
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app_private.email_recipient_allowed(uuid, text)
            TO eka_runtime;

        CREATE FUNCTION app_private.email_recipients(
            p_organization_id uuid,
            p_recipients text[],
            p_document_ids uuid[]
        )
        RETURNS TABLE (
            requested text,
            user_id uuid,
            email text,
            full_name text,
            role text,
            missing_documents integer
        )
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
            WITH caller AS (
                SELECT {CURRENT_USER} AS id
            ),
            readable AS (
                -- Only the caller's own documents: never an oracle for others.
                SELECT DISTINCT a.document_id
                FROM public.document_access AS a, caller
                WHERE a.user_id = caller.id
                  AND a.document_id = ANY (p_document_ids)
            ),
            member AS (
                SELECT r.requested, u.id AS user_id, u.email::text AS email,
                       u.full_name::text AS full_name, m.role::text AS role
                FROM unnest(p_recipients) AS r(requested)
                JOIN public.users AS u
                  ON lower(u.email::text) = lower(r.requested)
                  OR u.id::text = lower(r.requested)
                JOIN public.organization_memberships AS m
                  ON m.user_id = u.id
                 AND m.organization_id = p_organization_id
                 AND m.is_active
                WHERE u.is_active
            )
            SELECT r.requested, mb.user_id, mb.email, mb.full_name, mb.role,
                   CASE WHEN mb.user_id IS NULL THEN NULL ELSE (
                       SELECT count(*)::integer
                       FROM readable AS d
                       WHERE NOT EXISTS (
                           SELECT 1
                           FROM public.document_access AS x
                           WHERE x.document_id = d.document_id
                             AND x.user_id = mb.user_id
                       )
                   ) END
            FROM unnest(p_recipients) AS r(requested)
            LEFT JOIN member AS mb ON mb.requested = r.requested
            WHERE cardinality(p_recipients) <= 10
              AND app_private.has_authenticated_context()
              AND EXISTS (
                  SELECT 1
                  FROM public.organization_memberships AS c, caller
                  WHERE c.organization_id = p_organization_id
                    AND c.user_id = caller.id
                    AND c.is_active
                    AND c.role IN ('owner', 'admin', 'member')
              );
        $function$;

        ALTER FUNCTION app_private.email_recipients(uuid, text[], uuid[])
            OWNER TO eka_rls_helper;
        REVOKE ALL ON FUNCTION app_private.email_recipients(uuid, text[], uuid[])
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app_private.email_recipients(uuid, text[], uuid[])
            TO eka_runtime;

        CREATE POLICY email_outbox_send_email_insert_policy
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
            AND app_private.email_recipient_allowed(organization_id, recipient)
            AND EXISTS (
                SELECT 1
                FROM public.agent_actions AS a
                WHERE a.id = reference_id
                  AND a.organization_id = email_outbox.organization_id
                  AND a.user_id = {CURRENT_USER}
                  AND a.kind = 'send_email'
                  AND a.status = 'confirmed'
                  AND a.arguments->>'via' = 'eka'
                  AND jsonb_typeof(a.arguments->'recipients') = 'array'
                  AND a.arguments->'recipients' ? recipient
            )
        );

        CREATE OR REPLACE FUNCTION app_private.audit_agent_action()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
        DECLARE
            details jsonb := jsonb_build_object('kind', NEW.kind);
        BEGIN
            -- A confirmed e-mail: the recipients' domains and how it left,
            -- never the addresses or the text.
            IF NEW.kind = 'send_email' AND NEW.status = 'confirmed'
               AND jsonb_typeof(NEW.arguments->'recipients') = 'array'
            THEN
                details := details || jsonb_build_object(
                    'via', NEW.arguments->>'via',
                    'recipients', jsonb_array_length(NEW.arguments->'recipients'),
                    'domains', (
                        SELECT coalesce(jsonb_agg(DISTINCT lower(split_part(r, chr(64), 2))), '[]'::jsonb)
                        FROM jsonb_array_elements_text(NEW.arguments->'recipients') AS r
                    )
                );
            END IF;
            PERFORM app_private.record_audit_event(
                NEW.organization_id, 'agent_action.' || NEW.status,
                'agent_action', NEW.id, details
            );
            RETURN NEW;
        END;
        $function$;
    """)


def downgrade() -> None:
    op.execute(AUDIT_KIND_ONLY)
    op.execute("""
        DROP POLICY email_outbox_send_email_insert_policy ON public.email_outbox;
        DROP FUNCTION app_private.email_recipients(uuid, text[], uuid[]);
        DROP FUNCTION app_private.email_recipient_allowed(uuid, text);
        DELETE FROM public.email_outbox AS o
        USING public.agent_actions AS a
        WHERE o.kind = 'agent_email' AND a.id = o.reference_id AND a.kind = 'send_email';
        DELETE FROM public.agent_actions WHERE kind = 'send_email';
    """)
    op.drop_constraint("uq_email_outbox_reference", "email_outbox", type_="unique")
    op.create_unique_constraint(
        "uq_email_outbox_reference", "email_outbox", ["reference_id", "kind"]
    )
    op.drop_constraint("ck_organizations_email_domains", "organizations", type_="check")
    op.drop_column("organizations", "email_domains")
    op.drop_constraint("ck_agent_actions_kind", "agent_actions", type_="check")
    op.create_check_constraint(
        "ck_agent_actions_kind", "agent_actions", "kind IN ('save_report', 'email_me')"
    )
