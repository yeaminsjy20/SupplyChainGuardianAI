from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class TenantScopedMixin:
    """Marker mixin for tables enforced by automatic factory_id ORM hook + Postgres RLS."""

    factory_id = Column(String(64), nullable=False, index=True)


class Factory(Base):
    __tablename__ = "factories"

    id = Column(String(64), primary_key=True)
    name = Column(String(160), nullable=False)
    epz_zone = Column(String(80), nullable=False)
    bgmea_reg_no = Column(String(80), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Supplier(TenantScopedMixin, Base):
    __tablename__ = "suppliers"

    id = Column(String(64), primary_key=True)
    global_supplier_key = Column(String(64), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    location = Column(String(80), nullable=False)
    specialty = Column(String(160), nullable=False)
    buyer_approved = Column(Boolean, default=True, nullable=False)
    ud_lead_time_days = Column(Integer, default=2, nullable=False)
    moq_kg = Column(Integer, default=1500, nullable=False)
    monthly_capacity_kg = Column(Integer, default=20000, nullable=False)
    active_days = Column(Integer, default=180, nullable=False)


class PurchaseOrder(TenantScopedMixin, Base):
    __tablename__ = "purchase_orders"

    id = Column(String(64), primary_key=True)
    po_number = Column(String(32), nullable=False, index=True)
    buyer_code = Column(String(64), nullable=False, index=True)
    supplier_name = Column(String(160), nullable=False)
    style = Column(String(160), nullable=False)
    qty = Column(Integer, nullable=False)
    etd = Column(String(32), nullable=False)
    days_to_cutoff = Column(Integer, nullable=False)
    vessel_name = Column(String(120), nullable=False)
    bom_readiness_pct = Column(Integer, nullable=False, default=100)
    status = Column(String(48), nullable=False)
    risk = Column(String(24), nullable=False)
    air_freight_risk_usd = Column(Float, nullable=False, default=0.0)
    unit_price_usd = Column(Float, nullable=False, default=0.0)
    cm_cost_usd = Column(Float, nullable=False, default=0.0)
    lc_reference = Column(String(64), nullable=False, default="LC-BD-EU07-8841")
    lc_expiry_date = Column(String(32), nullable=False, default="2026-12-23")
    notes = Column(Text, nullable=False, default="")


class BomItem(TenantScopedMixin, Base):
    __tablename__ = "bom_items"

    id = Column(String(64), primary_key=True)
    po_number = Column(String(32), nullable=False, index=True)
    material = Column(String(160), nullable=False)
    spec = Column(String(160), nullable=False)
    unit = Column(String(16), nullable=False)
    is_yarn = Column(Boolean, default=False, nullable=False)
    po_qty = Column(Integer, nullable=False)
    grams_per_unit = Column(Integer, nullable=True)
    wastage_pct = Column(Float, nullable=False, default=10.0)
    fixed_required = Column(Integer, nullable=True)
    on_hand = Column(Integer, nullable=False, default=0)
    allocated = Column(Integer, nullable=False, default=0)
    inventory_rev = Column(Integer, nullable=False, default=0)
    unit_price_usd = Column(Float, nullable=False, default=0.0)
    cm_impact_usd = Column(Float, nullable=False, default=0.0)


class ChallanUpload(TenantScopedMixin, Base):
    __tablename__ = "challan_uploads"
    __table_args__ = (UniqueConstraint("factory_id", "challan_no", name="uq_factory_challan_no"),)

    id = Column(String(64), primary_key=True)
    challan_no = Column(String(64), nullable=False)
    po_number = Column(String(32), nullable=False)
    supplier_name = Column(String(160), nullable=False)
    material = Column(String(160), nullable=False)
    unit = Column(String(16), nullable=False, default="kg")
    extracted_qty = Column(Float, nullable=False)
    extracted_unit_price_usd = Column(Float, nullable=False)
    extracted_total_usd = Column(Float, nullable=False)
    math_gate_passed = Column(Boolean, nullable=False, default=False)
    needs_review = Column(Boolean, nullable=False, default=False)
    reviewed_by = Column(String(64), nullable=True)
    ocr_engine = Column(String(32), nullable=False, default="manual_json")
    status = Column(String(32), nullable=False, default="pending_review")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class SwitchDecision(TenantScopedMixin, Base):
    __tablename__ = "switch_decisions"

    id = Column(String(64), primary_key=True)
    po_number = Column(String(32), nullable=False, index=True)
    inventory_revision = Column(Integer, nullable=False)
    inventory_rev = Column(Integer, nullable=True)
    deficit_kg = Column(Integer, nullable=False)
    moq_kg = Column(Integer, nullable=False)
    ud_days = Column(Integer, nullable=False)
    days_to_cutoff = Column(Integer, nullable=False)
    mill_lead_days = Column(Integer, nullable=False, default=2)
    deadstock_kg = Column(Integer, nullable=False, default=0)
    reallocated_kg = Column(Integer, nullable=False, default=0)
    air_freight_usd = Column(Float, nullable=False)
    mill_premium_usd = Column(Float, nullable=False)
    ud_fee_usd = Column(Float, nullable=False)
    effective_air_freight_usd = Column(Float, nullable=False)
    net_savings_usd = Column(Float, nullable=False)
    tonnes = Column(Float, nullable=False, default=2.5)
    km = Column(Float, nullable=False, default=7500.0)
    co2e_avoided_exact_tonnes = Column(Float, nullable=False, default=11.025)
    co2e_avoided_tonnes = Column(Float, nullable=False, default=11.03)
    feasible = Column(Boolean, nullable=False, default=True)
    verdict = Column(String(48), nullable=False)
    directive = Column(String(48), nullable=False)
    status = Column(String(32), nullable=False, default="saved")
    created_by = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class StockLedgerEvent(TenantScopedMixin, Base):
    __tablename__ = "stock_ledger_events"
    __table_args__ = (UniqueConstraint("factory_id", "idempotency_key", name="uq_ledger_idem"),)

    id = Column(String(64), primary_key=True)
    challan_id = Column(String(64), ForeignKey("challan_uploads.id"), nullable=True)
    bom_item_id = Column(String(64), nullable=True, index=True)
    po_number = Column(String(32), nullable=False)
    event_type = Column(String(48), nullable=False)
    delta_qty = Column(Float, nullable=False)
    unit = Column(String(16), nullable=False, default="kg")
    total_usd = Column(Float, nullable=False, default=0.0)
    actor_user_id = Column(String(64), nullable=True)
    actor_role = Column(String(48), nullable=False)
    reason_code = Column(String(32), nullable=True)
    note = Column(String(500), nullable=True)
    before_qty = Column(Float, nullable=True)
    after_qty = Column(Float, nullable=True)
    status = Column(String(24), nullable=False, default="posted")
    idempotency_key = Column(String(64), nullable=True)
    approved_by = Column(String(64), nullable=True)
    reverses_event_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class SupplierDelivery(TenantScopedMixin, Base):
    __tablename__ = "supplier_deliveries"

    id = Column(String(64), primary_key=True)
    supplier_id = Column(String(64), nullable=False, index=True)
    global_supplier_key = Column(String(64), nullable=False, index=True)
    lead_time_variance = Column(Float, nullable=False)
    recent_lateness_6 = Column(Float, nullable=False)
    po_load_ratio = Column(Float, nullable=False)
    monsoon_peak = Column(Integer, nullable=False)
    is_late = Column(Integer, nullable=False)  # 0 or 1
    delay_days = Column(Integer, nullable=False, default=0)
    promised_on = Column(String(32), nullable=False, default="2026-11-01")
    delivered_on = Column(String(32), nullable=False, default="2026-11-01")


class ApprovalDraftRecord(TenantScopedMixin, Base):
    __tablename__ = "approval_drafts"

    id = Column(String(64), primary_key=True)
    decision_id = Column(String(64), ForeignKey("switch_decisions.id"), nullable=True)
    title = Column(String(160), nullable=False)
    category = Column(String(64), nullable=False)
    po_number = Column(String(32), nullable=False)
    buyer_code = Column(String(64), nullable=False)
    recipient = Column(String(160), nullable=False)
    status = Column(String(32), nullable=False, default="Pending")
    subject = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    financial_summary = Column(String(255), nullable=False)
    requires_price_masking = Column(Boolean, nullable=False, default=True)
    requires_md_approval = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(64), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    co2e_tonnes = Column(Float, nullable=False, default=2.5)
    co2e_km = Column(Float, nullable=False, default=7500.0)
    co2e_avoided_exact_tonnes = Column(Float, nullable=False, default=11.025)
    co2e_avoided_tonnes = Column(Float, nullable=False, default=11.03)
    audit_hash = Column(String(64), nullable=True)
    decided_at = Column(String(32), nullable=True)
    decided_by = Column(String(64), nullable=True)
    locked_at = Column(String(32), nullable=True)


class AuditLogRecord(TenantScopedMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (UniqueConstraint("factory_id", "seq", name="uq_audit_factory_seq"),)

    id = Column(String(64), primary_key=True)
    seq = Column(Integer, nullable=True)
    actor_user_id = Column(String(64), nullable=False)
    actor_role = Column(String(48), nullable=False)
    action = Column(String(64), nullable=False)
    target = Column(String(255), nullable=False)
    prev_hash = Column(String(64), nullable=False)
    entry_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
