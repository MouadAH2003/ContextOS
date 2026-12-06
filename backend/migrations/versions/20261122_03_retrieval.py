from alembic import op
import sqlalchemy as sa

revision = "20261122_03"
down_revision = "20261122_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())

    if "chunk_embeddings" not in inspector.get_table_names():
        op.create_table(
            "chunk_embeddings",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("chunk_id", sa.String(length=36), nullable=False),
            sa.Column("provider", sa.String(length=100), nullable=False),
            sa.Column("dimensions", sa.Integer(), nullable=False),
            sa.Column("vector_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
            sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("chunk_id"),
        )

    if "context_packages" not in inspector.get_table_names():
        op.create_table(
            "context_packages",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("query", sa.Text(), nullable=False),
            sa.Column("limit_count", sa.Integer(), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "context_items" not in inspector.get_table_names():
        op.create_table(
            "context_items",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("package_id", sa.String(length=36), nullable=False),
            sa.Column("chunk_id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("document_id", sa.String(length=36), nullable=False),
            sa.Column("document_version_id", sa.String(length=36), nullable=False),
            sa.Column("source_id", sa.String(length=36), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("source_uri", sa.String(length=1024), nullable=True),
            sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=True),
            sa.Column("relevance_score", sa.Float(), nullable=False),
            sa.Column("rank", sa.Integer(), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["package_id"], ["context_packages.id"]),
            sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"]),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
            sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
            sa.ForeignKeyConstraint(["document_version_id"], ["document_versions.id"]),
            sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table_name in ("context_items", "context_packages", "chunk_embeddings"):
        if table_name in inspector.get_table_names():
            op.drop_table(table_name)
