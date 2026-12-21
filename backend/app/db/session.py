from contextlib import contextmanager
import hashlib
import json
from datetime import datetime, timezone
import uuid
from sqlalchemy import create_engine, event, inspect, text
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


def ensure_columns(target_engine) -> None:
    """Safely add any newly defined model columns to existing SQLite/Postgres tables."""
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    with target_engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing_cols:
                    continue
                col_type = col.type.compile(dialect=target_engine.dialect)
                default_clause = ""
                if col.name == "inventory_rev":
                    default_clause = " DEFAULT 0"
                elif col.name == "status" and table.name == "stock_ledger_events":
                    default_clause = " DEFAULT 'posted'"
                conn.execute(
                    text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}{default_clause}')
                )


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_columns(engine)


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


def _canonical_audit_payload(
    prev_hash: str,
    seq: int,
    factory_id: str,
    actor_user_id: str,
    actor_role: str,
    action: str,
    target: str,
    ts_iso: str,
) -> str:
    return json.dumps(
        {
            "prev_hash": prev_hash,
            "seq": seq,
            "factory_id": factory_id,
            "actor_user_id": actor_user_id,
            "actor_role": actor_role,
            "action": action,
            "target": target,
            "ts": ts_iso,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def append_audit_log(
    db: Session,
    factory_id: str,
    actor_user_id: str,
    actor_role: str,
    action: str,
    target: str,
) -> AuditLogRecord:
    """Append-only SHA-256 hash-chained audit entry with monotonic per-factory seq."""
    last = (
        db.query(AuditLogRecord)
        .execution_options(bypass_tenant_scope=True)
        .filter(AuditLogRecord.factory_id == factory_id)
        .order_by(AuditLogRecord.seq.desc(), AuditLogRecord.created_at.desc())
        .first()
    )
    prev_hash = last.entry_hash if last else "genesis"
    next_seq = (last.seq or 0) + 1 if last else 1
    now = datetime.now(timezone.utc)
    ts_iso = now.isoformat()
    payload = _canonical_audit_payload(
        prev_hash, next_seq, factory_id, actor_user_id, actor_role, action, target, ts_iso
    )
    entry_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    rec = AuditLogRecord(
        id=f"log-{uuid.uuid4().hex[:10]}",
        seq=next_seq,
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


def verify_audit_chain(db: Session, factory_id: str) -> dict:
    """Recompute every entry hash in sequence order to detect tampering or forks."""
    rows = (
        db.query(AuditLogRecord)
        .execution_options(bypass_tenant_scope=True)
        .filter(AuditLogRecord.factory_id == factory_id)
        .order_by(AuditLogRecord.seq.asc(), AuditLogRecord.created_at.asc())
        .all()
    )
    expected_prev = "genesis"
    for idx, row in enumerate(rows, start=1):
        if row.seq is not None and row.seq != idx:
            return {"ok": False, "checked": idx - 1, "broken_seq": row.seq, "reason": "seq_gap"}
        if row.prev_hash != expected_prev:
            return {"ok": False, "checked": idx - 1, "broken_seq": row.seq or idx, "reason": "prev_hash_mismatch"}
        ts_val = row.created_at
        if ts_val is not None and ts_val.tzinfo is None:
            ts_val = ts_val.replace(tzinfo=timezone.utc)
        ts_iso = ts_val.isoformat() if ts_val else ""
        payload = _canonical_audit_payload(
            row.prev_hash,
            row.seq or idx,
            row.factory_id,
            row.actor_user_id,
            row.actor_role,
            row.action,
            row.target,
            ts_iso,
        )
        computed = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        if row.entry_hash != computed:
            return {"ok": False, "checked": idx - 1, "broken_seq": row.seq or idx, "reason": "entry_hash_mismatch"}
        expected_prev = row.entry_hash
    return {"ok": True, "checked": len(rows), "broken_seq": None, "reason": None}
