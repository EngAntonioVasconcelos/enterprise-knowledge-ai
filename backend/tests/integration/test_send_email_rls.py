"""E-mail to colleagues and contacts (migration b6d4f8a2c5e7): the outbox
takes a send_email only to an address the confirmed action keeps, and only
to a member or an allowed domain; the access check never reports documents
the caller cannot read; the audit log keeps the domains, never addresses."""

import json

import pytest
from sqlalchemy import select, text

from app.models import AuditEvent, EmailOutbox
from app.services import action_service, email_compose
from app.services.document_permission_service import SourcePermission
from tests.integration import test_agent_email_rls as mail
from tests.integration import test_document_permissions as permissions


pytestmark = pytest.mark.integration

perm_db = permissions.perm_db
_as_runtime = permissions._as_runtime
_refused = permissions._refused


@pytest.fixture
def world(perm_db):
    return permissions.World(perm_db)


def _confirmed(db, world, action_id, recipients, via="eka"):
    db.execute(
        text(
            "UPDATE agent_actions SET status = 'confirmed', decided_at = now(), "
            "arguments = jsonb_build_object('recipients', CAST(:r AS jsonb), 'via', CAST(:via AS text)) "
            "WHERE id = :id"
        ),
        {"id": action_id, "r": json.dumps(recipients), "via": via},
    )


def _allow_domain(db, world, domain):
    db.execute(text("RESET ROLE"))
    db.execute(
        text("UPDATE organizations SET email_domains = ARRAY[:d] WHERE id = :o"),
        {"d": domain, "o": world.organization},
    )


def test_the_access_check_counts_only_the_callers_own_documents(perm_db, world):
    db = perm_db
    only_ana = world.document(db, [SourcePermission("user", f"ana@{world.domain}")])
    only_rui = world.document(db, [SourcePermission("user", f"rui@{world.domain}")])
    everyone = world.document(db, [SourcePermission("organization")])

    _as_runtime(db, world.ana)
    rows = db.execute(
        text(
            "SELECT requested, user_id, missing_documents FROM app_private.email_recipients("
            "CAST(:o AS uuid), CAST(:r AS text[]), CAST(:d AS uuid[]))"
        ),
        {
            "o": str(world.organization),
            "r": [f"RUI@{world.domain}", str(world.owner), world.outsider_email],
            "d": [str(only_ana), str(only_rui), str(everyone)],
        },
    ).all()
    found = {row.requested: (row.user_id, row.missing_documents) for row in rows}
    # rui may not open ana's document; his own document is not ana's to report.
    assert found[f"RUI@{world.domain}"] == (world.rui, 1)
    assert found[str(world.owner)] == (world.owner, 1)
    # Not a member: nothing about them.
    assert found[world.outsider_email] == (None, None)


def test_the_check_refuses_a_colleague_who_may_not_open_a_source(perm_db, world):
    db = perm_db
    only_ana = world.document(db, [SourcePermission("user", f"ana@{world.domain}")])
    _as_runtime(db, world.ana)
    checked = email_compose.check_recipients(
        db,
        organization_id=world.organization,
        user_email=f"ana@{world.domain}",
        role="member",
        values=[f"rui@{world.domain}"],
        arguments={"sources": [{"document_id": str(only_ana), "title": "T", "snippet": ""}]},
    )
    assert [(r.kind, r.missing_sources, r.blocked) for r in checked] == [
        ("member", 1, "no_access")
    ]


def test_the_outbox_takes_only_kept_recipients_members_and_allowed_domains(perm_db, world):
    db = perm_db
    action = mail._propose(db, world, world.ana).id
    _as_runtime(db, world.ana)
    _confirmed(db, world, action, [f"rui@{world.domain}", "joana@parceiro.test"])

    with db.begin_nested():
        db.execute(mail._row(world, action, f"rui@{world.domain}"))
    # A member, but not chosen.
    _refused(db, mail._row(world, action, f"owner@{world.domain}"), "row-level security")
    # Chosen, but outside and not allowed.
    _refused(db, mail._row(world, action, "joana@parceiro.test"), "row-level security")
    _refused(db, mail._row(world, action, "x@evil.test"), "row-level security")

    _allow_domain(db, world, "parceiro.test")
    _as_runtime(db, world.ana)
    with db.begin_nested():
        db.execute(mail._row(world, action, "joana@parceiro.test"))
    # Each recipient once.
    _refused(db, mail._row(world, action, "joana@parceiro.test"), "uq_email_outbox_reference")


def test_an_e_mail_left_through_the_persons_program_reaches_no_outbox(perm_db, world):
    db = perm_db
    action = mail._propose(db, world, world.ana).id
    _as_runtime(db, world.ana)
    _confirmed(db, world, action, [f"rui@{world.domain}"], via="mailto")
    _refused(db, mail._row(world, action, f"rui@{world.domain}"), "row-level security")


def test_the_audit_keeps_domains_and_never_addresses(perm_db, world):
    db = perm_db
    action = mail._propose(db, world, world.ana)
    _as_runtime(db, world.ana)
    done = action_service.confirm(
        db,
        organization_id=world.organization,
        action_id=action.id,
        user_id=world.ana,
        user_email=f"ana@{world.domain}",
        role="member",
        recipients=[f"rui@{world.domain}"],
        via="mailto",
    )
    assert done.status == "done"
    db.flush()
    db.execute(text("RESET ROLE"))
    confirmed = db.scalars(
        select(AuditEvent).where(
            AuditEvent.target_id == action.id, AuditEvent.action == "agent_action.confirmed"
        )
    ).one()
    details = confirmed.details
    assert details["domains"] == [world.domain]
    assert details["via"] == "mailto" and details["recipients"] == 1
    assert "rui@" not in str(details)
    assert db.scalars(select(EmailOutbox).where(EmailOutbox.reference_id == action.id)).all() == []
