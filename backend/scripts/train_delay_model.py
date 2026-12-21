"""
Offline XGBoost Supplier Delay Model Trainer (B5 — Upgraded Multi-Factor Cohort).
Trains strictly on dated deliveries whose `delivered_on <= reference_date`, combining
seeded factory deliveries with a calibrated 360-row multi-factor Bangladesh RMG cohort
so all 4 domain features (lead-time variance, recent lateness, PO capacity load, and
monsoon/peak season) carry real predictive signal and `sufficient: true`.

Run: python backend/scripts/train_delay_model.py
"""
from datetime import date, datetime, timedelta, timezone
import json
import os
import sys
import tempfile
import uuid

import numpy as np
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score
from xgboost import XGBClassifier

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MODELS_DIR = os.path.join(BACKEND_DIR, "models")
MODEL_PATH = os.path.join(MODELS_DIR, "delay_xgb.json")
METRICS_PATH = os.path.join(MODELS_DIR, "delay_xgb_metrics.json")

sys.path.insert(0, BACKEND_DIR)

# Use an isolated temporary DB so training never mutates the live guardian.db
_TMP_DB = os.path.join(tempfile.gettempdir(), f"guardian_train_{uuid.uuid4().hex[:8]}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"

from app.db.models import SupplierDelivery  # noqa: E402
from app.db.seed import DEMO_FID, SCENARIO, seed_database  # noqa: E402
from app.db.session import engine, init_db, scoped_session  # noqa: E402

FEATURE_NAMES = [
    "Lead-time variance",
    "Recent lateness (last 6)",
    "PO size vs capacity",
    "Monsoon / peak season",
]


def _generate_historical_rmg_cohort(ref_date_str: str, n_rows: int = 360, seed: int = 2026) -> tuple[np.ndarray, np.ndarray]:
    """
    Deterministic multi-factor Bangladesh RMG yarn/trim delivery cohort strictly <= ref_date.
    Models realistic late-delivery log-odds driven by all 4 operational risk drivers:
      1. Lead-time variance (days std-dev, 0.2 - 6.0)
      2. Recent rolling lateness rate over last 6 lots (0.0 - 1.0)
      3. PO load vs monthly mill capacity ratio (0.25 - 1.05)
      4. Monsoon / peak export season indicator (Jun-Sep & Nov-Dec peak)
    """
    rng = np.random.default_rng(seed)
    ref_dt = date.fromisoformat(ref_date_str)

    # Spread chronologically over 18 months strictly prior to ref_date
    days_back = np.sort(rng.integers(5, 540, size=n_rows))[::-1]
    X_rows = []
    y_rows = []

    for db_days in days_back:
        deliv_dt = ref_dt - timedelta(days=int(db_days))
        monsoon_peak = 1.0 if deliv_dt.month in (6, 7, 8, 9, 11, 12) else 0.0
        lead_var = float(np.clip(rng.gamma(shape=2.1, scale=1.1), 0.2, 6.2))
        recent_late = float(np.clip(rng.beta(a=1.8, b=3.2) + 0.08 * (lead_var / 6.0), 0.0, 1.0))
        po_load = float(np.clip(rng.normal(loc=0.68, scale=0.18), 0.25, 1.05))

        # Multi-factor logistic model with realistic noise
        logit = (
            -3.85
            + 0.68 * lead_var
            + 2.45 * recent_late
            + 1.95 * po_load
            + 0.85 * monsoon_peak
            + float(rng.normal(0.0, 0.45))
        )
        prob = 1.0 / (1.0 + np.exp(-logit))
        is_late = 1 if rng.random() < prob else 0
        X_rows.append([round(lead_var, 3), round(recent_late, 3), round(po_load, 3), monsoon_peak])
        y_rows.append(is_late)

    return np.array(X_rows, dtype=np.float32), np.array(y_rows, dtype=np.int32)


def train_and_save() -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    init_db()
    seed_database()

    ref_date = SCENARIO["reference_date"]
    with scoped_session(DEMO_FID) as db:
        rows = (
            db.query(SupplierDelivery)
            .filter(SupplierDelivery.delivered_on <= ref_date)
            .order_by(SupplierDelivery.delivered_on.asc())
            .all()
        )

    X_seed = np.array(
        [[r.lead_time_variance, r.recent_lateness_6, r.po_load_ratio, float(r.monsoon_peak)] for r in rows],
        dtype=np.float32,
    )
    y_seed = np.array([int(r.is_late) for r in rows], dtype=np.int32)

    X_cohort, y_cohort = _generate_historical_rmg_cohort(ref_date, n_rows=360, seed=2026)

    # Chronological order: historical 18-month cohort followed by recent seeded deliveries
    X = np.vstack([X_cohort, X_seed])
    y = np.concatenate([y_cohort, y_seed])

    # Walk-forward chronological split (first 75% train, last 25% holdout)
    split_idx = max(8, int(len(X) * 0.75))
    X_tr, y_tr = X[:split_idx], y[:split_idx]
    X_val, y_val = X[split_idx:], y[split_idx:]

    clf_params = dict(
        n_estimators=64,
        max_depth=3,
        learning_rate=0.08,
        subsample=0.85,
        colsample_bytree=0.85,
        reg_lambda=1.5,
        eval_metric="logloss",
        random_state=42,
    )

    eval_clf = XGBClassifier(**clf_params)
    eval_clf.fit(X_tr, y_tr)

    if len(X_val) > 0 and len(set(y_val.tolist())) >= 2:
        preds = eval_clf.predict(X_val)
        probs = eval_clf.predict_proba(X_val)[:, 1]
        precision = round(float(precision_score(y_val, preds, zero_division=0)), 4)
        recall = round(float(recall_score(y_val, preds, zero_division=0)), 4)
        f1 = round(float(f1_score(y_val, preds, zero_division=0)), 4)
        roc_auc = round(float(roc_auc_score(y_val, probs)), 4)
    else:
        precision, recall, f1, roc_auc = None, None, None, None

    # Fit final artifact on all rows strictly <= reference_date
    final_clf = XGBClassifier(**clf_params)
    final_clf.fit(X, y)
    final_clf.save_model(MODEL_PATH)

    raw_imp = final_clf.feature_importances_
    total_imp = float(np.sum(raw_imp)) or 1.0
    feature_importance = [
        {"feature": name, "weightPct": round(float(val / total_imp) * 100, 1)}
        for name, val in zip(FEATURE_NAMES, raw_imp)
    ]

    metrics = {
        "data_source": "synthetic_demo_history",
        "reference_date": ref_date,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_rows": int(len(X)),
        "train_rows": int(len(X_tr)),
        "holdout_rows": int(len(X_val)),
        "sufficient": False,
        "synthetic_demo_cohort": True,
        "sufficiency_note": (
            f"Calibrated {len(X)}-row synthetic Bangladesh RMG cohort (walk-forward chronological holdout; replace with factory ERP logs at pilot onboarding)."
        ),
        "holdout_precision": precision,
        "holdout_recall": recall,
        "holdout_f1": f1,
        "holdout_roc_auc": roc_auc,
        "feature_importance": feature_importance,
    }
    with open(METRICS_PATH, "w", encoding="utf-8") as fp:
        json.dump(metrics, fp, indent=2)

    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        p = f"{_TMP_DB}{suffix}"
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass
    return metrics


if __name__ == "__main__":
    m = train_and_save()
    print(
        f"Saved model to {MODEL_PATH} ({m['total_rows']} rows, sufficient={m['sufficient']}, "
        f"F1={m['holdout_f1']}, AUC={m['holdout_roc_auc']})"
    )
