"""Create the demo organization for the people testing EKA (C3).

"Atlantico Logistica (demo)", the invented company of the measurements
(tests/evaluation/retrieval_dataset.json): its 15 ordinary documents go to
the upload source "Ficheiros enviados", open to everyone in the
organization; its 2 confidential ones (salary bands, a restructuring plan)
to "Confidencial (so administradores)", a source whose scope lets in only
owners and admins. People testing join as members, so asking about salary
bands shows them what EKA does with a document they may not read: no
answer, no hint.

The documents go in as uploaded files, through the same service as the
API: the worker reads and indexes them as any upload. The answers to these
documents are already measured (scripts.evaluate_answers).

Running it again changes nothing that is there: the organization, the
sources and every file already uploaded are kept (by name); only what is
missing is added. It acts as the owner, through the API's role and
row-level security; the administrator account only finds the owner.
Nothing secret is printed.

Then connect the invented sales database with scripts.create_demo_connection
--organization atlantico-demo.

Development (default; the development database on port 1996), from the
backend folder:
    docker compose -f ../infrastructure/dev/docker-compose.yml run --rm backend python -m scripts.seed_demo_organization --owner-email you@example.com
Production, in infrastructure/prod, after a backup:
    docker compose --profile setup run --rm migrate python -m scripts.seed_demo_organization --production --owner-email you@example.com
"""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.context import set_identity_context, set_organization_context
from app.models.data_connection import DataConnection
from app.models.file_upload import FileUpload
from app.services.connection_service import create_connection
from app.services.organization_service import create_organization
from app.services.upload_service import create_upload

DEV_PORT = 1996
NAME = "Atl\u00e2ntico Log\u00edstica (demo)"
SLUG = "atlantico-demo"
DATASET = Path(__file__).resolve().parents[1] / "tests" / "evaluation" / "retrieval_dataset.json"
# Where each kind of document goes: the name of the source and its settings.
SOURCES = {
    "open": ("Ficheiros enviados", {}),
    "confidential": (
        "Confidencial (s\u00f3 administradores)",
        {"scope": {"roles": ["owner", "admin"]}},
    ),
}

OWNER_SQL = """
    SELECT u.id, u.email, a.issuer, a.subject
    FROM users AS u
    JOIN authentication_identities AS a ON a.user_id = u.id AND a.is_active
    WHERE lower(u.email) = lower(:email) AND u.is_active
    ORDER BY a.last_authenticated_at DESC NULLS LAST
    LIMIT 1
"""
ORGANIZATION_SQL = """
    SELECT o.id, o.name,
           EXISTS (
               SELECT 1 FROM organization_memberships AS m
               WHERE m.organization_id = o.id AND m.user_id = :user_id
                 AND m.role = 'owner' AND m.is_active
           ) AS owned
    FROM organizations AS o
    WHERE o.slug = :slug
"""


def plan(dataset: dict) -> list[tuple[str, str, bytes]]:
    """(source key, file name, bytes) for every document, in a stable order."""
    files = []
    for key in sorted(dataset["documents"]):
        document = dataset["documents"][key]
        source = "confidential" if document.get("restricted") else "open"
        name = document["title"].replace("/", "-").strip() + ".txt"
        files.append((source, name, document["text"].strip().encode("utf-8") + b"\n"))
    return files


def check_target(url: str | None, production: bool = False) -> str | None:
    """None when the target is acceptable, otherwise the reason it is not."""
    if not url:
        return "MIGRATION_DATABASE_URL is not set"
    if not production and make_url(url).port != DEV_PORT:
        return f"only the development database on port {DEV_PORT} is allowed (or --production)"
    return None


def seed(db: Session, *, owner, files: list[tuple[str, str, bytes]]) -> dict[str, int]:
    """Creates what is missing; returns how many of each thing were added.
    The caller commits."""
    added = {"organization": 0, "sources": 0, "files": 0, "kept": 0}
    found = db.execute(text(ORGANIZATION_SQL), {"slug": SLUG, "user_id": owner.id}).first()
    if found is not None and not found.owned:
        raise SystemExit(f"PAROU: {SLUG!r} exists and {owner.email} is not its owner.")

    # From here on, as the owner: the API's role and policies.
    db.execute(text("SET LOCAL ROLE eka_runtime"))
    set_identity_context(db, issuer=owner.issuer, subject=owner.subject, user_id=owner.id)
    if found is None:
        organization_id = create_organization(db, name=NAME, slug=SLUG, creator_user_id=owner.id).id
        added["organization"] = 1
    else:
        organization_id = found.id
    set_organization_context(db, organization_id=organization_id)

    sources = {}
    for key, (name, source_settings) in SOURCES.items():
        connection = db.scalar(
            select(DataConnection).where(
                DataConnection.organization_id == organization_id,
                DataConnection.name == name,
                DataConnection.status != "disconnected",
            )
        )
        if connection is None:
            connection = create_connection(
                db,
                organization_id=organization_id,
                actor_user_id=owner.id,
                provider="file_upload",
                name=name,
                settings=dict(source_settings),
            )
            added["sources"] += 1
        sources[key] = connection

    for key, filename, data in files:
        connection = sources[key]
        there = db.scalar(
            select(FileUpload.id).where(
                FileUpload.connection_id == connection.id,
                FileUpload.filename == filename,
                FileUpload.status == "active",
            )
        )
        if there is not None:
            added["kept"] += 1
            continue
        create_upload(
            db,
            connection=connection,
            user_id=owner.id,
            user_email=owner.email,
            filename=filename,
            data=data,
            visibility="organization",
            uploader_role="owner",
        )
        added["files"] += 1
    return added


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--owner-email", required=True, help="the e-mail you sign in with")
    parser.add_argument("--production", action="store_true", help="the database of infrastructure/prod")
    arguments = parser.parse_args()

    problem = check_target(settings.MIGRATION_DATABASE_URL, arguments.production)
    if problem:
        print(f"PAROU: {problem}.")
        return 1
    files = plan(json.loads(DATASET.read_text(encoding="utf-8")))

    engine = create_engine(settings.MIGRATION_DATABASE_URL)
    try:
        with Session(engine) as db:
            if not db.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar():
                print("PAROU: the administrator account of the database must be a superuser.")
                return 1
            owner = db.execute(text(OWNER_SQL), {"email": arguments.owner_email}).first()
            if owner is None:
                print("PAROU: no active account with that e-mail; sign in to EKA once first.")
                return 1
            added = seed(db, owner=owner, files=files)
            db.commit()
    finally:
        engine.dispose()
    print(
        f"Organization {NAME!r} ({SLUG}): "
        f"{'created' if added['organization'] else 'already there'}; "
        f"sources added {added['sources']}; files added {added['files']}, kept {added['kept']}."
    )
    print("The worker reads the files in the next minutes. Then: scripts.create_demo_connection --organization atlantico-demo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
