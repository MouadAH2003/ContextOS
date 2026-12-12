from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_provenance_migration_adds_columns_to_existing_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "existing.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE sources (id VARCHAR(36) PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE documents (id VARCHAR(36) PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE document_versions (id VARCHAR(36) PRIMARY KEY)")

    backend_path = Path(__file__).parents[1]
    config = Config(str(backend_path / "alembic.ini"))
    config.set_main_option("script_location", str(backend_path / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    inspector = inspect(engine)
    assert "content_sha256" in {column["name"] for column in inspector.get_columns("documents")}
    version_columns = {column["name"] for column in inspector.get_columns("document_versions")}
    assert {"content_sha256", "source_uri"} <= version_columns
    table_names = set(inspector.get_table_names())
    assert "document_chunks" in table_names
    assert {"chunk_embeddings", "context_packages", "context_items"} <= table_names
    assert {"validation_runs", "validation_issues"} <= table_names
    assert "position" in {column["name"] for column in inspector.get_columns("validation_issues")}
    engine.dispose()


def test_validation_migration_on_empty_sqlite_database(tmp_path: Path) -> None:
    database_path = tmp_path / "empty.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)

    backend_path = Path(__file__).parents[1]
    config = Config(str(backend_path / "alembic.ini"))
    config.set_main_option("script_location", str(backend_path / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    assert {"validation_runs", "validation_issues"} <= table_names

    command.downgrade(config, "20261122_03")
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    assert "validation_runs" not in table_names
    assert "validation_issues" not in table_names

    command.upgrade(config, "head")
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    assert {"validation_runs", "validation_issues"} <= table_names
    engine.dispose()
