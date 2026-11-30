"""The demo organization (C3) is made through the API's role and row-level
security, and running it again adds nothing."""

import json

import pytest
from sqlalchemy import text

from app.core.config import settings
from scripts import seed_demo_organization as seed
from tests.integration.test_document_permissions import _user, perm_db  # noqa: F401

pytestmark = pytest.mark.integration


def _owner(db, user_id):
    db.flush()
    db.execute(text("RESET ROLE"))
    return db.execute(
        text(seed.OWNER_SQL.replace("lower(u.email) = lower(:email)", "u.id = :id")), {"id": user_id}
    ).first()


def test_seeds_once_with_the_confidential_files_apart(perm_db, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    files = seed.plan(json.loads(seed.DATASET.read_text(encoding="utf-8")))
    owner = _owner(perm_db, _user(perm_db, "owner@demo-seed.test"))

    first = seed.seed(perm_db, owner=owner, files=files)
    assert first == {"organization": 1, "sources": 2, "files": 17, "kept": 0}

    perm_db.flush()
    perm_db.execute(text("RESET ROLE"))
    rows = perm_db.execute(
        text("""
            SELECT c.name, c.settings -> 'scope' -> 'roles' AS roles, count(u.id) AS files
            FROM organizations AS o
            JOIN data_connections AS c ON c.organization_id = o.id
            JOIN file_uploads AS u ON u.connection_id = c.id AND u.status = 'active'
            WHERE o.slug = :slug
            GROUP BY c.name, c.settings
            ORDER BY c.name
        """),
        {"slug": seed.SLUG},
    ).all()
    assert [(r.name, r.roles, r.files) for r in rows] == [
        ("Confidencial (s\u00f3 administradores)", ["owner", "admin"], 2),
        ("Ficheiros enviados", None, 15),
    ]

    again = seed.seed(perm_db, owner=_owner(perm_db, owner.id), files=files)
    assert again == {"organization": 0, "sources": 0, "files": 0, "kept": 17}


def test_refuses_an_organization_of_someone_else(perm_db, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    owner = _owner(perm_db, _user(perm_db, "first@demo-seed.test"))
    seed.seed(perm_db, owner=owner, files=[])
    other = _owner(perm_db, _user(perm_db, "second@demo-seed.test"))
    with pytest.raises(SystemExit, match="is not its owner"):
        seed.seed(perm_db, owner=other, files=[])
