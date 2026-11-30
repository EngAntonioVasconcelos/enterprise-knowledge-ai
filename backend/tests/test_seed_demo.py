"""The demo organization's plan (C3): which document goes where."""

import json

from scripts import seed_demo_organization as seed


def test_fifteen_open_documents_and_two_confidential_ones():
    files = seed.plan(json.loads(seed.DATASET.read_text(encoding="utf-8")))
    sources = [source for source, _, _ in files]
    assert sources.count("open") == 15
    assert sources.count("confidential") == 2
    names = [name for _, name, _ in files]
    assert len(set(names)) == len(names)
    assert all(name.endswith(".txt") and "/" not in name for name in names)
    confidential = {name for source, name, _ in files if source == "confidential"}
    assert confidential == {"Tabela Salarial 2026 (confidencial).txt", "Depot Restructuring Plan (confidential).txt"}
    # Plain UTF-8 text, as an upload of a .txt file.
    assert all(data.decode("utf-8").strip() for _, _, data in files)


def test_only_the_development_database_without_production():
    assert seed.check_target(None) == "MIGRATION_DATABASE_URL is not set"
    assert "1996" in seed.check_target("postgresql+psycopg://a:b@localhost:5432/eka")
    assert seed.check_target("postgresql+psycopg://a:b@localhost:1996/eka_dev") is None
    assert seed.check_target("postgresql+psycopg://a:b@postgres:5432/eka", production=True) is None


def test_the_confidential_source_lets_in_only_owners_and_admins():
    name, settings = seed.SOURCES["confidential"]
    assert settings == {"scope": {"roles": ["owner", "admin"]}}
    assert seed.SOURCES["open"][1] == {}
