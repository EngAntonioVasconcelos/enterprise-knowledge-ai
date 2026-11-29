"""A report the agent saved is never a source of answers (ADR-009,
migration f2a6c8d4e1b3): the next answer cites the original document, not
the report that repeats it."""

import pytest
from sqlalchemy import select

import app.connectors.file_upload  # noqa: F401  (registers the connector)
from app.models import Document
from app.services.connection_service import create_connection
from app.services.object_storage import LocalObjectStorage
from app.services.search_service import search
from app.services.sync_service import sync_connection
from app.services.upload_service import create_upload
from tests.integration import test_document_permissions as permissions


pytestmark = pytest.mark.integration

perm_db = permissions.perm_db


def test_search_leaves_saved_reports_out(perm_db, tmp_path):
    db = perm_db
    world = permissions.World(db)
    storage = LocalObjectStorage(tmp_path)
    permissions.set_organization_context(db, organization_id=world.organization)
    uploads = create_connection(
        db,
        organization_id=world.organization,
        actor_user_id=world.owner,
        provider="file_upload",
        name="Uploads",
        settings={},
    )
    db.flush()

    permissions._as_runtime(db, world.ana)
    permissions.set_organization_context(db, organization_id=world.organization)
    for name, text_, purpose in (
        ("manual.txt", "Cada colaborador tem vinte e cinco dias de ferias zorbaquilo.", "file"),
        ("relatorio.md", "Relatorio: vinte e cinco dias de ferias zorbaquilo.", "report"),
    ):
        create_upload(
            db,
            connection=uploads,
            user_id=world.ana,
            user_email=f"ana@{world.domain}",
            filename=name,
            data=text_.encode(),
            visibility="private",
            uploader_role="member",
            storage=storage,
            purpose=purpose,
        )
    db.flush()

    permissions._as_worker(db, world.organization)
    sync_connection(db, connection_id=uploads.id, storage=storage)
    db.flush()
    assert len(db.scalars(select(Document).where(Document.connection_id == uploads.id)).all()) == 2

    permissions._as_runtime(db, world.ana)
    hits = search(db, organization_id=world.organization, query="zorbaquilo", mode="keyword").hits
    # The report is in Documents, but answers come from the manual only.
    assert [hit.title for hit in hits] == ["manual.txt"]
