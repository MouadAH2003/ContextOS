from alembic import op
import sqlalchemy as sa

revision = "20261212_05"
down_revision = "20261212_04"
branch_labels = None
depends_on = None


def _issue_columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if "validation_issues" not in set(inspector.get_table_names()):
        return set()
    return {column["name"] for column in inspector.get_columns("validation_issues")}


def upgrade() -> None:
    columns = _issue_columns()
    if columns and "position" not in columns:
        with op.batch_alter_table("validation_issues") as batch_op:
            batch_op.add_column(
                sa.Column("position", sa.Integer(), nullable=False, server_default="0")
            )


def downgrade() -> None:
    if "position" in _issue_columns():
        with op.batch_alter_table("validation_issues") as batch_op:
            batch_op.drop_column("position")
