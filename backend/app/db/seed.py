import json
import os
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import (
    ApprovalDraftRecord,
    AuditLogRecord,
    BomItem,
    ChallanUpload,
    Factory,
    PurchaseOrder,
    StockLedgerEvent,
    Supplier,
    SupplierDelivery,
    SwitchDecision,
)
from app.db.session import append_audit_log, init_db, scoped_session

SCENARIO_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "fixtures", "scenario.json")
)


def load_scenario() -> dict:
    with open(SCENARIO_PATH, encoding="utf-8") as fp:
        return json.load(fp)


SCENARIO = load_scenario()
DEMO_FID = settings.demo_factory_id
OTHER_FID = SCENARIO["competitor_factory"]["id"]


def seed_database(db: Session | None = None) -> None:
    init_db()
    if db is not None:
        _seed_impl(db)
        return
    with scoped_session() as s:
        _seed_impl(s)


def reset_demo_database(factory_id: str | None = None) -> None:
    """Clear seeded/session tables and reseed cleanly from scenario.json (DEMO_MODE only).
    If factory_id is provided, only rows belonging to that factory are reset.
    """
    init_db()
    with scoped_session() as db:
        for model in (
            StockLedgerEvent,
            ChallanUpload,
            AuditLogRecord,
            ApprovalDraftRecord,
            SwitchDecision,
            SupplierDelivery,
            BomItem,
            PurchaseOrder,
            Supplier,
        ):
            q = db.query(model).execution_options(bypass_tenant_scope=True)
            if factory_id is not None:
                q = q.filter(model.factory_id == factory_id)
            q.delete(synchronize_session=False)
        if factory_id is None:
            db.query(Factory).execution_options(bypass_tenant_scope=True).delete(synchronize_session=False)
        else:
            db.query(Factory).filter(Factory.id == factory_id).delete(synchronize_session=False)
        db.commit()
        _seed_impl(db, target_factory_id=factory_id)


