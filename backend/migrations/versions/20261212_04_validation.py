from alembic import op
import sqlalchemy as sa

revision = "20261212_04"
down_revision = "20261122_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    table_names = set(inspector.get_table_names())

    if "validation_runs" not in table_names:
        op.create_table(
            "validation_runs",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("package_id", sa.String(length=36), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
            sa.Column("max_age_hours", sa.Integer(), nullable=False),
            sa.Column("items_checked", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("issue_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("warning_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("summary", sa.JSON(), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
            sa.ForeignKeyConstraint(["package_id"], ["context_packages.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_validation_runs_project_id", "validation_runs", ["project_id"])
        op.create_index("ix_validation_runs_package_id", "validation_runs", ["package_id"])

    if "validation_issues" not in table_names:
        op.create_table(
            "validation_issues",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("package_id", sa.String(length=36), nullable=False),
            sa.Column("context_item_id", sa.String(length=36), nullable=True),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("severity", sa.String(length=20), nullable=False),
            sa.Column("rule", sa.String(length=64), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("evidence", sa.JSON(), nullable=False),
            sa.Column("remediation", sa.Text(), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["validation_runs.id"]),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
            sa.ForeignKeyConstraint(["package_id"], ["context_packages.id"]),
            sa.ForeignKeyConstraint(["context_item_id"], ["context_items.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_validation_issues_run_id", "validation_issues", ["run_id"])
        op.create_index("ix_validation_issues_project_id", "validation_issues", ["project_id"])
        op.create_index("ix_validation_issues_package_id", "validation_issues", ["package_id"])
        op.create_index("ix_validation_issues_context_item_id", "validation_issues", ["context_item_id"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    table_names = set(inspector.get_table_names())

    if "validation_issues" in table_names:
        op.drop_index("ix_validation_issues_context_item_id", table_name="validation_issues")
        op.drop_index("ix_validation_issues_package_id", table_name="validation_issues")
        op.drop_index("ix_validation_issues_project_id", table_name="validation_issues")
        op.drop_index("ix_validation_issues_run_id", table_name="validation_issues")
        op.drop_table("validation_issues")

    if "validation_runs" in table_names:
        op.drop_index("ix_validation_runs_package_id", table_name="validation_runs")
        op.drop_index("ix_validation_runs_project_id", table_name="validation_runs")
        op.drop_table("validation_runs")
