"""The Alembic migrations must build exactly the schema the models declare."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from opsweave.persistence.models import Base


def test_migrations_match_the_models_and_can_be_reversed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    monkeypatch.setenv("OPSWEAVE_DATABASE_URL", url)
    # Built without the ini file so its logging setup cannot disable other tests' loggers.
    config = Config()
    config.set_main_option("script_location", "src/opsweave/persistence/migrations")

    command.upgrade(config, "head")
    engine = create_engine(url)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []

    command.downgrade(config, "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()


def test_migrations_match_the_models_on_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    pg_url = os.getenv("OPSWEAVE_TEST_POSTGRES_URL", "").strip()
    if not pg_url:
        pytest.skip("OPSWEAVE_TEST_POSTGRES_URL not set")
    monkeypatch.setenv("OPSWEAVE_DATABASE_URL", pg_url)
    config = Config()
    config.set_main_option("script_location", "src/opsweave/persistence/migrations")

    command.upgrade(config, "head")
    engine = create_engine(pg_url)
    try:
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        command.downgrade(config, "base")
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    finally:
        engine.dispose()
