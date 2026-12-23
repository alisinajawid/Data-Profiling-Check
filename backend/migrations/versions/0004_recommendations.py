"""recommendations (A3): suggested cleaning steps with the user's decision

Also links an applied step to the recommendation it came from. Row-level security
is enabled straight away, like every other table (see 0002).

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=160), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.String(length=60), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("risks", JSON_TYPE, nullable=False),
        sa.Column("finding", JSON_TYPE, nullable=False),
        sa.Column("steps", JSON_TYPE, nullable=False),
        sa.Column("alternatives", JSON_TYPE, nullable=False),
        sa.Column("removes_data", sa.Boolean(), nullable=False),
        sa.Column("cells_changed", sa.Integer(), nullable=False),
        sa.Column("rows_removed", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("analysis_id", "key", name="uq_recommendation_key"),
    )
    with op.batch_alter_table("recommendations", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_recommendations_dataset_id"), ["dataset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_recommendations_analysis_id"), ["analysis_id"], unique=False)

    with op.batch_alter_table("transformation_steps", schema=None) as batch_op:
        batch_op.add_column(sa.Column("recommendation_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_step_recommendation", "recommendations", ["recommendation_id"], ["id"], ondelete="SET NULL"
        )

    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE recommendations ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    with op.batch_alter_table("transformation_steps", schema=None) as batch_op:
        batch_op.drop_constraint("fk_step_recommendation", type_="foreignkey")
        batch_op.drop_column("recommendation_id")
    with op.batch_alter_table("recommendations", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_recommendations_analysis_id"))
        batch_op.drop_index(batch_op.f("ix_recommendations_dataset_id"))
    op.drop_table("recommendations")