def _seed_impl(db: Session, target_factory_id: str | None = None) -> None:
    if target_factory_id is None and db.query(Factory).filter(Factory.id == DEMO_FID).first():
        return
    if target_factory_id is not None and target_factory_id != DEMO_FID:
        return
    if db.query(Factory).filter(Factory.id == DEMO_FID).first():
        return

    po409 = SCENARIO["po_409"]
    fac = SCENARIO["factory"]
    comp = SCENARIO["competitor_factory"]

    factories_to_add = [
        Factory(id=DEMO_FID, name=fac["name"], epz_zone=fac["epz_zone"], bgmea_reg_no=fac["bgmea_reg_no"]),
    ]
    if target_factory_id is None and not db.query(Factory).filter(Factory.id == OTHER_FID).first():
        factories_to_add.append(
            Factory(id=OTHER_FID, name=comp["name"], epz_zone="Narayanganj", bgmea_reg_no="BGMEA-9104")
        )
    db.add_all(factories_to_add)

    db.add_all([
        Supplier(
            id="mill-a", factory_id=DEMO_FID, global_supplier_key="sup-mill-a",
            name="Mill A (Narayanganj Spinners)", location="Narayanganj",
            specialty="Combed Cotton Yarn 24s-30s", buyer_approved=True,
            ud_lead_time_days=3, moq_kg=1000, monthly_capacity_kg=24000, active_days=320,
        ),
        Supplier(
            id="supplier-b", factory_id=DEMO_FID, global_supplier_key="sup-b-gazipur",
            name="Supplier B (Gazipur)", location="Gazipur",
            specialty="30s Combed Cotton & Pique Yarn", buyer_approved=True,
            ud_lead_time_days=4, moq_kg=1200, monthly_capacity_kg=14000, active_days=240,
        ),
        Supplier(
            id="mill-c", factory_id=DEMO_FID, global_supplier_key="sup-mill-c",
            name="Mill C (Savartex Reserve)", location="Savar EPZ",
            specialty="Buyer-Approved Backup 30s Combed Yarn", buyer_approved=True,
            ud_lead_time_days=2, moq_kg=po409["mill_c_moq_kg"], monthly_capacity_kg=30000, active_days=410,
        ),
        Supplier(
            id="dyeing-d", factory_id=DEMO_FID, global_supplier_key="sup-dyeing-d",
            name="Dyeing House D", location="Ashulia",
            specialty="Reactive Fleece & Trim Dyeing", buyer_approved=False,
            ud_lead_time_days=3, moq_kg=800, monthly_capacity_kg=10000, active_days=38,
        ),
    ])

    # Seed 4 Gazipur Knit POs + 1 secret competitor PO #999 (for tenant isolation verification)
    db.add_all([
        PurchaseOrder(
            id="po-409", factory_id=DEMO_FID, po_number=po409["po_number"], buyer_code=po409["buyer_code"],
            supplier_name="Supplier B (Gazipur)", style="10,000 T-shirts · 180 GSM Combed",
            qty=po409["qty"], etd=po409["etd"], days_to_cutoff=po409["days_to_cutoff"],
            vessel_name="MV Chattogram Express V.14",
            bom_readiness_pct=po409["bom_readiness_pct"], status="At Risk", risk="critical",
            air_freight_risk_usd=po409["air_freight_risk_usd"], unit_price_usd=4.85, cm_cost_usd=1.12,
            notes="1,400 kg combed cotton yarn deficit hidden by unlogged paper challans.",
        ),
        PurchaseOrder(
            id="po-412", factory_id=DEMO_FID, po_number="PO #412", buyer_code="Buyer-EU-07",
            supplier_name="Supplier B (Gazipur)", style="8,500 Polo Shirts · 210 GSM Pique",
            qty=8500, etd="2026-12-15", days_to_cutoff=11, vessel_name="MV Bengal Horizon V.08",
            bom_readiness_pct=68, status="Cut-Off Watch", risk="critical",
            air_freight_risk_usd=19500.0, unit_price_usd=6.40, cm_cost_usd=1.48,
            notes="Collar rib trim pending dyeing confirmation; compatible 30s cotton reserve eligible.",
        ),
        PurchaseOrder(
            id="po-415", factory_id=DEMO_FID, po_number="PO #415", buyer_code="Buyer-UK-03",
            supplier_name="Dyeing House D", style="12,000 Crewneck Fleece · 280 GSM",
            qty=12000, etd="2026-12-16", days_to_cutoff=12, vessel_name="MV Bengal Horizon V.08",
            bom_readiness_pct=74, status="Yarn Pending", risk="warning",
            air_freight_risk_usd=14000.0, unit_price_usd=8.20, cm_cost_usd=1.95,
            notes="New dyeing house fallback rule active.",
        ),
        PurchaseOrder(
            id="po-418", factory_id=DEMO_FID, po_number="PO #418", buyer_code="Buyer-US-11",
            supplier_name="Mill A (Narayanganj Spinners)", style="6,200 Kids Hoodies · 260 GSM",
            qty=6200, etd="2026-12-17", days_to_cutoff=13, vessel_name="MV Padma Feeder V.22",
            bom_readiness_pct=79, status="Cut-Off Watch", risk="warning",
            air_freight_risk_usd=12500.0, unit_price_usd=7.10, cm_cost_usd=1.65,
            notes="#5 Nylon zipper lot pending customs release.",
        ),
    ])
    if target_factory_id is None and not db.query(PurchaseOrder).filter(PurchaseOrder.id == "po-999-other").first():
        db.add(
            PurchaseOrder(
                id="po-999-other", factory_id=OTHER_FID, po_number=comp["secret_po_number"], buyer_code="Buyer-EU-07",
                supplier_name="Mill A (Narayanganj Spinners)", style="Secret Competitor Factory Order",
                qty=5000, etd="2026-12-20", days_to_cutoff=16, vessel_name="MV Meghna Star V.03",
                bom_readiness_pct=95, status="Ready to Ship", risk="healthy",
                air_freight_risk_usd=0.0, unit_price_usd=9.99, cm_cost_usd=2.50,
                notes="Must NEVER be visible to Gazipur Knit Ltd.",
            )
        )

    db.add_all([
        BomItem(
            id="bom-yarn", factory_id=DEMO_FID, po_number="PO #409",
            material="Combed Cotton Yarn (30s)", spec="180 GSM · 200 g base + wastage",
            unit="kg", is_yarn=True, po_qty=po409["qty"], grams_per_unit=po409["grams_per_unit"],
            wastage_pct=po409["wastage_pct"], on_hand=po409["on_hand_kg"], allocated=po409["allocated_kg"],
            unit_price_usd=3.20, cm_impact_usd=0.42,
        ),
        BomItem(
            id="bom-zipper", factory_id=DEMO_FID, po_number="PO #409",
            material="Zipper (#5 Nylon Neck Trim)", spec="DTM Black · YKK Spec",
            unit="pcs", is_yarn=False, po_qty=po409["qty"], wastage_pct=2.0, fixed_required=10200,
            on_hand=11500, allocated=1200, unit_price_usd=0.18, cm_impact_usd=0.08,
        ),
        BomItem(
            id="bom-button", factory_id=DEMO_FID, po_number="PO #409",
            material="Button (18L Recycled Resin)", spec="2-hole matte finish",
            unit="pcs", is_yarn=False, po_qty=po409["qty"], wastage_pct=3.0, fixed_required=10300,
            on_hand=12000, allocated=1500, unit_price_usd=0.04, cm_impact_usd=0.03,
        ),
        # Real yarn line on PO #412 (needed for B2 MOQ buffer reallocation)
        BomItem(
            id="bom-412-yarn", factory_id=DEMO_FID, po_number="PO #412",
            material="Combed Cotton Yarn (30s)", spec="210 GSM Pique · compatible 30s lot",
            unit="kg", is_yarn=True, po_qty=8500, grams_per_unit=210, wastage_pct=10.0,
            on_hand=1500, allocated=200, unit_price_usd=3.25, cm_impact_usd=0.45,
        ),
    ])

    # Opening-balance ledger events so on_hand == sum(posted deltas) from day one
    db.add_all([
        StockLedgerEvent(
            id="ev-open-bom-yarn", factory_id=DEMO_FID, challan_id=None, bom_item_id="bom-yarn",
            po_number="PO #409", event_type="opening_balance", delta_qty=float(po409["on_hand_kg"]),
            unit="kg", total_usd=0.0, actor_user_id="system", actor_role="System",
            reason_code="OPENING_BALANCE", note="Initial seeded warehouse balance",
            before_qty=0.0, after_qty=float(po409["on_hand_kg"]), status="posted",
        ),
        StockLedgerEvent(
            id="ev-open-bom-zipper", factory_id=DEMO_FID, challan_id=None, bom_item_id="bom-zipper",
            po_number="PO #409", event_type="opening_balance", delta_qty=11500.0,
            unit="pcs", total_usd=0.0, actor_user_id="system", actor_role="System",
            reason_code="OPENING_BALANCE", note="Initial seeded warehouse balance",
            before_qty=0.0, after_qty=11500.0, status="posted",
        ),
        StockLedgerEvent(
            id="ev-open-bom-button", factory_id=DEMO_FID, challan_id=None, bom_item_id="bom-button",
            po_number="PO #409", event_type="opening_balance", delta_qty=12000.0,
            unit="pcs", total_usd=0.0, actor_user_id="system", actor_role="System",
            reason_code="OPENING_BALANCE", note="Initial seeded warehouse balance",
            before_qty=0.0, after_qty=12000.0, status="posted",
        ),
        StockLedgerEvent(
            id="ev-open-bom-412-yarn", factory_id=DEMO_FID, challan_id=None, bom_item_id="bom-412-yarn",
            po_number="PO #412", event_type="opening_balance", delta_qty=1500.0,
            unit="kg", total_usd=0.0, actor_user_id="system", actor_role="System",
            reason_code="OPENING_BALANCE", note="Initial seeded warehouse balance",
            before_qty=0.0, after_qty=1500.0, status="posted",
        ),
    ])

    deliveries = []
    # Dated synthetic deliveries strictly prior to scenario reference_date (2026-12-04)
    for i, late in enumerate([1, 1, 0, 1, 1, 0, 1, 1]):
        day = 2 + i * 3
        promised = f"2026-11-{day:02d}"
        delivered = f"2026-11-{min(30, day + (5 if late else 0)):02d}"
        deliveries.append(
            SupplierDelivery(
                id=f"del-b-{i}", factory_id=DEMO_FID, supplier_id="supplier-b",
                global_supplier_key="sup-b-gazipur", lead_time_variance=4.2 + (i % 3) * 0.6,
                recent_lateness_6=0.67, po_load_ratio=0.88, monsoon_peak=1,
                is_late=late, delay_days=5 if late else 0,
                promised_on=promised, delivered_on=delivered,
            )
        )
    for i in range(8):
        day = 2 + i * 3
        promised = f"2026-11-{day:02d}"
        deliveries.append(
            SupplierDelivery(
                id=f"del-c-{i}", factory_id=DEMO_FID, supplier_id="mill-c",
                global_supplier_key="sup-mill-c", lead_time_variance=0.4 + (i % 2) * 0.2,
                recent_lateness_6=0.0, po_load_ratio=0.45, monsoon_peak=0,
                is_late=0, delay_days=0,
                promised_on=promised, delivered_on=promised,
            )
        )
    for i, late in enumerate([0, 0, 0, 1, 0, 0, 0, 0]):
        day = 2 + i * 3
        promised = f"2026-11-{day:02d}"
        delivered = f"2026-11-{min(30, day + (1 if late else 0)):02d}"
        deliveries.append(
            SupplierDelivery(
                id=f"del-a-{i}", factory_id=DEMO_FID, supplier_id="mill-a",
                global_supplier_key="sup-mill-a", lead_time_variance=0.9 + (i % 2) * 0.3,
                recent_lateness_6=0.12, po_load_ratio=0.58, monsoon_peak=0,
                is_late=late, delay_days=1 if late else 0,
                promised_on=promised, delivered_on=delivered,
            )
        )
    for i, late in enumerate([0, 1, 0]):
        day = 10 + i * 6
        promised = f"2026-11-{day:02d}"
        delivered = f"2026-11-{min(30, day + (2 if late else 0)):02d}"
        deliveries.append(
            SupplierDelivery(
                id=f"del-d-{i}", factory_id=DEMO_FID, supplier_id="dyeing-d",
                global_supplier_key="sup-dyeing-d", lead_time_variance=2.1,
                recent_lateness_6=0.33, po_load_ratio=0.65, monsoon_peak=1,
                is_late=late, delay_days=2 if late else 0,
                promised_on=promised, delivered_on=delivered,
            )
        )
    if target_factory_id is None:
        deliveries.append(
            SupplierDelivery(
                id="del-other-1", factory_id=OTHER_FID, supplier_id="supplier-b-2",
                global_supplier_key="sup-b-gazipur", lead_time_variance=3.5,
                recent_lateness_6=0.5, po_load_ratio=0.8, monsoon_peak=1, is_late=1, delay_days=4,
                promised_on="2026-11-12", delivered_on="2026-11-16",
            )
        )
    db.add_all(deliveries)

    db.add_all([
        ApprovalDraftRecord(
            id="apr-waiver", factory_id=DEMO_FID, title="Buyer Mill-Waiver Request",
            category="Buyer Mill-Waiver", po_number="PO #409", buyer_code="Buyer-EU-07",
            recipient="Sourcing Desk — Buyer-EU-07", status="Pending",
            subject="Mill Substitution Waiver Request — PO #409 (10,000 T-shirts, 180 GSM)",
            body="Gazipur Knit Ltd. requests formal mill-waiver confirmation under §4.1 to source 1,400 kg 30s combed cotton yarn from pre-approved Mill C (Savar EPZ).",
            financial_summary="Protects $28,000 air-freight exposure; zero unit price change to buyer.",
            requires_price_masking=False, requires_md_approval=True, created_by="demo-merchandiser",
        ),
        ApprovalDraftRecord(
            id="apr-ud", factory_id=DEMO_FID, title="BGMEA UD Amendment Filing",
            category="UD Amendment", po_number="PO #409", buyer_code="Buyer-EU-07",
            recipient="BGMEA UD Desk / Commercial Compliance", status="Pending",
            subject="UD Amendment — LC-BD-EU07-8841 Yarn Allocation Transfer (Mill C)",
            body="Reallocate 1,500 kg 30s Combed Cotton Yarn from Supplier B to Mill C (Savar EPZ). Statutory Fee: $350.",
            financial_summary="UD amendment fee: $350 · Processing window: 2 days.",
            requires_price_masking=True, requires_md_approval=True, created_by="demo-merchandiser",
        ),
        ApprovalDraftRecord(
            id="apr-po", factory_id=DEMO_FID, title="Mill C Purchase Order #409-R",
            category="Supplier PO", po_number="PO #409", buyer_code="Buyer-EU-07",
            recipient="Mill C (Savar EPZ) — Sales Desk", status="Pending",
            subject="Urgent Yarn PO #409-R — 1,500 kg 30s Combed Cotton (MOQ Lot)",
            body="Mill C (Savar EPZ) 1,500 kg 30s Combed Cotton Yarn. Mill Premium: +$1,850. Net factory savings: $25,800.",
            financial_summary="Mill C premium +$1,850 + UD $350 vs $28,000 air freight = $25,800 net savings.",
            requires_price_masking=True, requires_md_approval=True, created_by="demo-merchandiser",
        ),
    ])

    append_audit_log(
        db, DEMO_FID, "system", "System", "Seeded Demo Control Tower",
        f"Gazipur Knit Ltd. scenario {SCENARIO['scenario_version']} (as of {SCENARIO['reference_date']})",
    )
    db.commit()
