from alembic import op
import sqlalchemy as sa

revision = "20261108_01"
down_revision = None
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    document_columns = _columns("documents")
    if document_columns and "content_sha256" not in document_columns:
        op.add_column("documents", sa.Column("content_sha256", sa.String(length=64), nullable=True))

    version_columns = _columns("document_versions")
    if version_columns and "content_sha256" not in version_columns:
        op.add_column("document_versions", sa.Column("content_sha256", sa.String(length=64), nullable=True))
    if version_columns and "source_uri" not in version_columns:
        op.add_column("document_versions", sa.Column("source_uri", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    version_columns = _columns("document_versions")
    if "source_uri" in version_columns:
        op.drop_column("document_versions", "source_uri")
    if "content_sha256" in version_columns:
        op.drop_column("document_versions", "content_sha256")

    document_columns = _columns("documents")
    if "content_sha256" in document_columns:
        op.drop_column("documents", "content_sha256")
