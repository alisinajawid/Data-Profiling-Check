"""Enable row-level security on every table (PostgreSQL / Supabase only)

Supabase publishes tables in the public schema through its Data API, where anyone
holding the project's public (anon) key could query them. With RLS on and no
policies, that API returns nothing. The backend is unaffected: it connects to the
database directly as the table owner and enforces ownership itself
(app/services/ownership.py).

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("workspaces", "datasets", "dataset_versions", "analyses")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
