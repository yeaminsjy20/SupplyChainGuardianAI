from datetime import date
import json
import os
import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session
from xgboost import XGBClassifier

from app.config import settings
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import PurchaseOrder, Supplier, SupplierDelivery

MONSOON_PEAK_MONTHS = {6, 7, 8, 9, 11, 12}


def is_monsoon_or_peak(etd_str: str | None) -> float:
    """Compute monsoon / peak export season flag from the target PO's ETD month."""
    if etd_str:
        try:
            dt = date.fromisoformat(etd_str[:10])
            return 1.0 if dt.month in MONSOON_PEAK_MONTHS else 0.0
        except ValueError:
            pass
    return 1.0 if date.today().month in MONSOON_PEAK_MONTHS else 0.0

FEATURE_NAMES = [
    "Lead-time variance",
    "Recent lateness (last 6)",
    "PO size vs capacity",
    "Monsoon / peak season",
]

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODEL_ARTIFACT_PATH = os.path.join(_BACKEND_DIR, "models", "delay_xgb.json")
METRICS_ARTIFACT_PATH = os.path.join(_BACKEND_DIR, "models", "delay_xgb_metrics.json")

_CACHED_MODEL: XGBClassifier | None = None
_CACHED_METRICS: dict | None = None


def load_delay_model() -> tuple[XGBClassifier | None, dict]:
    """Load the pre-trained offline XGBoost booster once (never fits during GET requests)."""
    global _CACHED_MODEL, _CACHED_METRICS
    if _CACHED_MODEL is not None and _CACHED_METRICS is not None:
        return _CACHED_MODEL, _CACHED_METRICS

    metrics: dict = {
        "data_source": "synthetic_demo_history",
        "sufficient": False,
        "feature_importance": [
            {"feature": "Lead-time variance", "weightPct": 38.0},
            {"feature": "Recent lateness (last 6)", "weightPct": 31.0},
            {"feature": "PO size vs capacity", "weightPct": 19.0},
            {"feature": "Monsoon / peak season", "weightPct": 12.0},
        ],
    }
    if os.path.exists(METRICS_ARTIFACT_PATH):
        try:
            with open(METRICS_ARTIFACT_PATH, encoding="utf-8") as fp:
                metrics = json.load(fp)
        except Exception:
            pass

    if os.path.exists(MODEL_ARTIFACT_PATH):
        clf = XGBClassifier()
        clf.load_model(MODEL_ARTIFACT_PATH)
        _CACHED_MODEL = clf
        _CACHED_METRICS = metrics
        return _CACHED_MODEL, _CACHED_METRICS

    _CACHED_METRICS = metrics
    return None, metrics


