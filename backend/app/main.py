from collections import defaultdict
import csv
from decimal import Decimal
import io
import time
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import update

from app.config import settings
from app.core.auth import (
    VALID_ROLES,
    AuthContext,
    BuyingHousePoOut,
    BuyingHouseSwitchOut,
    create_access_token,
    get_current_user,
    require_roles,
)
from app.core.calc import bom_required_kg, evaluate_switch, sanitize_spreadsheet_cell, to_decimal, verify_challan_math
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import (
    ApprovalDraftRecord,
    BomItem,
    ChallanUpload,
    PurchaseOrder,
    StockLedgerEvent,
    SwitchDecision,
)
from app.db.seed import SCENARIO, reset_demo_database, seed_database
from app.db.session import append_audit_log, init_db, scoped_session
from app.services.copilot import get_chroma_collection, run_copilot_query
from app.services.ocr_pipeline import (
    get_tesseract_languages,
    run_image_ocr_extraction,
    run_ocr_extraction,
    validate_and_sanitize_upload,
)
from app.services.pdf_export import generate_waiver_and_carbon_pdf
from app.services.risk_ml import (
    MODEL_ARTIFACT_PATH,
    get_k_anonymous_benchmarks,
    load_delay_model,
    score_suppliers_xgboost,
)
from app.services.switch_milp import optimize_switch_milp

