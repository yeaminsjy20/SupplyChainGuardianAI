from collections import defaultdict
from decimal import Decimal
import time
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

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
from app.core.calc import bom_required_kg, evaluate_switch, to_decimal, verify_challan_math
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import ApprovalDraftRecord, BomItem, ChallanUpload, PurchaseOrder, StockLedgerEvent
from app.db.seed import seed_database
from app.db.session import append_audit_log, init_db, scoped_session
from app.services.copilot import get_chroma_collection, run_copilot_query
from app.services.ocr_pipeline import run_ocr_extraction, validate_and_sanitize_upload
from app.services.pdf_export import generate_waiver_and_carbon_pdf
from app.services.risk_ml import get_k_anonymous_benchmarks, score_suppliers_xgboost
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
    init_db()
    seed_database()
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
    return {
        "status": "ready",
        "database": "ok",
        "seeded_pos": po_count,
        "rag_chunks_indexed": rag_count,
        "ml_engine": "xgboost",
        "optimizer": "scipy.optimize.milp",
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
        yarn = db.query(BomItem).filter(BomItem.po_number == "PO #409", BomItem.is_yarn == True).first()  # noqa: E712
        deficit_kg = 0
        if yarn and yarn.grams_per_unit:
            req = bom_required_kg(yarn.po_qty, yarn.grams_per_unit, yarn.wastage_pct)
            deficit_kg = max(0, req - max(0, yarn.on_hand - yarn.allocated))

        at_risk = sum(1 for p in pos if p.risk != "healthy")
        if user.is_buying_house:
            return {
                "active_pos": len(pos),
                "at_risk_pos": at_risk,
                "air_freight_risk_usd": None,
                "yarn_deficit_kg": deficit_kg,
                "privacy_masked": True,
                "buyer_scope_id": user.buyer_scope_id,
            }
        total_air = sum(p.air_freight_risk_usd for p in pos)
        return {
            "active_pos": len(pos),
            "at_risk_pos": at_risk,
            "air_freight_risk_usd": round(total_air, 2),
            "yarn_deficit_kg": deficit_kg,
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
        existing = db.query(ChallanUpload).filter(ChallanUpload.challan_no == req.challan_no).first()
        if existing and existing.status == "committed":
            raise HTTPException(status_code=409, detail=f"Challan {req.challan_no} already committed.")
        if existing:
            existing.extracted_qty = res["extracted_qty"]
            existing.extracted_unit_price_usd = res["extracted_unit_price_usd"]
            existing.extracted_total_usd = res["extracted_total_usd"]
            existing.math_gate_passed = res["math_gate_passed"]
            challan_id = existing.id
        else:
            challan_id = f"ch-{uuid.uuid4().hex[:8]}"
            db.add(
                ChallanUpload(
                    id=challan_id,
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
                    status="pending_review",
                )
            )
        db.commit()
    return {"id": challan_id, **res}


@app.post(f"{settings.api_prefix}/ocr/challans")
async def upload_challan_file(
    file: UploadFile | None = File(default=None),
    challan_no: str = Form(default="CH-2026-UPLOAD"),
    po_ref: str = Form(default="PO #409"),
    raw_qty: str = Form(default="১২০০"),
    raw_unit_price: str = Form(default="৩.২০"),
    raw_total: str = Form(default="৩,৮৪০.০০"),
    user: AuthContext = Depends(require_roles("Merchandiser")),
):
    check_rate_limit(f"ocr:{user.factory_id}")
    clean_png = None
    if file is not None:
        raw = await file.read()
        _, clean_png = validate_and_sanitize_upload(raw, file.filename or "upload")
    res = run_ocr_extraction(
        challan_no=challan_no,
        po_number=po_ref,
        supplier_name="Supplier B (Gazipur)",
        material="Combed Cotton Yarn (30s)",
        raw_qty=raw_qty,
        raw_unit_price=raw_unit_price,
        raw_total=raw_total,
        clean_png=clean_png,
    )
    return res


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
    """Hard HTTP 422 on math mismatch; HTTP 409 on replay/duplicate commit (S7)."""
    with scoped_session(user.factory_id) as db:
        ch = db.query(ChallanUpload).filter(ChallanUpload.id == challan_id).first()
        if not ch:
            raise HTTPException(status_code=404, detail="Challan not found.")
        if ch.status == "committed":
            raise HTTPException(status_code=409, detail="Challan already committed (replay blocked).")

        qty = to_decimal(body.qty if body and body.qty is not None else ch.extracted_qty)
        price = to_decimal(body.unit_price_usd if body and body.unit_price_usd is not None else ch.extracted_unit_price_usd)
        total = to_decimal(body.total_usd if body and body.total_usd is not None else ch.extracted_total_usd)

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

        ch.extracted_qty = float(qty)
        ch.extracted_unit_price_usd = float(price)
        ch.extracted_total_usd = float(total)
        ch.math_gate_passed = True
        ch.status = "committed"

        db.add(
            StockLedgerEvent(
                id=f"ev-{uuid.uuid4().hex[:8]}",
                factory_id=user.factory_id,
                challan_id=ch.id,
                po_number=ch.po_number,
                event_type="challan_in",
                delta_qty=float(qty),
                unit=ch.unit,
                total_usd=float(total),
                actor_role=user.role,
            )
        )

        # Atomic closed-loop BOM & PO update
        new_deficit = None
        if ch.unit == "kg":
            yarn = db.query(BomItem).filter(BomItem.po_number == ch.po_number, BomItem.is_yarn == True).first()  # noqa: E712
            if yarn and yarn.grams_per_unit:
                yarn.on_hand += int(qty)
                req = bom_required_kg(yarn.po_qty, yarn.grams_per_unit, yarn.wastage_pct)
                free = max(0, yarn.on_hand - yarn.allocated)
                new_deficit = max(0, req - free)
                po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == ch.po_number).first()
                if po:
                    po.bom_readiness_pct = min(100, round((free / max(1, req)) * 100))

        audit = append_audit_log(
            db, user.factory_id, user.user_id, user.role, "Challan Committed",
            f"{ch.challan_no} (+{int(qty)} {ch.unit} to {ch.po_number})",
        )
        db.commit()
        return {
            "status": "committed",
            "challan_no": ch.challan_no,
            "po_number": ch.po_number,
            "new_deficit_kg": new_deficit,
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


# --- Approvals & Waiver PDF ---
class DecideApprovalRequest(BaseModel):
    status: str


@app.post(f"{settings.api_prefix}/approvals/{{draft_id}}/decide")
def decide_approval(
    draft_id: str,
    req: DecideApprovalRequest,
    user: AuthContext = Depends(require_roles("Merchandiser", "Factory MD")),
):
    with scoped_session(user.factory_id) as db:
        draft = db.query(ApprovalDraftRecord).filter(ApprovalDraftRecord.id == draft_id).first()
        if not draft:
            raise HTTPException(status_code=404, detail="Approval draft not found.")
        if draft.status in ("Approved", "Rejected"):
            raise HTTPException(status_code=409, detail="Signed draft is permanently locked.")
        if draft.requires_md_approval and req.status in ("Approved", "Rejected") and user.role != "Factory MD":
            raise HTTPException(
                status_code=403,
                detail="Only Factory MD can grant final approval on high-value PO / UD drafts.",
            )
        draft.status = req.status
        if req.status in ("Approved", "Rejected"):
            draft.locked_at = time.strftime("%Y-%m-%d %H:%M")
        audit = append_audit_log(db, user.factory_id, user.user_id, user.role, req.status, draft.title)
        db.commit()
        return {"id": draft.id, "status": draft.status, "locked_at": draft.locked_at, "audit_hash": audit.entry_hash}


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
            co2e_avoided_tonnes=11.03,
            audit_hash=draft.id,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{draft.id}_waiver_carbon.pdf"'},
        )
