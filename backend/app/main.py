from collections import defaultdict
import csv
from decimal import Decimal
import io
import math
import time
from typing import Annotated, Literal
import uuid

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, update

from app.config import settings
from app.core.auth import (
    VALID_ROLES,
    AuthContext,
    BuyingHousePoOut,
    BuyingHouseSupplierOut,
    BuyingHouseSwitchOut,
    create_access_token,
    get_current_user,
    require_roles,
)
from app.core.calc import bom_required_kg, evaluate_switch, sanitize_spreadsheet_cell, to_decimal, verify_challan_math
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import (
    ApprovalDraftRecord,
    AuditLogRecord,
    BomItem,
    ChallanUpload,
    PurchaseOrder,
    StockLedgerEvent,
    Supplier,
    SwitchDecision,
)
from app.db.seed import SCENARIO, reset_demo_database, seed_database
from app.db.session import append_audit_log, init_db, scoped_session, verify_audit_chain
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

# Bounded finite numeric types (S-5: reject Infinity/NaN at schema boundary)
Money = Annotated[float, Field(ge=0.0, le=1_000_000_000.0, allow_inf_nan=False)]
Qty = Annotated[float, Field(gt=0.0, le=100_000_000.0, allow_inf_nan=False)]

ADJ_AUTO_KG = 200
ADJ_AUTO_PCT = 0.05

OPENAPI_TAGS = [
    {
        "name": "Health & Demo",
        "description": "Liveness/readiness probes and sandbox database reset for live demos.",
    },
    {
        "name": "Authentication",
        "description": "Issues role-scoped JWT Bearer tokens (`Merchandiser`, `Factory MD`, `Buying House`).",
    },
    {
        "name": "Dashboard",
        "description": "KPI aggregation endpoint with automatic Buying House privacy masking (`Buyer-EU-07`).",
    },
    {
        "name": "Purchase Orders",
        "description": "Zero-ERP purchase order listing, manual creation, and CSV bulk import with formula-injection sanitization.",
    },
    {
        "name": "BOM & Inventory Ledger",
        "description": "Bill of Materials tracking, optimistic-locked stock updates, append-only ledger events, MD approval queue, and reconciliation.",
    },
    {
        "name": "OCR Challans",
        "description": "Bangla/English delivery challan OCR (PNG/JPEG/PDF), manual field review, Decimal math gate, and atomic ledger commit.",
    },
    {
        "name": "Switch Optimizer",
        "description": "Constrained SciPy MILP mill-switch simulation, decision persistence, MOQ surplus reallocation, and draft generation.",
    },
    {
        "name": "Suppliers & ML Risk",
        "description": "XGBoost supplier delay risk scoring (with cold-start fallback) and k-anonymous industry benchmarks.",
    },
    {
        "name": "Contract Copilot",
        "description": "RBAC-scoped ChromaDB RAG + parameterized ORM copilot with pre-LLM PII/price redaction.",
    },
    {
        "name": "Approvals & Audit",
        "description": "Human-in-the-loop approval drafts, MD-only spend sign-off, SHA-256 hash-chain audit verification, and ReportLab PDF export.",
    },
]

APP_DESCRIPTION = """
Predictive supply-chain control tower, Zero-ERP Excel/CSV overlay, and contract copilot for **Bangladesh RMG export factories** (*Aethermind 2026 — Track 2.5, Team AlterEGO*).

### Authentication & RBAC
Most endpoints require a **JWT Bearer token** obtained via `POST /api/v1/auth/demo-switch` (when `DEMO_MODE=true`).
Pass the token in the header: `Authorization: Bearer <access_token>`.

| Role | Scope & Access |
| :--- | :--- |
| **`Merchandiser`** | Full factory PO, BOM, OCR challan intake, Switch Optimizer, Copilot, and draft creation. |
| **`Factory MD`** | Executive approval sign-off, demo reset, large stock adjustment decisions, and audit verification. |
| **`Buying House`** | Strictly scoped to `Buyer-EU-07` via SQLAlchemy hooks & Pydantic allowlists — **zero pricing, CM, or air-freight fields are ever returned**. |
"""

app = FastAPI(
    title=settings.app_name,
    description=APP_DESCRIPTION,
    version="2.0.0",
    contact={"name": "Team AlterEGO — Aethermind 2026 (BUCC)", "url": "https://github.com/yeaminsjy20/SupplyChainGuardianAI"},
    license_info={"name": "MIT License", "url": "https://opensource.org/licenses/MIT"},
    openapi_tags=OPENAPI_TAGS,
    docs_url="/docs" if settings.demo_mode else None,
    redoc_url="/redoc" if settings.demo_mode else None,
    openapi_url="/openapi.json" if settings.demo_mode else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

# Bounded in-memory sliding-window rate limiter (use Redis in multi-worker production)
_RATE_BUCKET: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(client_key: str, limit: int = 30, window_s: int = 60) -> None:
    now = time.time()
    if len(_RATE_BUCKET) > 5000:
        stale_keys = [k for k, v in _RATE_BUCKET.items() if not v or (now - v[-1]) >= window_s]
        for k in stale_keys:
            _RATE_BUCKET.pop(k, None)
    hits = [t for t in _RATE_BUCKET[client_key] if now - t < window_s]
    if len(hits) >= limit:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded.",
            headers={"Retry-After": str(window_s)},
        )
    hits.append(now)
    _RATE_BUCKET[client_key] = hits


@app.exception_handler(RequestValidationError)
async def _safe_validation_exception_handler(_request: Request, exc: RequestValidationError):
    """Ensure non-finite float inputs (Infinity/NaN) return clean HTTP 422 instead of 500."""
    def _sanitize(obj):
        if isinstance(obj, float) and not math.isfinite(obj):
            return str(obj)
        if isinstance(obj, dict):
            return {k: _sanitize(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_sanitize(v) for v in obj]
        return obj

    return JSONResponse(status_code=422, content={"detail": _sanitize(exc.errors())})


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    resp: Response = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path in ("/docs", "/docs/oauth2-redirect", "/redoc"):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://fastapi.tiangolo.com;"
        )
    else:
        resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if request.url.path.startswith(settings.api_prefix):
        resp.headers["Cache-Control"] = "no-store"
    if request.headers.get("x-forwarded-proto") == "https":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resp


@app.on_event("startup")
def on_startup():
    settings.validate_production_security()
    init_db()
    seed_database()
    load_delay_model()
    get_chroma_collection()


# --- Health Probes ---
@app.get(
    f"{settings.api_prefix}/health",
    tags=["Health & Demo"],
    summary="Liveness probe",
    description="Returns basic service health metadata. No authentication required.",
)
def health():
    return {"status": "ok", "service": settings.app_name, "version": "2.0.0"}


@app.get(
    f"{settings.api_prefix}/health/ready",
    tags=["Health & Demo"],
    summary="Readiness probe",
    description="Checks database seed count, ChromaDB RAG chunk count, XGBoost model load state, Tesseract languages, and optimizer availability. No authentication required.",
)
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