app = FastAPI(title=settings.app_name, version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

# Simple in-memory sliding-window rate limiter for AI endpoints (/ocr, /copilot)
_RATE_BUCKET: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(client_key: str, limit: int = 30, window_s: int = 60) -> None:
    now = time.time()
    hits = [t for t in _RATE_BUCKET[client_key] if now - t < window_s]
    if len(hits) >= limit:
        raise HTTPException(status_code=429, detail="Rate limit exceeded for AI endpoint.")
    hits.append(now)
    _RATE_BUCKET[client_key] = hits


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    resp: Response = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


@app.on_event("startup")
def on_startup():
    settings.validate_production_security()
    init_db()
    seed_database()
    load_delay_model()
    get_chroma_collection()


# --- Health Probes ---
@app.get(f"{settings.api_prefix}/health")
def health():
    return {"status": "ok", "service": settings.app_name, "version": "2.0.0"}


@app.get(f"{settings.api_prefix}/health/ready")
def health_ready():
    with scoped_session() as db:
        po_count = db.query(PurchaseOrder).execution_options(bypass_tenant_scope=True).count()
    rag_count = get_chroma_collection().count()
    model, _ = load_delay_model()
    db_display = (
        settings.database_url.split("///")[-1]
        if settings.database_url.startswith("sqlite")
        else "postgresql"
    )
    return {
        "status": "ready",
        "database": "ok",
        "database_file": db_display,
        "seeded_pos": po_count,
        "rag_chunks_indexed": rag_count,
        "scenario_version": SCENARIO["scenario_version"],
        "reference_date": SCENARIO["reference_date"],
        "ml_engine": "xgboost",
        "model_artifact": "backend/models/delay_xgb.json" if model is not None else None,
        "model_loaded": model is not None,
        "tesseract_languages": get_tesseract_languages(),
        "optimizer": "scipy.optimize.milp",
    }


@app.post(f"{settings.api_prefix}/demo/reset")
def demo_reset(user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD"))):
    if not settings.demo_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    reset_demo_database()
    return {
        "status": "reset",
        "reset_by": user.role,
        "scenario_version": SCENARIO["scenario_version"],
        "reference_date": SCENARIO["reference_date"],
        "po_409_deficit_kg": SCENARIO["po_409"]["deficit_kg"],
    }


# --- Auth (S2: Demo switch strictly gated behind DEMO_MODE=true) ---
class DemoSwitchRequest(BaseModel):
    role: str
    factory_id: str | None = None


@app.post(f"{settings.api_prefix}/auth/demo-switch")
def auth_demo_switch(req: DemoSwitchRequest):
    if not settings.demo_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if req.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role.")
    # Hard-bind demo tokens to the sandbox demo factory (never allow arbitrary factory_id escalation)
    ctx = AuthContext(
        user_id=f"demo-{req.role.lower().replace(' ', '-')}",
        factory_id=settings.demo_factory_id,
        role=req.role,
        buyer_scope_id="Buyer-EU-07" if req.role == "Buying House" else None,
    )
    return {
        "access_token": create_access_token(ctx),
        "token_type": "bearer",
        "role": ctx.role,
        "factory_id": ctx.factory_id,
        "buyer_scope_id": ctx.buyer_scope_id,
    }


# --- Dashboard ---
@app.get(f"{settings.api_prefix}/dashboard")
def get_dashboard(user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id, user.buyer_scope_id) as db:
        pos = db.query(PurchaseOrder).all()
        all_yarns = db.query(BomItem).filter(BomItem.is_yarn == True).all()  # noqa: E712
        deficit_kg = 0
        total_portfolio_deficit_kg = 0
        for y_item in all_yarns:
            if y_item.grams_per_unit:
                req = bom_required_kg(y_item.po_qty, y_item.grams_per_unit, y_item.wastage_pct)
                item_def = max(0, req - max(0, y_item.on_hand - y_item.allocated))
                total_portfolio_deficit_kg += item_def
                if y_item.po_number == "PO #409":
                    deficit_kg = item_def

        at_risk = sum(1 for p in pos if p.risk != "healthy")
        if user.is_buying_house:
            return {
                "active_pos": len(pos),
                "at_risk_pos": at_risk,
                "air_freight_risk_usd": None,
                "yarn_deficit_kg": deficit_kg,
                "total_portfolio_yarn_deficit_kg": total_portfolio_deficit_kg,
                "privacy_masked": True,
                "buyer_scope_id": user.buyer_scope_id,
            }
        total_air = sum(p.air_freight_risk_usd for p in pos)
        return {
            "active_pos": len(pos),
            "at_risk_pos": at_risk,
            "air_freight_risk_usd": round(total_air, 2),
            "yarn_deficit_kg": deficit_kg,
            "total_portfolio_yarn_deficit_kg": total_portfolio_deficit_kg,
            "privacy_masked": False,
        }


# --- Purchase Orders (S1 + S4: Buying House uses strict allowlist & buyer_scope_id) ---
@app.get(f"{settings.api_prefix}/pos")
def list_pos(user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id, user.buyer_scope_id) as db:
        pos = db.query(PurchaseOrder).all()
        if user.is_buying_house:
            return [
                BuyingHousePoOut(
                    id=p.id,
                    po_number=p.po_number,
                    buyer_code=p.buyer_code,
                    style=p.style,
                    qty=p.qty,
                    etd=p.etd,
                    days_to_cutoff=p.days_to_cutoff,
                    vessel_name=p.vessel_name,
                    bom_readiness_pct=p.bom_readiness_pct,
                    status=p.status,
                    risk=p.risk,
                    supplier_name=p.supplier_name,
                    notes=p.notes,
                ).model_dump()
                for p in pos
            ]
        return [
            {
                "id": p.id,
                "po_number": p.po_number,
                "buyer_code": p.buyer_code,
                "style": p.style,
                "qty": p.qty,
                "etd": p.etd,
                "days_to_cutoff": p.days_to_cutoff,
                "vessel_name": p.vessel_name,
                "bom_readiness_pct": p.bom_readiness_pct,
                "status": p.status,
                "risk": p.risk,
                "air_freight_risk_usd": p.air_freight_risk_usd,
                "unit_price_usd": p.unit_price_usd,
                "cm_cost_usd": p.cm_cost_usd,
                "supplier_name": p.supplier_name,
                "notes": p.notes,
            }
            for p in pos
        ]


class CreatePoRequest(BaseModel):
    po_number: str = Field(..., min_length=2, max_length=32)
    buyer_code: str = Field(..., min_length=2, max_length=64)
    supplier_name: str = Field(..., min_length=2, max_length=160)
    style: str = Field(..., min_length=2, max_length=160)
    qty: int = Field(..., gt=0, le=1_000_000)
    etd: str = Field(default="2026-12-28")
    days_to_cutoff: int = Field(default=14, ge=0, le=180)
    vessel_name: str = Field(default="MV Chattogram Feeder V.19")
    air_freight_risk_usd: float = Field(default=15000.0, ge=0.0)
    unit_price_usd: float = Field(default=5.50, ge=0.0)
    cm_cost_usd: float = Field(default=1.25, ge=0.0)
    grams_per_unit: int = Field(default=200, ge=50, le=2000)
    wastage_pct: float = Field(default=10.0, ge=0.0, le=40.0)
    on_hand_kg: int = Field(default=0, ge=0)
    notes: str = Field(default="")


@app.post(f"{settings.api_prefix}/pos", status_code=201)
def create_po(
    req: CreatePoRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    po_num = sanitize_spreadsheet_cell(req.po_number.strip())
    with scoped_session(user.factory_id) as db:
        existing = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_num).first()
        if existing:
            raise HTTPException(status_code=409, detail=f"{po_num} already exists in this factory.")

        req_kg = bom_required_kg(req.qty, req.grams_per_unit, req.wastage_pct)
        readiness = min(100, int(round((req.on_hand_kg / max(1, req_kg)) * 100)))
        risk = "critical" if readiness < 60 or req.days_to_cutoff <= 7 else "warning" if readiness < 90 else "healthy"
        status_txt = "At Risk" if risk == "critical" else "Cut-Off Watch" if risk == "warning" else "Ready to Ship"

        po_id = f"po-{uuid.uuid4().hex[:8]}"
        po = PurchaseOrder(
            id=po_id,
            factory_id=user.factory_id,
            po_number=po_num,
            buyer_code=sanitize_spreadsheet_cell(req.buyer_code.strip()),
            supplier_name=sanitize_spreadsheet_cell(req.supplier_name.strip()),
            style=sanitize_spreadsheet_cell(req.style.strip()),
            qty=req.qty,
            etd=req.etd,
            days_to_cutoff=req.days_to_cutoff,
            vessel_name=sanitize_spreadsheet_cell(req.vessel_name.strip()),
            bom_readiness_pct=readiness,
            status=status_txt,
            risk=risk,
            air_freight_risk_usd=req.air_freight_risk_usd,
            unit_price_usd=req.unit_price_usd,
            cm_cost_usd=req.cm_cost_usd,
            notes=sanitize_spreadsheet_cell(req.notes.strip()),
        )
        bom = BomItem(
            id=f"bom-{uuid.uuid4().hex[:8]}",
            factory_id=user.factory_id,
            po_number=po_num,
            material="Combed Cotton Yarn (30s)",
            spec=f"{req.grams_per_unit} g/unit + {req.wastage_pct}% wastage",
            unit="kg",
            is_yarn=True,
            po_qty=req.qty,
            grams_per_unit=req.grams_per_unit,
            wastage_pct=req.wastage_pct,
            on_hand=req.on_hand_kg,
            allocated=0,
            unit_price_usd=3.20,
            cm_impact_usd=0.42,
        )
        db.add(po)
        db.add(bom)
        entry = append_audit_log(db, user.factory_id, user.user_id, user.role, "Created PO", f"{po_num} ({req.qty} pcs)")
        db.commit()
        return {
            "id": po.id,
            "po_number": po.po_number,
            "buyer_code": po.buyer_code,
            "bom_readiness_pct": po.bom_readiness_pct,
            "required_yarn_kg": req_kg,
            "risk": po.risk,
            "audit_hash": entry.entry_hash,
        }


@app.post(f"{settings.api_prefix}/pos/import-csv")
async def import_pos_csv(
    file: UploadFile = File(...),
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Zero-ERP Excel/CSV PO & Yarn BOM intake with formula-injection sanitization."""
    raw = await file.read()
    if not raw or len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV file must be non-empty and <= 2 MB.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    required_cols = {"po_number", "buyer_code", "supplier_name", "style", "qty"}
    if not reader.fieldnames or not required_cols.issubset({c.strip().lower() for c in reader.fieldnames}):
        raise HTTPException(
            status_code=422,
            detail=f"CSV must include columns: {sorted(required_cols)}",
        )

    imported, skipped = [], []
    with scoped_session(user.factory_id) as db:
        for row in reader:
            norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            po_num = sanitize_spreadsheet_cell(norm.get("po_number", ""))
            if not po_num:
                continue
            if db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_num).first():
                skipped.append(po_num)
                continue
            qty = max(1, int(float(norm.get("qty") or 1000)))
            grams = max(50, int(float(norm.get("grams_per_unit") or 200)))
            on_hand = max(0, int(float(norm.get("on_hand_kg") or 0)))
            days_cut = max(0, int(float(norm.get("days_to_cutoff") or 14)))
            air_usd = max(0.0, float(norm.get("air_freight_risk_usd") or 12000.0))
            req_kg = bom_required_kg(qty, grams, 10.0)
            readiness = min(100, int(round((on_hand / max(1, req_kg)) * 100)))
            risk = "critical" if readiness < 60 or days_cut <= 7 else "warning" if readiness < 90 else "healthy"

            db.add(
                PurchaseOrder(
                    id=f"po-{uuid.uuid4().hex[:8]}",
                    factory_id=user.factory_id,
                    po_number=po_num,
                    buyer_code=sanitize_spreadsheet_cell(norm.get("buyer_code", "Buyer-EU-07")),
                    supplier_name=sanitize_spreadsheet_cell(norm.get("supplier_name", "Supplier B (Gazipur)")),
                    style=sanitize_spreadsheet_cell(norm.get("style", "Export Knit Program")),
                    qty=qty,
                    etd=norm.get("etd") or "2026-12-28",
                    days_to_cutoff=days_cut,
                    vessel_name=sanitize_spreadsheet_cell(norm.get("vessel_name") or "MV Chattogram Feeder V.19"),
                    bom_readiness_pct=readiness,
                    status="At Risk" if risk == "critical" else "Cut-Off Watch" if risk == "warning" else "Ready to Ship",
                    risk=risk,
                    air_freight_risk_usd=air_usd,
                    unit_price_usd=float(norm.get("unit_price_usd") or 5.50),
                    cm_cost_usd=float(norm.get("cm_cost_usd") or 1.25),
                    notes="Imported via Zero-ERP CSV intake",
                )
            )
            db.add(
                BomItem(
                    id=f"bom-{uuid.uuid4().hex[:8]}",
                    factory_id=user.factory_id,
                    po_number=po_num,
                    material="Combed Cotton Yarn (30s)",
                    spec=f"{grams} g/unit + 10% wastage",
                    unit="kg",
                    is_yarn=True,
                    po_qty=qty,
                    grams_per_unit=grams,
                    wastage_pct=10.0,
                    on_hand=on_hand,
                    allocated=0,
                    unit_price_usd=3.20,
                    cm_impact_usd=0.42,
                )
            )
            imported.append(po_num)

        entry = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Imported POs CSV", f"{len(imported)} imported, {len(skipped)} skipped"
        )
        db.commit()
        return {
            "imported_count": len(imported),
            "imported_pos": imported,
            "skipped_pos": skipped,
            "audit_hash": entry.entry_hash,
        }


# --- BOM (Merchandiser only) ---
@app.get(f"{settings.api_prefix}/bom/{{po_number}}")
def get_bom(po_number: str, user: AuthContext = Depends(require_roles("Merchandiser"))):
    with scoped_session(user.factory_id) as db:
        items = db.query(BomItem).filter(BomItem.po_number == po_number).all()
        out = []
        for it in items:
            req = (
                bom_required_kg(it.po_qty, it.grams_per_unit, it.wastage_pct)
                if it.is_yarn and it.grams_per_unit
                else (it.fixed_required or it.po_qty)
            )
            free = max(0, it.on_hand - it.allocated)
            out.append({
                "id": it.id,
                "material": it.material,
                "unit": it.unit,
                "required": req,
                "on_hand": it.on_hand,
                "allocated": it.allocated,
                "free": free,
                "deficit": max(0, req - free),
                "unit_price_usd": it.unit_price_usd,
                "cm_impact_usd": it.cm_impact_usd,
            })
        return {"po_number": po_number, "items": out}


# --- OCR Challan Intake & Hard 422 Math Gate (Merchandiser only) ---
VALID_CHALLAN_UNITS = {"kg", "pcs"}


def _validate_po_and_bom_line(db, po_number: str, unit: str) -> tuple[PurchaseOrder, BomItem]:
    """Validate that po_number exists in factory scope and has a matching BOM line for unit."""
    po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_number).first()
    if not po:
        raise HTTPException(
            status_code=404,
            detail=f"Purchase order '{po_number}' not found in factory scope.",
        )
    if unit not in VALID_CHALLAN_UNITS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported unit '{unit}'. Allowed units: kg, pcs.",
        )
    if unit == "kg":
        bom_item = (
            db.query(BomItem)
            .filter(BomItem.po_number == po_number, BomItem.is_yarn == True, BomItem.unit == "kg")  # noqa: E712
            .first()
        )
    else:
        bom_item = (
            db.query(BomItem)
            .filter(BomItem.po_number == po_number, BomItem.unit == unit)
            .first()
        )
    if not bom_item:
        raise HTTPException(
            status_code=422,
            detail=f"No BOM line with unit '{unit}' exists for {po_number}.",
        )
    return po, bom_item


def _persist_pending_challan(
    db,
    factory_id: str,
    challan_no: str,
    po_number: str,
    supplier_name: str,
    material: str,
    unit: str,
    extracted_qty: float,
    extracted_unit_price_usd: float,
    extracted_total_usd: float,
    math_gate_passed: bool,
    needs_review: bool = False,
    ocr_engine: str = "manual_json",
) -> str:
    existing = db.query(ChallanUpload).filter(ChallanUpload.challan_no == challan_no).first()
    if existing and existing.status == "committed":
        raise HTTPException(status_code=409, detail=f"Challan {challan_no} already committed.")
    if existing:
        existing.po_number = po_number
        existing.supplier_name = supplier_name
        existing.material = material
        existing.unit = unit
        existing.extracted_qty = extracted_qty
        existing.extracted_unit_price_usd = extracted_unit_price_usd
        existing.extracted_total_usd = extracted_total_usd
        existing.math_gate_passed = math_gate_passed
        existing.needs_review = needs_review
        existing.ocr_engine = ocr_engine
        return existing.id
    challan_id = f"ch-{uuid.uuid4().hex[:8]}"
    db.add(
        ChallanUpload(
            id=challan_id,
            factory_id=factory_id,
            challan_no=challan_no,
            po_number=po_number,
            supplier_name=supplier_name,
            material=material,
            unit=unit,
            extracted_qty=extracted_qty,
            extracted_unit_price_usd=extracted_unit_price_usd,
            extracted_total_usd=extracted_total_usd,
            math_gate_passed=math_gate_passed,
            needs_review=needs_review,
            ocr_engine=ocr_engine,
            status="pending_review",
        )
    )
    return challan_id


class ChallanExtractRequest(BaseModel):
    challan_no: str
    po_number: str = "PO #409"
    supplier_name: str = "Supplier B (Gazipur)"
    material: str = "Combed Cotton Yarn (30s)"
    raw_qty: str
    raw_unit_price: str
    raw_total: str
    unit: str = "kg"


@app.post(f"{settings.api_prefix}/ocr/challans/extract")
def extract_challan_json(
    req: ChallanExtractRequest,
    user: AuthContext = Depends(require_roles("Merchandiser")),
):
    check_rate_limit(f"ocr:{user.factory_id}")
    res = run_ocr_extraction(
        challan_no=req.challan_no,
        po_number=req.po_number,
        supplier_name=req.supplier_name,
        material=req.material,
        raw_qty=req.raw_qty,
        raw_unit_price=req.raw_unit_price,
        raw_total=req.raw_total,
        unit=req.unit,
    )
    with scoped_session(user.factory_id) as db:
        _validate_po_and_bom_line(db, req.po_number, req.unit)
        challan_id = _persist_pending_challan(
            db=db,
            factory_id=user.factory_id,
            challan_no=req.challan_no,
            po_number=req.po_number,
            supplier_name=req.supplier_name,
            material=req.material,
            unit=req.unit,
            extracted_qty=res["extracted_qty"],
            extracted_unit_price_usd=res["extracted_unit_price_usd"],
            extracted_total_usd=res["extracted_total_usd"],
            math_gate_passed=res["math_gate_passed"],
        )
        db.commit()
    return {"id": challan_id, "needs_review": not res["math_gate_passed"], **res}


@app.post(f"{settings.api_prefix}/ocr/challans")
async def upload_challan_file(
    file: UploadFile | None = File(default=None),
    challan_no: str | None = Form(default=None),
    po_ref: str = Form(default="PO #409"),
    unit: str = Form(default="kg"),
    supplier_name: str = Form(default="Supplier B (Gazipur)"),
    material: str = Form(default="Combed Cotton Yarn (30s)"),
    raw_qty: str | None = Form(default=None),
    raw_unit_price: str | None = Form(default=None),
    raw_total: str | None = Form(default=None),
    user: AuthContext = Depends(require_roles("Merchandiser")),
):
    check_rate_limit(f"ocr:{user.factory_id}")
    effective_challan_no = (challan_no or "").strip() or f"CH-UPL-{uuid.uuid4().hex[:6].upper()}"
    clean_png = None
    if file is not None:
        raw = await file.read()
        _, clean_png = validate_and_sanitize_upload(raw, file.filename or "upload")

    has_fields = all(v is not None and v.strip() != "" for v in (raw_qty, raw_unit_price, raw_total))
    if has_fields:
        res = run_ocr_extraction(
            challan_no=effective_challan_no,
            po_number=po_ref,
            supplier_name=supplier_name,
            material=material,
            raw_qty=raw_qty or "",
            raw_unit_price=raw_unit_price or "",
            raw_total=raw_total or "",
            unit=unit,
            clean_png=clean_png,
        )
    elif clean_png is not None:
        res = run_image_ocr_extraction(
            challan_no=effective_challan_no,
            po_number=po_ref,
            supplier_name=supplier_name,
            material=material,
            clean_png=clean_png,
            unit=unit,
        )
    else:
        verdict = Verdict.MATH_MISMATCH
        res = {
            "challan_no": effective_challan_no,
            "po_number": po_ref,
            "supplier_name": supplier_name,
            "material": material,
            "unit": unit,
            "engine": "none",
            "stage1_preprocess": {"deskew_angle_deg": 0.0, "clahe_applied": False},
            "fields": [],
            "bangla_normalized": {"qty": "", "unit_price": "", "total": ""},
            "extracted_qty": 0.0,
            "extracted_unit_price_usd": 0.0,
            "extracted_total_usd": 0.0,
            "expected_total_usd": 0.0,
            "math_gate_passed": False,
            "needs_review": True,
            "verdict": verdict.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict].value,
        }

    with scoped_session(user.factory_id) as db:
        _validate_po_and_bom_line(db, po_ref, unit)
        challan_id = _persist_pending_challan(
            db=db,
            factory_id=user.factory_id,
            challan_no=effective_challan_no,
            po_number=po_ref,
            supplier_name=supplier_name,
            material=material,
            unit=unit,
            extracted_qty=res["extracted_qty"],
            extracted_unit_price_usd=res["extracted_unit_price_usd"],
            extracted_total_usd=res["extracted_total_usd"],
            math_gate_passed=res["math_gate_passed"],
            needs_review=res["needs_review"],
            ocr_engine=res.get("engine", "tesseract"),
        )
        db.commit()
    return {"id": challan_id, **res}


class PatchChallanReviewRequest(BaseModel):
    qty: float = Field(..., gt=0)
    unit_price_usd: float = Field(..., gt=0)
    total_usd: float = Field(..., gt=0)


@app.patch(f"{settings.api_prefix}/ocr/challans/{{challan_id}}")
def review_challan_fields(
    challan_id: str,
    body: PatchChallanReviewRequest,
    user: AuthContext = Depends(require_roles("Merchandiser")),
):
    """Phase 3 (B4): Human review/correction of OCR fields before commit."""
    with scoped_session(user.factory_id) as db:
        ch = db.query(ChallanUpload).filter(ChallanUpload.id == challan_id).first()
        if not ch:
            raise HTTPException(status_code=404, detail="Challan not found.")
        if ch.status == "committed":
            raise HTTPException(status_code=409, detail="Committed challan cannot be edited.")

        qty = to_decimal(body.qty)
        price = to_decimal(body.unit_price_usd)
        total = to_decimal(body.total_usd)
        passed, expected = verify_challan_math(qty, price, total)

        ch.extracted_qty = float(qty)
        ch.extracted_unit_price_usd = float(price)
        ch.extracted_total_usd = float(total)
        ch.math_gate_passed = passed
        ch.reviewed_by = user.user_id
        ch.needs_review = not passed
        db.commit()
        return {
            "id": ch.id,
            "challan_no": ch.challan_no,
            "po_number": ch.po_number,
            "extracted_qty": ch.extracted_qty,
            "extracted_unit_price_usd": ch.extracted_unit_price_usd,
            "extracted_total_usd": ch.extracted_total_usd,
            "expected_total_usd": float(expected),
            "math_gate_passed": passed,
            "needs_review": ch.needs_review,
            "reviewed_by": ch.reviewed_by,
        }


class CommitChallanRequest(BaseModel):
    qty: float | None = None
    unit_price_usd: float | None = None
    total_usd: float | None = None


@app.post(f"{settings.api_prefix}/ocr/challans/{{challan_id}}/commit")
def commit_challan(
    challan_id: str,
    body: CommitChallanRequest | None = None,
    user: AuthContext = Depends(require_roles("Merchandiser")),
):
    """Hard HTTP 422 on math mismatch; atomic conditional UPDATE blocks concurrent replay (409)."""
    with scoped_session(user.factory_id) as db:
        ch = db.query(ChallanUpload).filter(ChallanUpload.id == challan_id).first()
        if not ch:
            raise HTTPException(status_code=404, detail="Challan not found.")
        if ch.status == "committed":
            raise HTTPException(status_code=409, detail="Challan already committed (replay blocked).")
        has_inline_override = body is not None and any(
            v is not None for v in (body.qty, body.unit_price_usd, body.total_usd)
        )
        if ch.needs_review and not ch.reviewed_by and not has_inline_override:
            raise HTTPException(
                status_code=422,
                detail={
                    "verdict": Verdict.MATH_MISMATCH.value,
                    "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.MATH_MISMATCH].value,
                    "message": "Challan requires human review (PATCH /ocr/challans/{id}) before commit.",
                },
            )

        qty = to_decimal(body.qty if body and body.qty is not None else ch.extracted_qty)
        price = to_decimal(body.unit_price_usd if body and body.unit_price_usd is not None else ch.extracted_unit_price_usd)
        total = to_decimal(body.total_usd if body and body.total_usd is not None else ch.extracted_total_usd)

        if qty <= Decimal("0") or price <= Decimal("0") or total <= Decimal("0"):
            raise HTTPException(
                status_code=422,
                detail={
                    "verdict": Verdict.MATH_MISMATCH.value,
                    "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.MATH_MISMATCH].value,
                    "message": "Quantity, unit price, and total must all be strictly positive before commit.",
                },
            )

        passed, expected = verify_challan_math(qty, price, total)
        if not passed:
            raise HTTPException(
                status_code=422,
                detail={
                    "verdict": Verdict.MATH_MISMATCH.value,
                    "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.MATH_MISMATCH].value,
                    "message": f"Math gate failed: {qty} * {price} = {expected}, got {total}.",
                },
            )

        challan_no = ch.challan_no
        po_number = ch.po_number
        unit = ch.unit

        # Validate PO and BOM line exist before starting write transaction
        _validate_po_and_bom_line(db, po_number, unit)

        # End read transaction so the conditional UPDATE starts a clean write transaction
        # (avoids SQLite deferred read->write upgrade lock errors under concurrent requests).
        db.rollback()

        upd = db.execute(
            update(ChallanUpload)
            .where(
                ChallanUpload.id == challan_id,
                ChallanUpload.factory_id == user.factory_id,
                ChallanUpload.status == "pending_review",
            )
            .values(
                extracted_qty=float(qty),
                extracted_unit_price_usd=float(price),
                extracted_total_usd=float(total),
                math_gate_passed=True,
                status="committed",
            )
        )
        if upd.rowcount == 0:
            db.rollback()
            raise HTTPException(status_code=409, detail="Challan already committed (replay blocked).")

        db.add(
            StockLedgerEvent(
                id=f"ev-{uuid.uuid4().hex[:8]}",
                factory_id=user.factory_id,
                challan_id=challan_id,
                po_number=po_number,
                event_type="challan_in",
                delta_qty=float(qty),
                unit=unit,
                total_usd=float(total),
                actor_role=user.role,
            )
        )

        # Atomic closed-loop BOM & PO update in the same transaction
        po, bom_item = _validate_po_and_bom_line(db, po_number, unit)
        bom_item.on_hand += int(qty)
        req = (
            bom_required_kg(bom_item.po_qty, bom_item.grams_per_unit, bom_item.wastage_pct)
            if bom_item.is_yarn and bom_item.grams_per_unit
            else (bom_item.fixed_required or bom_item.po_qty)
        )
        free = max(0, bom_item.on_hand - bom_item.allocated)
        new_deficit = max(0, req - free)
        readiness = min(100, round((free / max(1, req)) * 100))

        if unit == "kg":
            po.bom_readiness_pct = readiness
            if new_deficit == 0:
                po.risk = "healthy"
                po.status = "Ready to Ship"
            elif new_deficit <= 400:
                po.risk = "warning"
                po.status = "Cut-Off Watch"
            else:
                po.risk = "critical"
                po.status = "At Risk"

        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Challan Committed",
            f"{challan_no} (+{int(qty)} {unit} to {po_number})",
        )
        db.commit()
        return {
            "status": "committed",
            "challan_id": challan_id,
            "challan_no": challan_no,
            "po_number": po_number,
            "unit": unit,
            "required_kg": req if unit == "kg" else None,
            "on_hand_kg": bom_item.on_hand if unit == "kg" else None,
            "free_kg": free if unit == "kg" else None,
            "new_deficit_kg": new_deficit if unit == "kg" else None,
            "bom_readiness_pct": po.bom_readiness_pct,
            "audit_hash": audit.entry_hash,
            "verdict": Verdict.SUPPORTED_APPROVED.value,
        }


# --- Switch Optimizer (Decimal + SciPy MILP + S4 Buying House Allowlist) ---
class SwitchSimulateRequest(BaseModel):
    deficit_kg: int = Field(default=1400, ge=0)
    moq_kg: int = Field(default=1500, ge=0)
    ud_days: int = Field(default=2, ge=0, le=30)
    days_to_cutoff: int = Field(default=9, ge=1, le=60)
    air_freight_usd: float = Field(default=28000.0, ge=0)
    mill_premium_usd: float = Field(default=1850.0, ge=0)
    ud_fee_usd: float = Field(default=350.0, ge=0)
    partial_air_freight: bool = False
    tonnes: float = Field(default=2.5, ge=0)
    km: float = Field(default=7500.0, ge=0)


@app.post(f"{settings.api_prefix}/switch/simulate")
def simulate_switch(req: SwitchSimulateRequest, user: AuthContext = Depends(get_current_user)):
    res = evaluate_switch(
        deficit_kg=req.deficit_kg,
        moq_kg=req.moq_kg,
        ud_days=req.ud_days,
        days_to_cutoff=req.days_to_cutoff,
        air_freight_usd=to_decimal(req.air_freight_usd),
        mill_premium_usd=to_decimal(req.mill_premium_usd),
        ud_fee_usd=to_decimal(req.ud_fee_usd),
        partial_air_freight=req.partial_air_freight,
        tonnes=req.tonnes,
        km=req.km,
    )
    if user.is_buying_house:
        return BuyingHouseSwitchOut(
            feasible=res["feasible"],
            misses_cutoff=res["misses_cutoff"],
            mill_delivery_day=res["mill_delivery_day"],
            below_moq=res["below_moq"],
            deadstock_kg=res["deadstock_kg"],
            confidence_pct=res["confidence_pct"],
            co2e_avoided_tonnes=res["co2e_avoided_tonnes"],
            verdict=res["verdict"].value,
            directive=res["directive"].value,
        ).model_dump()

    milp_res = optimize_switch_milp(
        deficit_kg=req.deficit_kg,
        moq_kg=req.moq_kg,
        air_freight_usd=res["effective_air_freight_usd"],
        mill_premium_usd=req.mill_premium_usd,
        ud_fee_usd=req.ud_fee_usd,
        ud_days=req.ud_days,
        days_to_cutoff=req.days_to_cutoff,
    )
    return {
        **res,
        "verdict": res["verdict"].value,
        "directive": res["directive"].value,
        "milp": milp_res,
    }


class SaveSwitchDecisionRequest(SwitchSimulateRequest):
    po_number: str = "PO #409"


def _current_yarn_on_hand(db, po_number: str) -> int:
    yarn = db.query(BomItem).filter(BomItem.po_number == po_number, BomItem.is_yarn == True).first()  # noqa: E712
    if not yarn:
        raise HTTPException(status_code=404, detail=f"No yarn BOM line found for {po_number}.")
    return int(yarn.on_hand)


@app.post(f"{settings.api_prefix}/switch/decisions")
def save_switch_decision(
    req: SaveSwitchDecisionRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Phase 1 (B2): Persist an accepted switch simulation with current inventory_revision."""
    res = evaluate_switch(
        deficit_kg=req.deficit_kg,
        moq_kg=req.moq_kg,
        ud_days=req.ud_days,
        days_to_cutoff=req.days_to_cutoff,
        air_freight_usd=to_decimal(req.air_freight_usd),
        mill_premium_usd=to_decimal(req.mill_premium_usd),
        ud_fee_usd=to_decimal(req.ud_fee_usd),
        partial_air_freight=req.partial_air_freight,
        tonnes=req.tonnes,
        km=req.km,
    )
    if not res["feasible"]:
        raise HTTPException(
            status_code=422,
            detail={
                "verdict": res["verdict"].value,
                "directive": res["directive"].value,
                "message": f"Cannot save switch decision with verdict {res['verdict'].value}.",
            },
        )

    with scoped_session(user.factory_id) as db:
        inv_rev = _current_yarn_on_hand(db, req.po_number)
        dec_id = f"swd-{uuid.uuid4().hex[:8]}"
        dec = SwitchDecision(
            id=dec_id,
            factory_id=user.factory_id,
            po_number=req.po_number,
            inventory_revision=inv_rev,
            deficit_kg=req.deficit_kg,
            moq_kg=req.moq_kg,
            ud_days=req.ud_days,
            days_to_cutoff=req.days_to_cutoff,
            mill_lead_days=res["mill_lead_days"],
            deadstock_kg=res["deadstock_kg"],
            reallocated_kg=0,
            air_freight_usd=req.air_freight_usd,
            mill_premium_usd=req.mill_premium_usd,
            ud_fee_usd=req.ud_fee_usd,
            effective_air_freight_usd=res["effective_air_freight_usd"],
            net_savings_usd=res["net_savings_usd"],
            tonnes=req.tonnes,
            km=req.km,
            co2e_avoided_exact_tonnes=res["co2e_avoided_exact_tonnes"],
            co2e_avoided_tonnes=res["co2e_avoided_tonnes"],
            feasible=True,
            verdict=res["verdict"].value,
            directive=res["directive"].value,
            status="saved",
            created_by=user.user_id,
        )
        db.add(dec)
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Switch Decision Saved",
            f"{dec_id} for {req.po_number} (deficit={req.deficit_kg}kg, MOQ={req.moq_kg}kg, rev={inv_rev})",
        )
        db.commit()
        return {
            "id": dec.id,
            "po_number": dec.po_number,
            "inventory_revision": dec.inventory_revision,
            "deficit_kg": dec.deficit_kg,
            "moq_kg": dec.moq_kg,
            "ud_days": dec.ud_days,
            "days_to_cutoff": dec.days_to_cutoff,
            "deadstock_kg": dec.deadstock_kg,
            "reallocated_kg": dec.reallocated_kg,
            "net_savings_usd": dec.net_savings_usd,
            "co2e_avoided_exact_tonnes": dec.co2e_avoided_exact_tonnes,
            "co2e_avoided_tonnes": dec.co2e_avoided_tonnes,
            "co2e_inputs": res["co2e_inputs"],
            "verdict": dec.verdict,
            "directive": dec.directive,
            "status": dec.status,
            "audit_hash": audit.entry_hash,
        }


class ReallocateMoqRequest(BaseModel):
    decision_id: str
    target_po_number: str = "PO #412"
    kg: int = Field(..., gt=0)


@app.post(f"{settings.api_prefix}/switch/reallocate")
def reallocate_moq_surplus(
    req: ReallocateMoqRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Phase 1 (B2): Reserve MOQ surplus capped by min(remaining_surplus, target uncovered demand)."""
    with scoped_session(user.factory_id) as db:
        dec = db.query(SwitchDecision).filter(SwitchDecision.id == req.decision_id).first()
        if not dec:
            raise HTTPException(status_code=404, detail="Switch decision not found.")

        cur_rev = _current_yarn_on_hand(db, dec.po_number)
        if cur_rev != dec.inventory_revision:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "stale_inventory",
                    "message": (
                        f"Inventory on {dec.po_number} changed from {dec.inventory_revision} kg "
                        f"to {cur_rev} kg since decision was saved."
                    ),
                },
            )

        target_po, target_yarn = _validate_po_and_bom_line(db, req.target_po_number, "kg")
        target_req = bom_required_kg(target_yarn.po_qty, target_yarn.grams_per_unit or 0, target_yarn.wastage_pct)
        target_free = max(0, target_yarn.on_hand - target_yarn.allocated)
        target_uncovered = max(0, target_req - target_free)

        remaining_surplus = max(0, dec.deadstock_kg - dec.reallocated_kg)
        allowed_kg = min(remaining_surplus, target_uncovered)
        if req.kg > allowed_kg:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Requested {req.kg} kg exceeds allowed reallocation {allowed_kg} kg "
                    f"(remaining MOQ surplus={remaining_surplus} kg, target uncovered demand={target_uncovered} kg)."
                ),
            )

        dec.reallocated_kg += req.kg
        dec.status = "reallocated"
        target_yarn.on_hand += req.kg
        new_target_free = max(0, target_yarn.on_hand - target_yarn.allocated)
        new_target_deficit = max(0, target_req - new_target_free)
        new_readiness = min(100, round((new_target_free / max(1, target_req)) * 100))
        target_po.bom_readiness_pct = new_readiness

        db.add(
            StockLedgerEvent(
                id=f"ev-{uuid.uuid4().hex[:8]}",
                factory_id=user.factory_id,
                challan_id=None,
                po_number=req.target_po_number,
                event_type="moq_reallocation",
                delta_qty=float(req.kg),
                unit="kg",
                total_usd=0.0,
                actor_role=user.role,
            )
        )
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "MOQ Surplus Reallocated",
            f"{req.kg} kg from {dec.id} ({dec.po_number}) -> {req.target_po_number}",
        )
        db.commit()
        return {
            "status": "reallocated",
            "decision_id": dec.id,
            "target_po_number": req.target_po_number,
            "reallocated_kg": req.kg,
            "total_reallocated_kg": dec.reallocated_kg,
            "remaining_surplus_kg": max(0, dec.deadstock_kg - dec.reallocated_kg),
            "target_new_deficit_kg": new_target_deficit,
            "target_bom_readiness_pct": new_readiness,
            "audit_hash": audit.entry_hash,
        }


@app.post(f"{settings.api_prefix}/switch/decisions/{{decision_id}}/drafts")
def generate_drafts_from_decision(
    decision_id: str,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Phase 1 (B3): Generate/update the 3 approval drafts from a saved feasible switch decision."""
    with scoped_session(user.factory_id) as db:
        dec = db.query(SwitchDecision).filter(SwitchDecision.id == decision_id).first()
        if not dec:
            raise HTTPException(status_code=404, detail="Switch decision not found.")
        if not dec.feasible:
            raise HTTPException(status_code=422, detail="Cannot generate drafts from an infeasible decision.")

        cur_rev = _current_yarn_on_hand(db, dec.po_number)
        if cur_rev != dec.inventory_revision:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "stale_inventory",
                    "message": (
                        f"Inventory on {dec.po_number} changed from {dec.inventory_revision} kg "
                        f"to {cur_rev} kg since decision was saved."
                    ),
                },
            )

        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == dec.po_number).first()
        buyer_code = po.buyer_code if po else "Buyer-EU-07"

        specs = [
            (
                f"apr-waiver-{dec.id}",
                "Buyer Mill-Waiver Request",
                "Buyer Mill-Waiver",
                f"Sourcing Desk — {buyer_code}",
                f"Mill Substitution Waiver Request — {dec.po_number} ({dec.deficit_kg:,} kg deficit)",
                (
                    f"Gazipur Knit Ltd. requests formal mill-waiver confirmation under §4.1 to source "
                    f"{dec.deficit_kg:,} kg 30s combed cotton yarn from pre-approved Mill C (Savar EPZ) "
                    f"with {dec.ud_days}-day BGMEA UD turnaround."
                ),
                f"Protects ${dec.effective_air_freight_usd:,.0f} air-freight exposure; zero unit price change to buyer.",
                False,
                False,
            ),
            (
                f"apr-ud-{dec.id}",
                "BGMEA UD Amendment Filing",
                "UD Amendment",
                "BGMEA UD Desk / Commercial Compliance",
                f"UD Amendment — {dec.po_number} Yarn Allocation Transfer (Mill C, {dec.moq_kg:,} kg MOQ)",
                (
                    f"Reallocate {dec.moq_kg:,} kg 30s Combed Cotton Yarn from Supplier B to Mill C (Savar EPZ). "
                    f"Statutory Fee: ${dec.ud_fee_usd:,.0f}. Processing window: {dec.ud_days} days."
                ),
                f"UD amendment fee: ${dec.ud_fee_usd:,.0f} · Processing window: {dec.ud_days} days.",
                True,
                True,
            ),
            (
                f"apr-po-{dec.id}",
                f"Mill C Purchase Order ({dec.po_number}-R)",
                "Supplier PO",
                "Mill C (Savar EPZ) — Sales Desk",
                f"Urgent Yarn PO — {dec.moq_kg:,} kg 30s Combed Cotton (MOQ Lot, Surplus {dec.deadstock_kg:,} kg)",
                (
                    f"Mill C (Savar EPZ) {dec.moq_kg:,} kg 30s Combed Cotton Yarn. "
                    f"Mill Premium: +${dec.mill_premium_usd:,.0f}. Net factory savings: ${dec.net_savings_usd:,.0f}."
                ),
                f"Mill C premium +${dec.mill_premium_usd:,.0f} + UD ${dec.ud_fee_usd:,.0f} = ${dec.net_savings_usd:,.0f} net savings.",
                True,
                True,
            ),
        ]

        created = []
        for did, title, cat, recip, subj, body_txt, fin, mask, md_req in specs:
            rec = db.query(ApprovalDraftRecord).filter(ApprovalDraftRecord.id == did).first()
            if rec is None:
                rec = ApprovalDraftRecord(
                    id=did,
                    factory_id=user.factory_id,
                    decision_id=dec.id,
                    title=title,
                    category=cat,
                    po_number=dec.po_number,
                    buyer_code=buyer_code,
                    recipient=recip,
                    status="Pending",
                    subject=subj,
                    body=body_txt,
                    financial_summary=fin,
                    requires_price_masking=mask,
                    requires_md_approval=md_req,
                    version=1,
                    co2e_tonnes=dec.tonnes,
                    co2e_km=dec.km,
                    co2e_avoided_exact_tonnes=dec.co2e_avoided_exact_tonnes,
                    co2e_avoided_tonnes=dec.co2e_avoided_tonnes,
                )
                db.add(rec)
            created.append(rec)

        dec.status = "drafts_generated"
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Approval Drafts Generated",
            f"3 drafts generated from decision {dec.id} ({dec.po_number})",
        )
        db.commit()
        return {
            "decision_id": dec.id,
            "audit_hash": audit.entry_hash,
            "drafts": [_serialize_approval(d) for d in created],
        }


