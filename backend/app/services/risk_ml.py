import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session
from xgboost import XGBClassifier

from app.config import settings
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import Supplier, SupplierDelivery

FEATURE_NAMES = [
    "Lead-time variance",
    "Recent lateness (last 6)",
    "PO size vs capacity",
    "Monsoon / peak season",
]


def score_suppliers_xgboost(db: Session, factory_id: str) -> dict:
    """
    Trains an XGBoost supplier delay classifier on verified factory delivery history,
    enforcing the <60-day / <5-delivery deterministic cold-start fallback for new vendors.
    """
    suppliers = db.query(Supplier).filter(Supplier.factory_id == factory_id).all()
    deliveries = db.query(SupplierDelivery).filter(SupplierDelivery.factory_id == factory_id).all()

    X_rows = []
    y_rows = []
    for d in deliveries:
        X_rows.append([d.lead_time_variance, d.recent_lateness_6, d.po_load_ratio, float(d.monsoon_peak)])
        y_rows.append(int(d.is_late))

    model = None
    feature_importance = [
        {"feature": "Lead-time variance", "weightPct": 38},
        {"feature": "Recent lateness (last 6)", "weightPct": 31},
        {"feature": "PO size vs capacity", "weightPct": 19},
        {"feature": "Monsoon / peak season", "weightPct": 12},
    ]

    if len(X_rows) >= 8 and len(set(y_rows)) >= 2:
        X = np.array(X_rows, dtype=np.float32)
        y = np.array(y_rows, dtype=np.int32)
        model = XGBClassifier(
            n_estimators=24,
            max_depth=3,
            learning_rate=0.15,
            subsample=0.9,
            eval_metric="logloss",
            random_state=42,
        )
        model.fit(X, y)
        raw_imp = model.feature_importances_
        total_imp = float(np.sum(raw_imp))
        if total_imp > 0:
            feature_importance = [
                {"feature": name, "weightPct": round(float(val / total_imp) * 100, 1)}
                for name, val in zip(FEATURE_NAMES, raw_imp)
            ]

    scored = []
    for sup in suppliers:
        sup_dels = [d for d in deliveries if d.supplier_id == sup.id]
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
                    float(np.mean([d.monsoon_peak for d in sup_dels])),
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
            "rule_based_fallback": cold_start,
            "verdict": verdict.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict].value,
        })

    return {
        "model_engine": "XGBoost + <60d Cold-Start Guard",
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