@app.post(
    f"{settings.api_prefix}/demo/reset",
    tags=["Health & Demo"],
    summary="Reset demo sandbox database",
    description="Resets the active sandbox factory database back to the canonical scenario. **RBAC:** `Factory MD` only. **Errors:** `401` unauthenticated, `403` wrong role, `404` if `DEMO_MODE=false`.",
)
def demo_reset(user: AuthContext = Depends(require_roles("Factory MD"))):
    if not settings.demo_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    reset_demo_database(factory_id=user.factory_id)
    with scoped_session(user.factory_id) as db:
        append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Demo Database Reset",
            f"Reset sandbox factory {user.factory_id}",
        )
        db.commit()
    return {
        "status": "reset",
        "reset_by": user.role,
        "factory_id": user.factory_id,
        "scenario_version": SCENARIO["scenario_version"],
        "reference_date": SCENARIO["reference_date"],
        "po_409_deficit_kg": SCENARIO["po_409"]["deficit_kg"],
    }


# --- Auth (S2: Demo switch strictly gated behind DEMO_MODE=true) ---
class DemoSwitchRequest(BaseModel):
    role: str
    factory_id: str | None = None


@app.post(
    f"{settings.api_prefix}/auth/demo-switch",
    tags=["Authentication"],
    summary="Issue demo JWT Bearer token for a role",
    description="Generates a short-lived HS256 JWT bound to the sandbox demo factory for one of `Merchandiser`, `Factory MD`, or `Buying House` (scoped to `Buyer-EU-07`). **Errors:** `400` invalid role, `404` if `DEMO_MODE=false`, `429` rate limit exceeded.",
)
def auth_demo_switch(req: DemoSwitchRequest, request: Request):
    if not settings.demo_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    ip = request.client.host if request.client else "unknown"
    check_rate_limit(f"auth:{ip}", limit=60)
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


# --- Dashboard (S4: buyer-scoped yarn deficit aggregation) ---
@app.get(
    f"{settings.api_prefix}/dashboard",
    tags=["Dashboard"],
    summary="Get dashboard KPI summary",
    description="Aggregates active/at-risk PO counts, yarn deficit, and air-freight risk. **RBAC:** Any authenticated role. For `Buying House`, `air_freight_risk_usd` is masked to `null` (`privacy_masked: true`) and scoped to `Buyer-EU-07`. **Errors:** `401` unauthenticated.",
)
def get_dashboard(user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id, user.buyer_scope_id) as db:
        pos = db.query(PurchaseOrder).all()
        visible_po_numbers = {p.po_number for p in pos}
        all_yarns = (
            db.query(BomItem)
            .filter(BomItem.is_yarn == True, BomItem.po_number.in_(visible_po_numbers))  # noqa: E712
            .all()
            if visible_po_numbers
            else []
        )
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
@app.get(
    f"{settings.api_prefix}/pos",
    tags=["Purchase Orders"],
    summary="List purchase orders",
    description="Returns tenant-scoped POs. **RBAC:** Any authenticated role. `Buying House` responses use `BuyingHousePoOut` allowlist (scoped to `Buyer-EU-07`, zero pricing/CM/air-freight fields). **Errors:** `401` unauthenticated.",
)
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
    etd: str = Field(default="2026-12-28", max_length=32)
    days_to_cutoff: int = Field(default=14, ge=0, le=180)
    vessel_name: str = Field(default="MV Chattogram Feeder V.19", max_length=120)
    air_freight_risk_usd: Money = 15000.0
    unit_price_usd: Money = 5.50
    cm_cost_usd: Money = 1.25
    grams_per_unit: int = Field(default=200, ge=50, le=2000)
    wastage_pct: Annotated[float, Field(ge=0.0, le=40.0, allow_inf_nan=False)] = 10.0
    on_hand_kg: int = Field(default=0, ge=0, le=100_000_000)
    notes: str = Field(default="", max_length=500)


@app.post(
    f"{settings.api_prefix}/pos",
    status_code=201,
    tags=["Purchase Orders"],
    summary="Create a purchase order",
    description="Creates a new PO and its primary yarn BOM line with spreadsheet formula-injection sanitization and optional opening stock ledger event. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `409` duplicate PO number, `422` validation error.",
)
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
        bom_id = f"bom-{uuid.uuid4().hex[:8]}"
        bom = BomItem(
            id=bom_id,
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
            inventory_rev=0,
            unit_price_usd=3.20,
            cm_impact_usd=0.42,
        )
        db.add(po)
        db.add(bom)
        if req.on_hand_kg > 0:
            db.add(
                StockLedgerEvent(
                    id=f"ev-{uuid.uuid4().hex[:8]}",
                    factory_id=user.factory_id,
                    challan_id=None,
                    bom_item_id=bom_id,
                    po_number=po_num,
                    event_type="opening_balance",
                    delta_qty=float(req.on_hand_kg),
                    unit="kg",
                    total_usd=0.0,
                    actor_user_id=user.user_id,
                    actor_role=user.role,
                    reason_code="OPENING_BALANCE",
                    note=f"Initial balance entered when creating {po_num}",
                    before_qty=0.0,
                    after_qty=float(req.on_hand_kg),
                    status="posted",
                )
            )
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


def _parse_finite_float(raw: str | None, field: str, default: float, min_val: float = 0.0, max_val: float = 1e9) -> float:
    if raw is None or raw == "":
        return default
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f"{field} must be a finite number")
    if val < min_val or val > max_val:
        raise ValueError(f"{field} must be between {min_val} and {max_val}")
    return val


