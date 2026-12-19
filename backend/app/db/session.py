from contextlib import contextmanager
import hashlib
from datetime import datetime, timezone
import uuid
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker, with_loader_criteria

from app.config import settings
from app.db.models import AuditLogRecord, Base, PurchaseOrder, TenantScopedMixin

connect_args = {"check_same_thread": False, "timeout": 15} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()


@event.listens_for(Session, "do_orm_execute")
def _enforce_tenant_and_buyer_scope(execute_state):
    """
    Security S1 & S3: Automatically injects factory_id (and buyer_code for Buying House)
    on every ORM SELECT/UPDATE/DELETE — works identically on BOTH SQLite and PostgreSQL.
    """
    if execute_state.execution_options.get("bypass_tenant_scope", False):
        return
    factory_id = execute_state.session.info.get("factory_id")
    buyer_scope_id = execute_state.session.info.get("buyer_scope_id")

    if factory_id:
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                TenantScopedMixin,
                lambda cls: cls.factory_id == factory_id,
                include_aliases=True,
            )
        )
    if buyer_scope_id:
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                PurchaseOrder,
                lambda cls: cls.buyer_code == buyer_scope_id,
                include_aliases=True,
            )
        )


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


@contextmanager
def scoped_session(factory_id: str | None = None, buyer_scope_id: str | None = None):
    db = SessionLocal()
    if factory_id:
        db.info["factory_id"] = factory_id
        # Security B6: Activate PostgreSQL Row-Level Security GUC inside transaction
        if engine.dialect.name == "postgresql":
            db.execute(
                text("SELECT set_config('app.current_factory_id', :fid, true)"),
                {"fid": factory_id},
            )
    if buyer_scope_id:
        db.info["buyer_scope_id"] = buyer_scope_id
    try:
        yield db
    finally:
        db.close()


def append_audit_log(
    db: Session,
    factory_id: str,
    actor_user_id: str,
    actor_role: str,
    action: str,
    target: str,
) -> AuditLogRecord:
    """Append-only SHA-256 hash-chained audit entry."""
    last = (
        db.query(AuditLogRecord)
        .filter(AuditLogRecord.factory_id == factory_id)
        .order_by(AuditLogRecord.created_at.desc())
        .first()
    )
    prev_hash = last.entry_hash if last else "genesis"
    now = datetime.now(timezone.utc)
    payload = f"{prev_hash}|{factory_id}|{actor_user_id}|{actor_role}|{action}|{target}|{now.isoformat()}"
    entry_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    rec = AuditLogRecord(
        id=f"log-{uuid.uuid4().hex[:10]}",
        factory_id=factory_id,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        action=action,
        target=target,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=now,
    )
    db.add(rec)
    return rec