# --- Suppliers (XGBoost + Cold-Start + k >= 5 Benchmarks) ---
@app.get(f"{settings.api_prefix}/suppliers")
def get_suppliers(user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id) as db:
        return score_suppliers_xgboost(db, user.factory_id)


@app.get(f"{settings.api_prefix}/suppliers/{{global_supplier_key}}/benchmarks")
def get_supplier_benchmarks(global_supplier_key: str, user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id) as db:
        return get_k_anonymous_benchmarks(db, global_supplier_key)


# --- Copilot (Whitelisted SQL + Pre-LLM Redaction + ChromaDB RAG) ---
class CopilotQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)


@app.post(f"{settings.api_prefix}/copilot/query")
def query_copilot(
    req: CopilotQueryRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    check_rate_limit(f"copilot:{user.factory_id}")
    with scoped_session(user.factory_id, user.buyer_scope_id) as db:
        return run_copilot_query(db, user, req.query)


# --- Approvals & Waiver PDF (B3: CRUD, Optimistic Locking, Stale Inventory Gate, Dynamic PDF) ---
VALID_DECIDE_STATUSES = {"Submitted for MD", "Approved", "Rejected", "Changes Requested"}


def _serialize_approval(d: ApprovalDraftRecord) -> dict:
    return {
        "id": d.id,
        "decision_id": d.decision_id,
        "title": d.title,
        "category": d.category,
        "po_number": d.po_number,
        "buyer_code": d.buyer_code,
        "recipient": d.recipient,
        "status": d.status,
        "subject": d.subject,
        "body": d.body,
        "financial_summary": d.financial_summary,
        "requires_price_masking": d.requires_price_masking,
        "requires_md_approval": d.requires_md_approval,
        "version": d.version,
        "co2e_tonnes": d.co2e_tonnes,
        "co2e_km": d.co2e_km,
        "co2e_avoided_exact_tonnes": d.co2e_avoided_exact_tonnes,
        "co2e_avoided_tonnes": d.co2e_avoided_tonnes,
        "audit_hash": d.audit_hash,
        "decided_at": d.decided_at,
        "decided_by": d.decided_by,
        "locked_at": d.locked_at,
    }


@app.get(f"{settings.api_prefix}/approvals")
def list_approvals(user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD"))):
    with scoped_session(user.factory_id) as db:
        drafts = db.query(ApprovalDraftRecord).all()
        return {"approvals": [_serialize_approval(d) for d in drafts]}


class PatchApprovalRequest(BaseModel):
    subject: str | None = None
    body: str | None = None
    version: int = Field(..., ge=1)


@app.patch(f"{settings.api_prefix}/approvals/{{draft_id}}")
def patch_approval(
    draft_id: str,
    req: PatchApprovalRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    with scoped_session(user.factory_id) as db:
        draft = db.query(ApprovalDraftRecord).filter(ApprovalDraftRecord.id == draft_id).first()
        if not draft:
            raise HTTPException(status_code=404, detail="Approval draft not found.")
        if draft.status in ("Approved", "Rejected"):
            raise HTTPException(status_code=409, detail="Locked draft cannot be edited.")
        if draft.version != req.version:
            raise HTTPException(
                status_code=409,
                detail=f"Version conflict: expected {draft.version}, got {req.version}.",
            )
        if req.subject is not None:
            draft.subject = req.subject
        if req.body is not None:
            draft.body = req.body
        draft.version += 1
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Approval Draft Edited",
            f"{draft.id} (v{draft.version})",
        )
        draft.audit_hash = audit.entry_hash
        db.commit()
        return _serialize_approval(draft)


class DecideApprovalRequest(BaseModel):
    status: str


@app.post(f"{settings.api_prefix}/approvals/{{draft_id}}/decide")
def decide_approval(
    draft_id: str,
    req: DecideApprovalRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    if req.status not in VALID_DECIDE_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid approval status '{req.status}'. Allowed: {sorted(VALID_DECIDE_STATUSES)}.",
        )
    with scoped_session(user.factory_id) as db:
        draft = db.query(ApprovalDraftRecord).filter(ApprovalDraftRecord.id == draft_id).first()
        if not draft:
            raise HTTPException(status_code=404, detail="Approval draft not found.")
        if draft.status in ("Approved", "Rejected"):
            raise HTTPException(status_code=409, detail="Signed draft is permanently locked.")

        # B2/B3 stale-inventory check if linked to a saved SwitchDecision
        if draft.decision_id and req.status in ("Submitted for MD", "Approved"):
            dec = db.query(SwitchDecision).filter(SwitchDecision.id == draft.decision_id).first()
            if dec:
                cur_rev = _current_yarn_on_hand(db, dec.po_number)
                if cur_rev != dec.inventory_revision:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "stale_inventory",
                            "message": (
                                f"Inventory on {dec.po_number} changed from {dec.inventory_revision} kg "
                                f"to {cur_rev} kg since decision {dec.id} was saved."
                            ),
                        },
                    )

        if draft.requires_md_approval and req.status in ("Approved", "Rejected") and user.role != "Factory MD":
            raise HTTPException(
                status_code=403,
                detail="Only Factory MD can grant final approval on high-value PO / UD drafts.",
            )

        draft.status = req.status
        now_str = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
        if req.status in ("Approved", "Rejected"):
            draft.locked_at = now_str
            draft.decided_at = now_str
            draft.decided_by = user.user_id

        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, req.status,
            f"{draft.id} | {draft.title} | {draft.subject}",
        )
        draft.audit_hash = audit.entry_hash
        db.commit()
        return {
            "id": draft.id,
            "status": draft.status,
            "version": draft.version,
            "locked_at": draft.locked_at,
            "decided_at": draft.decided_at,
            "decided_by": draft.decided_by,
            "audit_hash": audit.entry_hash,
        }


@app.get(f"{settings.api_prefix}/approvals/{{draft_id}}/pdf")
def export_approval_pdf(draft_id: str, user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD"))):
    with scoped_session(user.factory_id) as db:
        draft = db.query(ApprovalDraftRecord).filter(ApprovalDraftRecord.id == draft_id).first()
        if not draft:
            raise HTTPException(status_code=404, detail="Approval draft not found.")
        pdf_bytes = generate_waiver_and_carbon_pdf(
            po_number=draft.po_number,
            buyer_code=draft.buyer_code,
            subject=draft.subject,
            body=draft.body,
            co2e_avoided_tonnes=draft.co2e_avoided_tonnes,
            audit_hash=draft.audit_hash or "pending-unapproved-draft",
            status_label=draft.status,
            co2e_tonnes=draft.co2e_tonnes,
            co2e_km=draft.co2e_km,
            co2e_exact_tonnes=draft.co2e_avoided_exact_tonnes,
            decided_at=draft.decided_at,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{draft.id}_waiver_carbon.pdf"'},
        )