@app.post(
    f"{settings.api_prefix}/pos/import-csv",
    tags=["Purchase Orders"],
    summary="Bulk import POs from CSV",
    description="Uploads a CSV sheet of POs for Zero-ERP onboarding with formula-injection sanitization and SHA-256 audit logging. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `400`/`422` invalid CSV.",
)
async def import_pos_csv(
    file: UploadFile = File(...),
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Zero-ERP Excel/CSV PO & Yarn BOM intake with formula-injection sanitization & row validation."""
    check_rate_limit(f"csv:{user.user_id}", limit=20)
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

    imported, skipped, errors = [], [], []
    max_rows = 2000
    with scoped_session(user.factory_id) as db:
        for row_idx, row in enumerate(reader, start=2):
            if row_idx - 1 > max_rows:
                errors.append({"row": row_idx, "field": "file", "message": f"CSV exceeds maximum of {max_rows} rows."})
                break
            norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            po_num = sanitize_spreadsheet_cell(norm.get("po_number", "")[:32])
            if not po_num:
                continue
            if db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_num).first():
                skipped.append(po_num)
                continue
            try:
                qty = int(round(_parse_finite_float(norm.get("qty"), "qty", 1000.0, 1.0, 1_000_000.0)))
                grams = int(round(_parse_finite_float(norm.get("grams_per_unit"), "grams_per_unit", 200.0, 50.0, 2000.0)))
                on_hand = int(round(_parse_finite_float(norm.get("on_hand_kg"), "on_hand_kg", 0.0, 0.0, 100_000_000.0)))
                days_cut = int(round(_parse_finite_float(norm.get("days_to_cutoff"), "days_to_cutoff", 14.0, 0.0, 180.0)))
                air_usd = _parse_finite_float(norm.get("air_freight_risk_usd"), "air_freight_risk_usd", 12000.0, 0.0, 1e9)
                unit_usd = _parse_finite_float(norm.get("unit_price_usd"), "unit_price_usd", 5.50, 0.0, 1e6)
                cm_usd = _parse_finite_float(norm.get("cm_cost_usd"), "cm_cost_usd", 1.25, 0.0, 1e6)
            except (ValueError, OverflowError) as exc:
                errors.append({"row": row_idx, "po_number": po_num, "field": "numeric", "message": str(exc)})
                continue

            req_kg = bom_required_kg(qty, grams, 10.0)
            readiness = min(100, int(round((on_hand / max(1, req_kg)) * 100)))
            risk = "critical" if readiness < 60 or days_cut <= 7 else "warning" if readiness < 90 else "healthy"

            db.add(
                PurchaseOrder(
                    id=f"po-{uuid.uuid4().hex[:8]}",
                    factory_id=user.factory_id,
                    po_number=po_num,
                    buyer_code=sanitize_spreadsheet_cell((norm.get("buyer_code") or "Buyer-EU-07")[:64]),
                    supplier_name=sanitize_spreadsheet_cell((norm.get("supplier_name") or "Supplier B (Gazipur)")[:160]),
                    style=sanitize_spreadsheet_cell((norm.get("style") or "Export Knit Program")[:160]),
                    qty=qty,
                    etd=(norm.get("etd") or "2026-12-28")[:32],
                    days_to_cutoff=days_cut,
                    vessel_name=sanitize_spreadsheet_cell((norm.get("vessel_name") or "MV Chattogram Feeder V.19")[:120]),
                    bom_readiness_pct=readiness,
                    status="At Risk" if risk == "critical" else "Cut-Off Watch" if risk == "warning" else "Ready to Ship",
                    risk=risk,
                    air_freight_risk_usd=air_usd,
                    unit_price_usd=unit_usd,
                    cm_cost_usd=cm_usd,
                    notes="Imported via Zero-ERP CSV intake",
                )
            )
            bom_id = f"bom-{uuid.uuid4().hex[:8]}"
            db.add(
                BomItem(
                    id=bom_id,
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
                    inventory_rev=0,
                    unit_price_usd=3.20,
                    cm_impact_usd=0.42,
                )
            )
            if on_hand > 0:
                db.add(
                    StockLedgerEvent(
                        id=f"ev-{uuid.uuid4().hex[:8]}",
                        factory_id=user.factory_id,
                        challan_id=None,
                        bom_item_id=bom_id,
                        po_number=po_num,
                        event_type="opening_balance",
                        delta_qty=float(on_hand),
                        unit="kg",
                        total_usd=0.0,
                        actor_user_id=user.user_id,
                        actor_role=user.role,
                        reason_code="OPENING_BALANCE",
                        note=f"Initial balance imported from CSV for {po_num}",
                        before_qty=0.0,
                        after_qty=float(on_hand),
                        status="posted",
                    )
                )
            imported.append(po_num)

        entry = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Imported POs CSV",
            f"{len(imported)} imported, {len(skipped)} skipped, {len(errors)} errors",
        )
        db.commit()
        return {
            "imported_count": len(imported),
            "imported_pos": imported,
            "skipped_pos": skipped,
            "errors": errors,
            "audit_hash": entry.entry_hash,
        }


# --- Shared BOM / Ledger Helpers (Tier 0B) ---
def _required_for_item(it: BomItem) -> int:
    if it.is_yarn and it.grams_per_unit:
        return bom_required_kg(it.po_qty, it.grams_per_unit, it.wastage_pct)
    return int(it.fixed_required or it.po_qty)


def _recompute_po_status(db, po: PurchaseOrder, bom_item: BomItem) -> tuple[int, int, int, int]:
    req = _required_for_item(bom_item)
    free = max(0, int(bom_item.on_hand) - int(bom_item.allocated))
    new_deficit = max(0, req - free)
    readiness = min(100, round((free / max(1, req)) * 100))
    if bom_item.unit == "kg" and bom_item.is_yarn:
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
    return req, free, new_deficit, readiness


def _apply_stock_delta(db, factory_id: str, bom_item: BomItem, delta_int: int, *, expected_rev: int) -> None:
    upd = db.execute(
        update(BomItem)
        .where(
            BomItem.id == bom_item.id,
            BomItem.factory_id == factory_id,
            BomItem.inventory_rev == expected_rev,
            BomItem.on_hand + delta_int >= BomItem.allocated,
        )
        .values(
            on_hand=BomItem.on_hand + delta_int,
            inventory_rev=BomItem.inventory_rev + 1,
        )
    )
    if upd.rowcount == 0:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "stale_inventory_rev",
                "message": "Stock changed since you opened this item, or adjustment would drop below allocated quantity.",
            },
        )
    db.refresh(bom_item)


def _po_yarn_deficit(db, po_number: str) -> tuple[BomItem, int]:
    yarn = db.query(BomItem).filter(BomItem.po_number == po_number, BomItem.is_yarn == True).first()  # noqa: E712
    if not yarn:
        raise HTTPException(status_code=404, detail=f"No yarn BOM line found for {po_number}.")
    req = _required_for_item(yarn)
    free = max(0, int(yarn.on_hand) - int(yarn.allocated))
    return yarn, max(0, req - free)


# --- BOM (Merchandiser & Factory MD) ---
@app.get(
    f"{settings.api_prefix}/bom/{{po_number}}",
    tags=["BOM & Inventory Ledger"],
    summary="Get BOM items for a PO",
    description="Returns BOM line items, computed yarn deficit, inventory revisions, and pending stock adjustment counts for `po_number`. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404` PO not found.",
)
def get_bom(po_number: str, user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD"))):
    with scoped_session(user.factory_id) as db:
        items = db.query(BomItem).filter(BomItem.po_number == po_number).all()
        pending_counts = dict(
            db.query(StockLedgerEvent.bom_item_id, func.count(StockLedgerEvent.id))
            .filter(
                StockLedgerEvent.po_number == po_number,
                StockLedgerEvent.status == "pending_approval",
            )
            .group_by(StockLedgerEvent.bom_item_id)
            .all()
        )
        out = []
        for it in items:
            req = _required_for_item(it)
            free = max(0, it.on_hand - it.allocated)
            out.append({
                "id": it.id,
                "material": it.material,
                "spec": it.spec,
                "unit": it.unit,
                "is_yarn": it.is_yarn,
                "po_qty": it.po_qty,
                "grams_per_unit": it.grams_per_unit,
                "wastage_pct": it.wastage_pct,
                "required": req,
                "on_hand": it.on_hand,
                "allocated": it.allocated,
                "free": free,
                "deficit": max(0, req - free),
                "inventory_rev": it.inventory_rev,
                "pending_adjustments": int(pending_counts.get(it.id, 0)),
                "unit_price_usd": it.unit_price_usd,
                "cm_impact_usd": it.cm_impact_usd,
            })
        return {"po_number": po_number, "items": out}


class PatchBomItemRequest(BaseModel):
    wastage_pct: Annotated[float, Field(ge=0.0, le=40.0, allow_inf_nan=False)]


@app.patch(
    f"{settings.api_prefix}/bom/{{po_number}}/items/{{item_id}}",
    tags=["BOM & Inventory Ledger"],
    summary="Update a BOM item",
    description="Updates BOM parameters (e.g., wastage, allocation) with optimistic concurrency checks. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`, `409` revision conflict, `422`.",
)
def patch_bom_item(
    po_number: str,
    item_id: str,
    req: PatchBomItemRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    with scoped_session(user.factory_id) as db:
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_number).first()
        item = db.query(BomItem).filter(BomItem.id == item_id, BomItem.po_number == po_number).first()
        if not po or not item:
            raise HTTPException(status_code=404, detail="BOM item not found.")
        old_w = item.wastage_pct
        item.wastage_pct = req.wastage_pct
        item.inventory_rev = int(item.inventory_rev or 0) + 1
        required, free, new_deficit, readiness = _recompute_po_status(db, po, item)
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Updated BOM Wastage",
            f"{po_number} | {item.material} | {old_w}% -> {req.wastage_pct}% (deficit={new_deficit} {item.unit})",
        )
        db.commit()
        return {
            "id": item.id,
            "po_number": po_number,
            "wastage_pct": item.wastage_pct,
            "required": required,
            "free": free,
            "deficit": new_deficit,
            "bom_readiness_pct": readiness,
            "inventory_rev": item.inventory_rev,
            "audit_hash": audit.entry_hash,
        }


# --- Manual Stock Adjustment (Tier 0B: Maker-Checker + Idempotency + Audit Trail) ---
REASON_CODES = Literal[
    "PHYSICAL_COUNT",
    "UNLOGGED_CHALLAN",
    "DAMAGE_SHRINKAGE",
    "RETURN_TO_SUPPLIER",
    "TRANSFER_CORRECTION",
    "OPENING_BALANCE",
]


class StockAdjustRequest(BaseModel):
    mode: Literal["delta", "set"]
    qty: Annotated[float, Field(allow_inf_nan=False, ge=-10_000_000, le=10_000_000)]
    reason_code: REASON_CODES
    note: str = Field(..., min_length=10, max_length=500)
    expected_inventory_rev: int = Field(..., ge=0)


def _needs_md_for_adjustment(user: AuthContext, delta_int: int, required: int) -> bool:
    if user.role == "Factory MD":
        return False
    cap = min(ADJ_AUTO_KG, math.ceil(ADJ_AUTO_PCT * max(1, required)))
    return not (delta_int > 0 and delta_int <= cap)


def _serialize_ledger_event(ev: StockLedgerEvent) -> dict:
    return {
        "id": ev.id,
        "challan_id": ev.challan_id,
        "bom_item_id": ev.bom_item_id,
        "po_number": ev.po_number,
        "event_type": ev.event_type,
        "delta_qty": ev.delta_qty,
        "unit": ev.unit,
        "total_usd": ev.total_usd,
        "actor_user_id": ev.actor_user_id,
        "actor_role": ev.actor_role,
        "reason_code": ev.reason_code,
        "note": ev.note,
        "before_qty": ev.before_qty,
        "after_qty": ev.after_qty,
        "status": ev.status,
        "approved_by": ev.approved_by,
        "reverses_event_id": ev.reverses_event_id,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }


@app.post(
    f"{settings.api_prefix}/bom/{{po_number}}/items/{{item_id}}/adjust",
    tags=["BOM & Inventory Ledger"],
    summary="Adjust BOM stock quantity",
    description="Records an inventory adjustment event on the append-only stock ledger. Adjustments exceeding thresholds (`200 kg` or `5%`) enter `pending_approval` for `Factory MD` sign-off. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`, `409`, `422`.",
)
def adjust_stock_item(
    po_number: str,
    item_id: str,
    req: StockAdjustRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=4, max_length=64),
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    check_rate_limit(f"adjust:{user.user_id}", limit=60)
    with scoped_session(user.factory_id) as db:
        # Idempotency replay check
        existing = (
            db.query(StockLedgerEvent)
            .filter(StockLedgerEvent.idempotency_key == idempotency_key)
            .first()
        )
        if existing:
            return {
                "status": existing.status,
                "replayed": True,
                "event": _serialize_ledger_event(existing),
            }

        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == po_number).first()
        item = db.query(BomItem).filter(BomItem.id == item_id, BomItem.po_number == po_number).first()
        if not po or not item:
            raise HTTPException(status_code=404, detail="BOM item not found.")

        before = int(item.on_hand)
        if req.mode == "delta":
            delta_int = int(round(req.qty))
        else:
            delta_int = int(round(req.qty)) - before
        after = before + delta_int

        if delta_int == 0:
            raise HTTPException(status_code=422, detail="Adjustment delta must be non-zero.")
        if after < int(item.allocated):
            raise HTTPException(
                status_code=422,
                detail=f"Resulting on-hand ({after} {item.unit}) cannot drop below allocated ({item.allocated} {item.unit}).",
            )
        if int(item.inventory_rev or 0) != req.expected_inventory_rev:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "stale_inventory_rev",
                    "message": f"Expected inventory_rev {req.expected_inventory_rev}, current is {item.inventory_rev}.",
                },
            )

        required = _required_for_item(item)
        needs_md = _needs_md_for_adjustment(user, delta_int, required)
        ev_id = f"ev-{uuid.uuid4().hex[:8]}"
        clean_note = sanitize_spreadsheet_cell(req.note.strip())

        if needs_md:
            ev = StockLedgerEvent(
                id=ev_id,
                factory_id=user.factory_id,
                challan_id=None,
                bom_item_id=item.id,
                po_number=po_number,
                event_type="manual_adjustment",
                delta_qty=float(delta_int),
                unit=item.unit,
                total_usd=0.0,
                actor_user_id=user.user_id,
                actor_role=user.role,
                reason_code=req.reason_code,
                note=clean_note,
                before_qty=float(before),
                after_qty=float(after),
                status="pending_approval",
                idempotency_key=idempotency_key,
            )
            db.add(ev)
            audit = append_audit_log(
                db, user.factory_id, user.user_id, user.role, "Stock Adjustment Queued",
                f"{po_number} | {item.material} | {delta_int:+d} {item.unit} | {req.reason_code} | pending MD",
            )
            db.commit()
            return {
                "status": "pending_approval",
                "replayed": False,
                "needs_md_approval": True,
                "event": _serialize_ledger_event(ev),
                "audit_hash": audit.entry_hash,
            }

        _apply_stock_delta(db, user.factory_id, item, delta_int, expected_rev=req.expected_inventory_rev)
        req_after, free_after, deficit_after, readiness_after = _recompute_po_status(db, po, item)

        ev = StockLedgerEvent(
            id=ev_id,
            factory_id=user.factory_id,
            challan_id=None,
            bom_item_id=item.id,
            po_number=po_number,
            event_type="manual_adjustment",
            delta_qty=float(delta_int),
            unit=item.unit,
            total_usd=0.0,
            actor_user_id=user.user_id,
            actor_role=user.role,
            reason_code=req.reason_code,
            note=clean_note,
            before_qty=float(before),
            after_qty=float(item.on_hand),
            status="posted",
            idempotency_key=idempotency_key,
            approved_by=user.user_id if user.role == "Factory MD" else None,
        )
        db.add(ev)
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Stock Adjusted",
            f"{po_number} | {item.material} | {delta_int:+d} {item.unit} | {req.reason_code} | {before}->{item.on_hand}",
        )
        db.commit()
        return {
            "status": "posted",
            "replayed": False,
            "needs_md_approval": False,
            "on_hand": item.on_hand,
            "free": free_after,
            "required": req_after,
            "deficit": deficit_after,
            "bom_readiness_pct": readiness_after,
            "inventory_rev": item.inventory_rev,
            "event": _serialize_ledger_event(ev),
            "audit_hash": audit.entry_hash,
        }


@app.get(
    f"{settings.api_prefix}/bom/{{po_number}}/ledger",
    tags=["BOM & Inventory Ledger"],
    summary="Get stock ledger history for a PO",
    description="Lists append-only `StockLedgerEvent` entries for a PO (optionally filtered by `item_id` and `limit`). **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`.",
)
def get_bom_ledger(
    po_number: str,
    item_id: str | None = None,
    limit: int = 50,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    capped = max(1, min(limit, 200))
    with scoped_session(user.factory_id) as db:
        q = db.query(StockLedgerEvent).filter(StockLedgerEvent.po_number == po_number)
        if item_id:
            q = q.filter(StockLedgerEvent.bom_item_id == item_id)
        rows = q.order_by(StockLedgerEvent.created_at.desc()).limit(capped).all()
        return {"po_number": po_number, "events": [_serialize_ledger_event(r) for r in rows]}


@app.get(
    f"{settings.api_prefix}/stock-adjustments",
    tags=["BOM & Inventory Ledger"],
    summary="List stock adjustment requests",
    description="Returns stock adjustment ledger events filtered by status (default: `pending_approval`). **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`.",
)
def list_stock_adjustments(
    status_filter: str = "pending_approval",
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    with scoped_session(user.factory_id) as db:
        q = db.query(StockLedgerEvent).filter(StockLedgerEvent.event_type == "manual_adjustment")
        if status_filter and status_filter != "all":
            q = q.filter(StockLedgerEvent.status == status_filter)
        rows = q.order_by(StockLedgerEvent.created_at.desc()).all()
        return {"adjustments": [_serialize_ledger_event(r) for r in rows]}


class DecideStockAdjustmentRequest(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=500)


@app.post(
    f"{settings.api_prefix}/stock-adjustments/{{event_id}}/decide",
    tags=["BOM & Inventory Ledger"],
    summary="Approve or reject a pending stock adjustment",
    description="Executes `Factory MD` sign-off on a pending stock adjustment event and updates BOM on-hand stock atomically if approved. **RBAC:** `Factory MD` only. **Errors:** `401`, `403`, `404`, `409` already decided, `422`.",
)
def decide_stock_adjustment(
    event_id: str,
    req: DecideStockAdjustmentRequest,
    user: AuthContext = Depends(require_roles("Factory MD")),
):
    with scoped_session(user.factory_id) as db:
        ev = db.query(StockLedgerEvent).filter(StockLedgerEvent.id == event_id).first()
        if not ev:
            raise HTTPException(status_code=404, detail="Stock adjustment request not found.")
        if ev.status != "pending_approval":
            raise HTTPException(status_code=409, detail=f"Adjustment already {ev.status}.")
        if ev.actor_user_id and ev.actor_user_id == user.user_id:
            raise HTTPException(status_code=403, detail="Maker cannot approve their own stock adjustment.")

        if req.decision == "reject":
            ev.status = "rejected"
            ev.approved_by = user.user_id
            audit = append_audit_log(
                db, user.factory_id, user.user_id, user.role, "Stock Adjustment Rejected",
                f"{ev.id} | {ev.po_number} | {ev.delta_qty:+.0f} {ev.unit} | {req.note[:120]}",
            )
            db.commit()
            return {"status": "rejected", "event": _serialize_ledger_event(ev), "audit_hash": audit.entry_hash}

        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == ev.po_number).first()
        item = db.query(BomItem).filter(BomItem.id == ev.bom_item_id).first()
        if not po or not item:
            raise HTTPException(status_code=404, detail="Target BOM item no longer exists.")

        delta_int = int(round(ev.delta_qty))
        before = int(item.on_hand)
        _apply_stock_delta(db, user.factory_id, item, delta_int, expected_rev=int(item.inventory_rev or 0))
        req_after, free_after, deficit_after, readiness_after = _recompute_po_status(db, po, item)

        ev.before_qty = float(before)
        ev.after_qty = float(item.on_hand)
        ev.status = "posted"
        ev.approved_by = user.user_id
        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Stock Adjustment Approved",
            f"{ev.id} | {ev.po_number} | {delta_int:+d} {ev.unit} | {before}->{item.on_hand}",
        )
        db.commit()
        return {
            "status": "posted",
            "on_hand": item.on_hand,
            "free": free_after,
            "required": req_after,
            "deficit": deficit_after,
            "bom_readiness_pct": readiness_after,
            "inventory_rev": item.inventory_rev,
            "event": _serialize_ledger_event(ev),
            "audit_hash": audit.entry_hash,
        }


@app.get(
    f"{settings.api_prefix}/bom/{{po_number}}/reconcile",
    tags=["BOM & Inventory Ledger"],
    summary="Reconcile BOM stock against ledger",
    description="Replays all approved stock ledger events for a PO and compares against current `on_hand` quantities to detect drift. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`.",
)
def reconcile_bom_ledger(
    po_number: str,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    with scoped_session(user.factory_id) as db:
        items = db.query(BomItem).filter(BomItem.po_number == po_number).all()
        rows = []
        for it in items:
            ledger_sum = (
                db.query(func.coalesce(func.sum(StockLedgerEvent.delta_qty), 0.0))
                .filter(
                    StockLedgerEvent.po_number == po_number,
                    StockLedgerEvent.bom_item_id == it.id,
                    StockLedgerEvent.status == "posted",
                )
                .scalar()
            )
            sum_int = int(round(float(ledger_sum or 0.0)))
            rows.append({
                "id": it.id,
                "material": it.material,
                "unit": it.unit,
                "on_hand": int(it.on_hand),
                "ledger_sum": sum_int,
                "drift": int(it.on_hand) - sum_int,
            })
        return {"po_number": po_number, "ok": all(r["drift"] == 0 for r in rows), "items": rows}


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
    challan_no: str = Field(..., min_length=1, max_length=64)
    po_number: str = Field(default="PO #409", max_length=32)
    supplier_name: str = Field(default="Supplier B (Gazipur)", max_length=160)
    material: str = Field(default="Combed Cotton Yarn (30s)", max_length=160)
    raw_qty: str = Field(..., max_length=64)
    raw_unit_price: str = Field(..., max_length=64)
    raw_total: str = Field(..., max_length=64)
    unit: str = Field(default="kg", max_length=16)


@app.post(
    f"{settings.api_prefix}/ocr/challans/extract",
    tags=["OCR Challans"],
    summary="Extract challan fields from text/JSON payload",
    description="Runs structured extraction, Bangla numeral normalization (`০-৯`), and strict `Decimal` math verification on a challan payload. **RBAC:** `Merchandiser` only. **Errors:** `401`, `403`, `422` math mismatch/validation error.",
)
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


@app.post(
    f"{settings.api_prefix}/ocr/challans",
    tags=["OCR Challans"],
    summary="Upload challan image or PDF for OCR",
    description="Accepts PNG, JPEG, or PDF (page 1 rasterized at 220 DPI via PyMuPDF), applies OpenCV CLAHE + deskew + Tesseract (`ben+eng`), normalizes Bangla numerals, and saves a review record. **RBAC:** `Merchandiser` only. **Errors:** `401`, `403`, `400`/`415`/`422` invalid file or math mismatch.",
)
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
    pdf_bytes = None
    if file is not None:
        raw = await file.read()
        detected_mime, clean_png = validate_and_sanitize_upload(raw, file.filename or "upload")
        if detected_mime == "application/pdf":
            pdf_bytes = raw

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
            pdf_bytes=pdf_bytes,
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
        # Use OCR-detected metadata when available so DB records match the actual uploaded challan
        det_po = (res.get("detected_po_number") or "").strip()
        det_unit = (res.get("detected_unit") or "").strip()
        det_supplier = (res.get("detected_supplier_name") or "").strip()
        det_material = (res.get("detected_material") or "").strip()
        det_challan_no = (res.get("detected_challan_no") or "").strip()

        persisted_po = po_ref
        persisted_unit = unit
        if det_po and det_po != po_ref:
            po_match = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == det_po).first()
            if po_match is not None:
                bom_match = db.query(BomItem).filter(
                    BomItem.po_number == det_po,
                    BomItem.unit == (det_unit or unit),
                ).first()
                if bom_match is not None:
                    persisted_po = det_po
                    persisted_unit = det_unit or unit
        elif det_unit and det_unit != unit:
            bom_match = db.query(BomItem).filter(
                BomItem.po_number == po_ref,
                BomItem.unit == det_unit,
            ).first()
            if bom_match is not None:
                persisted_unit = det_unit

        persisted_challan_no = (challan_no or "").strip() or det_challan_no or effective_challan_no
        persisted_supplier = det_supplier or supplier_name
        persisted_material = det_material or material

        if not (challan_no or "").strip() and det_challan_no:
            existing_ch = db.query(ChallanUpload).filter(ChallanUpload.challan_no == det_challan_no).first()
            if existing_ch and existing_ch.status == "committed":
                persisted_challan_no = effective_challan_no

        _validate_po_and_bom_line(db, persisted_po, persisted_unit)
        challan_id = _persist_pending_challan(
            db=db,
            factory_id=user.factory_id,
            challan_no=persisted_challan_no,
            po_number=persisted_po,
            supplier_name=persisted_supplier,
            material=persisted_material,
            unit=persisted_unit,
            extracted_qty=res["extracted_qty"],
            extracted_unit_price_usd=res["extracted_unit_price_usd"],
            extracted_total_usd=res["extracted_total_usd"],
            math_gate_passed=res["math_gate_passed"],
            needs_review=res["needs_review"],
            ocr_engine=res.get("engine", "tesseract"),
        )
        db.commit()
    res["challan_no"] = persisted_challan_no
    res["po_number"] = persisted_po
    res["supplier_name"] = persisted_supplier
    res["material"] = persisted_material
    res["unit"] = persisted_unit
    return {"id": challan_id, **res}


class PatchChallanReviewRequest(BaseModel):
    qty: Qty
    unit_price_usd: Qty
    total_usd: Qty


@app.patch(
    f"{settings.api_prefix}/ocr/challans/{{challan_id}}",
    tags=["OCR Challans"],
    summary="Review or correct OCR challan fields",
    description="Allows human-in-the-loop correction of OCR-extracted challan fields before ledger commit and re-runs the `Decimal` math gate. **RBAC:** `Merchandiser` only. **Errors:** `401`, `403`, `404`, `409` already committed, `422` math mismatch.",
)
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
    qty: Qty | None = None
    unit_price_usd: Qty | None = None
    total_usd: Qty | None = None


@app.post(
    f"{settings.api_prefix}/ocr/challans/{{challan_id}}/commit",
    tags=["OCR Challans"],
    summary="Commit verified challan to stock ledger",
    description="Atomically commits a verified challan to the BOM stock ledger and audit log. **RBAC:** `Merchandiser` only. **Errors:** `401`, `403`, `404`, `409` duplicate/replay commit, `422` math gate failure.",
)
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

        # Atomic closed-loop BOM & PO update in the same transaction (S-6: integral qty & ledger parity)
        po, bom_item = _validate_po_and_bom_line(db, po_number, unit)
        qty_int = int(qty.to_integral_value(rounding="ROUND_HALF_UP"))
        before_on_hand = int(bom_item.on_hand)
        _apply_stock_delta(db, user.factory_id, bom_item, qty_int, expected_rev=int(bom_item.inventory_rev or 0))
        req, free, new_deficit, readiness = _recompute_po_status(db, po, bom_item)

        db.add(
            StockLedgerEvent(
                id=f"ev-{uuid.uuid4().hex[:8]}",
                factory_id=user.factory_id,
                challan_id=challan_id,
                bom_item_id=bom_item.id,
                po_number=po_number,
                event_type="challan_in",
                delta_qty=float(qty_int),
                unit=unit,
                total_usd=float(total),
                actor_user_id=user.user_id,
                actor_role=user.role,
                reason_code="UNLOGGED_CHALLAN",
                note=f"Verified challan {challan_no}",
                before_qty=float(before_on_hand),
                after_qty=float(bom_item.on_hand),
                status="posted",
            )
        )

        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Challan Committed",
            f"{challan_no} (+{qty_int} {unit} to {po_number})",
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
            "inventory_rev": bom_item.inventory_rev,
            "audit_hash": audit.entry_hash,
            "verdict": Verdict.SUPPORTED_APPROVED.value,
        }


# --- Switch Optimizer (Decimal + SciPy MILP + S4 Buying House Allowlist) ---
class SwitchSimulateRequest(BaseModel):
    deficit_kg: int = Field(default=1400, ge=0, le=10_000_000)
    moq_kg: int = Field(default=1500, ge=0, le=10_000_000)
    ud_days: int = Field(default=2, ge=0, le=30)
    days_to_cutoff: int = Field(default=9, ge=1, le=60)
    air_freight_usd: Money = 28000.0
    mill_premium_usd: Money = 1850.0
    ud_fee_usd: Money = 350.0
    partial_air_freight: bool = False
    tonnes: Annotated[float, Field(ge=0.0, le=1_000_000.0, allow_inf_nan=False)] = 2.5
    km: Annotated[float, Field(ge=0.0, le=100_000.0, allow_inf_nan=False)] = 7500.0


@app.post(
    f"{settings.api_prefix}/switch/simulate",
    tags=["Switch Optimizer"],
    summary="Simulate mill-switch vs air-freight options",
    description="Runs constrained SciPy MILP / deterministic switch evaluation comparing air-freight penalty, alternate mill unit cost, MOQ buffer, and estimated CO₂e avoided. **RBAC:** Any authenticated role (pricing masked for `Buying House`). **Errors:** `401`, `422`.",
)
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


def _current_yarn_rev(db, po_number: str) -> int:
    yarn = db.query(BomItem).filter(BomItem.po_number == po_number, BomItem.is_yarn == True).first()  # noqa: E712
    if not yarn:
        raise HTTPException(status_code=404, detail=f"No yarn BOM line found for {po_number}.")
    return int(yarn.inventory_rev or 0)


def _is_decision_stale(db, dec: SwitchDecision) -> tuple[bool, int, int]:
    cur_on_hand = _current_yarn_on_hand(db, dec.po_number)
    cur_rev = _current_yarn_rev(db, dec.po_number)
    if dec.inventory_rev is not None:
        return (cur_rev != dec.inventory_rev) or (cur_on_hand != dec.inventory_revision), dec.inventory_revision, cur_on_hand
    return cur_on_hand != dec.inventory_revision, dec.inventory_revision, cur_on_hand


@app.post(
    f"{settings.api_prefix}/switch/decisions",
    tags=["Switch Optimizer"],
    summary="Persist a switch decision",
    description="Saves the selected mill-switch plan to the database and appends a SHA-256 audit log entry. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `409`, `422`.",
)
def save_switch_decision(
    req: SaveSwitchDecisionRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Phase 1 (B2) + S-2: Server-verified deficit_kg + monotonic inventory_rev."""
    with scoped_session(user.factory_id) as db:
        yarn, server_deficit = _po_yarn_deficit(db, req.po_number)
        if req.deficit_kg != server_deficit:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "deficit_mismatch",
                    "server_deficit_kg": server_deficit,
                    "message": (
                        f"Client deficit_kg ({req.deficit_kg}) does not match live server BOM deficit "
                        f"({server_deficit} kg) for {req.po_number}."
                    ),
                },
            )

        res = evaluate_switch(
            deficit_kg=server_deficit,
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

        inv_rev_on_hand = int(yarn.on_hand)
        inv_rev_mono = int(yarn.inventory_rev or 0)
        dec_id = f"swd-{uuid.uuid4().hex[:8]}"
        dec = SwitchDecision(
            id=dec_id,
            factory_id=user.factory_id,
            po_number=req.po_number,
            inventory_revision=inv_rev_on_hand,
            inventory_rev=inv_rev_mono,
            deficit_kg=server_deficit,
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
            f"{dec_id} for {req.po_number} (deficit={server_deficit}kg, MOQ={req.moq_kg}kg, rev={inv_rev_mono}; assumptions by {user.user_id})",
        )
        db.commit()
        return {
            "id": dec.id,
            "po_number": dec.po_number,
            "inventory_revision": dec.inventory_revision,
            "inventory_rev": dec.inventory_rev,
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


@app.post(
    f"{settings.api_prefix}/switch/reallocate",
    tags=["Switch Optimizer"],
    summary="Reallocate MOQ surplus to a secondary PO",
    description="Transfers excess MOQ yarn buffer from a primary switch decision onto a secondary PO (e.g., `PO #412`) with ledger and audit updates. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`, `409`, `422`.",
)
def reallocate_moq_surplus(
    req: ReallocateMoqRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    """Phase 1 (B2): Reserve MOQ surplus capped by min(remaining_surplus, target uncovered demand)."""
    with scoped_session(user.factory_id) as db:
        dec = db.query(SwitchDecision).filter(SwitchDecision.id == req.decision_id).first()
        if not dec:
            raise HTTPException(status_code=404, detail="Switch decision not found.")

        is_stale, saved_on_hand, cur_on_hand = _is_decision_stale(db, dec)
        if is_stale:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "stale_inventory",
                    "message": (
                        f"Inventory on {dec.po_number} changed since decision was saved "
                        f"(saved={saved_on_hand} kg, current={cur_on_hand} kg)."
                    ),
                },
            )

        target_po, target_yarn = _validate_po_and_bom_line(db, req.target_po_number, "kg")
        target_req = _required_for_item(target_yarn)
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
        before_target = int(target_yarn.on_hand)
        _apply_stock_delta(db, user.factory_id, target_yarn, int(req.kg), expected_rev=int(target_yarn.inventory_rev or 0))
        _, new_target_free, new_target_deficit, new_readiness = _recompute_po_status(db, target_po, target_yarn)

        db.add(
            StockLedgerEvent(
                id=f"ev-{uuid.uuid4().hex[:8]}",
                factory_id=user.factory_id,
                challan_id=None,
                bom_item_id=target_yarn.id,
                po_number=req.target_po_number,
                event_type="moq_reallocation",
                delta_qty=float(req.kg),
                unit="kg",
                total_usd=0.0,
                actor_user_id=user.user_id,
                actor_role=user.role,
                reason_code="TRANSFER_CORRECTION",
                note=f"MOQ surplus reallocated from {dec.id} ({dec.po_number})",
                before_qty=float(before_target),
                after_qty=float(target_yarn.on_hand),
                status="posted",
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


@app.post(
    f"{settings.api_prefix}/switch/decisions/{{decision_id}}/drafts",
    tags=["Switch Optimizer"],
    summary="Generate approval drafts from a switch decision",
    description="Creates human-in-the-loop approval drafts (buyer mill-waiver, alternate mill PO, spend approval) linked to `decision_id`. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`, `409`.",
)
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
                f"Protects ${dec.effective_air_freight_usd:,.0f} air-freight exposure; zero unit price change to buyer. Assumptions entered by {dec.created_by}.",
                False,
                True,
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
                    created_by=user.user_id,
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


# --- Suppliers (XGBoost + Cold-Start + k >= 5 Benchmarks + S-4 Buying House Redaction) ---
@app.get(
    f"{settings.api_prefix}/suppliers",
    tags=["Suppliers & ML Risk"],
    summary="List suppliers with XGBoost delay risk scores",
    description="Scores active suppliers using the trained XGBoost delay classifier (`delay_xgb.json`) with cold-start fallback for new vendors (`<60d`). **RBAC:** Any authenticated role (`Buying House` receives privacy-masked `BuyingHouseSupplierOut`). **Errors:** `401`.",
)
def get_suppliers(user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id, user.buyer_scope_id) as db:
        result = score_suppliers_xgboost(db, user.factory_id)
        if user.is_buying_house:
            pos = db.query(PurchaseOrder).all()
            allowed_names = {p.supplier_name for p in pos}
            filtered = [
                BuyingHouseSupplierOut(
                    id=s["id"],
                    name=s["name"],
                    location=s["location"],
                    specialty=s["specialty"],
                    buyer_approved=s["buyer_approved"],
                    risk_level=s["risk_level"],
                ).model_dump()
                for s in result["suppliers"]
                if s["name"] in allowed_names or any(s["name"].split(" (")[0] in n for n in allowed_names)
            ]
            return {
                "model_engine": result["model_engine"],
                "data_source": result["data_source"],
                "synthetic_demo_cohort": result["synthetic_demo_cohort"],
                "privacy_masked": True,
                "suppliers": filtered,
                "feature_importance": [],
            }
        return result


@app.get(
    f"{settings.api_prefix}/suppliers/{{global_supplier_key}}/benchmarks",
    tags=["Suppliers & ML Risk"],
    summary="Get k-anonymous supplier benchmarks",
    description="Returns aggregated cross-factory OTIF/lead-time benchmarks suppressed when cohort size `< K_ANONYMITY_MIN` (5). **RBAC:** Any authenticated role. **Errors:** `401`, `404`.",
)
def get_supplier_benchmarks(global_supplier_key: str, user: AuthContext = Depends(get_current_user)):
    with scoped_session(user.factory_id) as db:
        return get_k_anonymous_benchmarks(db, global_supplier_key)


# --- Copilot (Whitelisted SQL + Pre-LLM Redaction + ChromaDB RAG) ---
class CopilotQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)


@app.post(
    f"{settings.api_prefix}/copilot/query",
    tags=["Contract Copilot"],
    summary="Query the SQL & Contract RAG Copilot",
    description="Answers natural-language questions over factory POs and contract clauses using parameterized ORM queries, RBAC-scoped ChromaDB retrieval, pre-LLM PII/price redaction, and fail-closed `OUT_OF_SCOPE` refusal. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `422`, `429`.",
)
def query_copilot(
    req: CopilotQueryRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    check_rate_limit(f"copilot:{user.factory_id}")
    with scoped_session(user.factory_id, user.buyer_scope_id) as db:
        return run_copilot_query(db, user, req.query)


# --- Audit Trail Verification (S-14) ---
@app.get(
    f"{settings.api_prefix}/audit",
    tags=["Approvals & Audit"],
    summary="List immutable audit log records",
    description="Returns tenant-scoped audit log entries ordered newest first (default `limit=100`). **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`.",
)
def list_audit_logs(
    limit: int = 100,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    capped = max(1, min(limit, 500))
    with scoped_session(user.factory_id) as db:
        rows = (
            db.query(AuditLogRecord)
            .filter(AuditLogRecord.factory_id == user.factory_id)
            .order_by(AuditLogRecord.seq.desc(), AuditLogRecord.created_at.desc())
            .limit(capped)
            .all()
        )
        return {
            "entries": [
                {
                    "id": r.id,
                    "seq": r.seq,
                    "actor_user_id": r.actor_user_id,
                    "actor_role": r.actor_role,
                    "action": r.action,
                    "target": r.target,
                    "prev_hash": r.prev_hash,
                    "entry_hash": r.entry_hash,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]
        }


@app.get(
    f"{settings.api_prefix}/audit/verify",
    tags=["Approvals & Audit"],
    summary="Verify SHA-256 audit hash chain",
    description="Recomputes the SHA-256 chain across all audit records for the active factory and reports integrity status. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`.",
)
def verify_audit(user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD"))):
    with scoped_session(user.factory_id) as db:
        return verify_audit_chain(db, user.factory_id)


# --- Approvals & Waiver PDF (B3 + S-1/S-3/S-8: State Machine, Version Binding, Maker!=Checker) ---
VALID_DECIDE_STATUSES = {"Submitted for MD", "Approved", "Rejected", "Changes Requested"}
APPROVAL_ALLOWED_TRANSITIONS = {
    "Pending": {"Submitted for MD", "Approved", "Rejected", "Changes Requested"},
    "Changes Requested": {"Submitted for MD", "Approved", "Rejected"},
    "Submitted for MD": {"Approved", "Rejected", "Changes Requested"},
}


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


@app.get(
    f"{settings.api_prefix}/approvals",
    tags=["Approvals & Audit"],
    summary="List approval drafts",
    description="Returns all pending, approved, rejected, and changes-requested approval drafts for the factory. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`.",
)
def list_approvals(user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD"))):
    with scoped_session(user.factory_id) as db:
        drafts = db.query(ApprovalDraftRecord).all()
        return {"approvals": [_serialize_approval(d) for d in drafts]}


class PatchApprovalRequest(BaseModel):
    subject: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, max_length=8000)
    version: int = Field(..., ge=1)


@app.patch(
    f"{settings.api_prefix}/approvals/{{draft_id}}",
    tags=["Approvals & Audit"],
    summary="Edit an approval draft",
    description="Updates mutable fields (e.g., notes, message body) on an approval draft prior to final decision. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`, `409` locked/decided.",
)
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
        # S-3: editing after submission resets status so MD must review fresh text
        if draft.status == "Submitted for MD":
            draft.status = "Pending"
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
    version: int = Field(..., ge=1)


@app.post(
    f"{settings.api_prefix}/approvals/{{draft_id}}/decide",
    tags=["Approvals & Audit"],
    summary="Approve, reject, or request changes on a draft",
    description="Records an approval decision and appends to the SHA-256 audit chain. Spend-authorizing drafts require **`Factory MD`**. **RBAC:** `Merchandiser`, `Factory MD` (MD-only for spend lock). **Errors:** `401`, `403`, `404`, `409`, `422`.",
)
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
        if req.status not in APPROVAL_ALLOWED_TRANSITIONS.get(draft.status, set()):
            raise HTTPException(
                status_code=409,
                detail=f"Illegal transition from '{draft.status}' to '{req.status}'.",
            )
        if draft.version != req.version:
            raise HTTPException(
                status_code=409,
                detail=f"Version conflict: expected {draft.version}, got {req.version}. Reload before deciding.",
            )

        # B2/B3 + S-7 stale-inventory check if linked to a saved SwitchDecision
        if draft.decision_id and req.status in ("Submitted for MD", "Approved"):
            dec = db.query(SwitchDecision).filter(SwitchDecision.id == draft.decision_id).first()
            if dec:
                is_stale, saved_on_hand, cur_on_hand = _is_decision_stale(db, dec)
                if is_stale:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "stale_inventory",
                            "message": (
                                f"Inventory on {dec.po_number} changed since decision {dec.id} was saved "
                                f"(saved={saved_on_hand} kg, current={cur_on_hand} kg)."
                            ),
                        },
                    )

        # S-1: ALL final approvals/rejections require Factory MD
        if draft.requires_md_approval and req.status in ("Approved", "Rejected") and user.role != "Factory MD":
            raise HTTPException(
                status_code=403,
                detail="Only Factory MD can grant final approval on PO / UD / waiver drafts.",
            )
        if draft.created_by and draft.created_by == user.user_id and req.status == "Approved":
            raise HTTPException(
                status_code=403,
                detail="Maker cannot approve their own draft (separation of duties).",
            )

        now_str = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
        upd_values: dict = {
            "status": req.status,
            "version": ApprovalDraftRecord.version + 1,
        }
        if req.status in ("Approved", "Rejected"):
            upd_values["locked_at"] = now_str
            upd_values["decided_at"] = now_str
            upd_values["decided_by"] = user.user_id

        upd = db.execute(
            update(ApprovalDraftRecord)
            .where(
                ApprovalDraftRecord.id == draft_id,
                ApprovalDraftRecord.factory_id == user.factory_id,
                ApprovalDraftRecord.version == req.version,
                ApprovalDraftRecord.status == draft.status,
            )
            .values(**upd_values)
        )
        if upd.rowcount == 0:
            db.rollback()
            raise HTTPException(status_code=409, detail="Draft changed concurrently. Reload and retry.")

        db.refresh(draft)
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


@app.get(
    f"{settings.api_prefix}/approvals/{{draft_id}}/pdf",
    tags=["Approvals & Audit"],
    summary="Export Buyer Mill-Waiver & Carbon PDF",
    description="Generates a downloadable ReportLab PDF containing the Buyer Mill-Waiver and estimated UN SDG 9.4 avoided air-freight CO₂e emissions. **RBAC:** `Merchandiser`, `Factory MD`. **Errors:** `401`, `403`, `404`.",
)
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