def score_suppliers_xgboost(db: Session, factory_id: str, po_etd: str | None = None) -> dict:
    """
    Scores suppliers using the pre-trained offline XGBoost artifact (`backend/models/delay_xgb.json`),
    enforcing the <60-day / <5-delivery deterministic cold-start fallback for new vendors.
    Uses the target PO's ETD month for the monsoon/peak feature instead of averaging historical flags.
    Never calls `.fit()` at request time.
    """
    suppliers = db.query(Supplier).filter(Supplier.factory_id == factory_id).all()
    deliveries = db.query(SupplierDelivery).filter(SupplierDelivery.factory_id == factory_id).all()
    open_pos = db.query(PurchaseOrder).filter(PurchaseOrder.factory_id == factory_id).all()

    model, metrics = load_delay_model()
    feature_importance = metrics.get("feature_importance", [])
    data_source = str(metrics.get("data_source", "synthetic_demo_history"))
    is_synthetic = data_source == "synthetic_demo_history"
    default_season_flag = is_monsoon_or_peak(po_etd or (open_pos[0].etd if open_pos else None))

    scored = []
    for sup in suppliers:
        sup_dels = [d for d in deliveries if d.supplier_id == sup.id]
        sup_pos = [p for p in open_pos if p.supplier_name == sup.name or sup.name.split(" (")[0] in p.supplier_name]
        season_flag = is_monsoon_or_peak(po_etd) if po_etd else (
            is_monsoon_or_peak(sup_pos[0].etd) if sup_pos else default_season_flag
        )
        cold_start = sup.active_days < 60 or len(sup_dels) < 5
        if cold_start or model is None:
            risk_score = 0.52
            verdict = Verdict.INSUFFICIENT_HISTORY
        else:
            avg_feat = np.array(
                [[
                    float(np.mean([d.lead_time_variance for d in sup_dels])),
                    float(np.mean([d.recent_lateness_6 for d in sup_dels])),
                    float(np.mean([d.po_load_ratio for d in sup_dels])),
                    season_flag,
                ]],
                dtype=np.float32,
            )
            risk_score = round(float(model.predict_proba(avg_feat)[0][1]), 2)
            verdict = Verdict.SUPPORTED_APPROVED

        on_time_pct = (
            round((1.0 - float(np.mean([d.is_late for d in sup_dels]))) * 100)
            if sup_dels
            else 75
        )
        risk_level = "critical" if risk_score >= 0.70 else "warning" if risk_score >= 0.45 else "healthy"
        scored.append({
            "id": sup.id,
            "name": sup.name,
            "location": sup.location,
            "specialty": sup.specialty,
            "risk_score": risk_score,
            "risk_level": risk_level,
            "on_time_pct": on_time_pct,
            "buyer_approved": sup.buyer_approved,
            "ud_lead_time_days": sup.ud_lead_time_days,
            "moq_kg": sup.moq_kg,
            "rule_based_fallback": cold_start or (model is None),
            "verdict": verdict.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict].value,
        })

    return {
        "model_engine": "XGBoost (saved artifact) + <60d Cold-Start Guard" if model is not None else "Rule-Only Fallback",
        "model_artifact": "backend/models/delay_xgb.json" if model is not None else None,
        "data_source": data_source,
        "synthetic_demo_cohort": is_synthetic,
        "metrics": {
            "sufficient": False if is_synthetic else bool(metrics.get("sufficient", False)),
            "synthetic_demo_cohort": is_synthetic,
            "total_rows": metrics.get("total_rows", len(deliveries)),
            "holdout_precision": metrics.get("holdout_precision"),
            "holdout_recall": metrics.get("holdout_recall"),
            "holdout_f1": metrics.get("holdout_f1"),
            "sufficiency_note": metrics.get("sufficiency_note", "Synthetic demo rows."),
        },
        "suppliers": scored,
        "feature_importance": feature_importance,
    }


def get_k_anonymous_benchmarks(db: Session, global_supplier_key: str) -> dict:
    """
    Security S5: Cross-factory k >= 5 benchmark gate with winsorization & 5% bucketing.
    Returns ZERO numeric benchmark data when fewer than k_anonymity_min factories contributed.
    """
    rows = (
        db.query(
            SupplierDelivery.factory_id,
            func.avg(SupplierDelivery.is_late).label("late_rate"),
        )
        .execution_options(bypass_tenant_scope=True)
        .filter(SupplierDelivery.global_supplier_key == global_supplier_key)
        .group_by(SupplierDelivery.factory_id)
        .all()
    )
    contributing = len(rows)
    if contributing < settings.k_anonymity_min:
        return {
            "unlocked": False,
            "global_supplier_key": global_supplier_key,
            "contributing_factories": contributing,
            "required_k": settings.k_anonymity_min,
            "verdict": Verdict.PRIVACY_MASKED.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.PRIVACY_MASKED].value,
        }

    # Winsorize + round to nearest 5% bucket to mitigate differencing attacks
    rates = sorted(float(r.late_rate) for r in rows)
    lo = max(0, int(len(rates) * 0.05))
    hi = max(lo + 1, int(len(rates) * 0.95))
    trimmed = rates[lo:hi]
    avg_otif = (1.0 - float(np.mean(trimmed))) * 100.0
    bucketed_otif = int(round(avg_otif / 5.0) * 5)

    return {
        "unlocked": True,
        "global_supplier_key": global_supplier_key,
        "contributing_factories": contributing,
        "required_k": settings.k_anonymity_min,
        "pooled_otif_pct_bucket": bucketed_otif,
        "verdict": Verdict.SUPPORTED_APPROVED.value,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.SUPPORTED_APPROVED].value,
    }
