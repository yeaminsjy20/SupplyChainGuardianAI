"""Initial schema and PostgreSQL Row-Level Security (RLS) policies (B6).

Revision ID: 0001_initial_rls
Revises:
Create Date: 2026-12-19
"""
from alembic import op
from sqlalchemy import text

from app.db.models import Base

revision = "0001_initial_rls"
down_revision = None
branch_labels = None
depends_on = None

TENANT_SCOPED_TABLES = (
    "suppliers",
    "purchase_orders",
    "bom_items",
    "challan_uploads",
    "stock_ledger_events",
    "switch_decisions",
    "supplier_deliveries",
    "approval_drafts",
    "audit_logs",
)


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    if bind.dialect.name == "postgresql":
        for tbl in TENANT_SCOPED_TABLES:
            op.execute(text(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY"))
            op.execute(text(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY"))
            op.execute(
                text(
                    f"""
                    CREATE POLICY tenant_isolation_{tbl} ON {tbl}
                    USING (factory_id = current_setting('app.current_factory_id', true))
                    WITH CHECK (factory_id = current_setting('app.current_factory_id', true))
                    """
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in TENANT_SCOPED_TABLES:
            op.execute(text(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}"))
            op.execute(text(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY"))
    Base.metadata.drop_all(bind=bind)
