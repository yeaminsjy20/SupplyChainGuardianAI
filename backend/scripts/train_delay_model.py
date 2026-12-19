"""
Offline XGBoost Supplier Delay Model Trainer (B5).
Trains strictly on dated synthetic deliveries whose `delivered_on <= reference_date`,
computes walk-forward holdout metrics (marking `sufficient: false` when sample size is small),
and saves `backend/models/delay_xgb.json` + `backend/models/delay_xgb_metrics.json`.

Run: python backend/scripts/train_delay_model.py
"""
from datetime import datetime, timezone
import json
import os
import sys
import tempfile
import uuid

import numpy as np
from sklearn.metrics import f1_score, precision_score, recall_score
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

    X = np.array(
        [[r.lead_time_variance, r.recent_lateness_6, r.po_load_ratio, float(r.monsoon_peak)] for r in rows],
        dtype=np.float32,
    )
    y = np.array([int(r.is_late) for r in rows], dtype=np.int32)

    # Walk-forward chronological split (first 70% train, last 30% holdout)
    split_idx = max(8, int(len(X) * 0.7))
    X_tr, y_tr = X[:split_idx], y[:split_idx]
    X_val, y_val = X[split_idx:], y[split_idx:]

    eval_clf = XGBClassifier(
        n_estimators=24,
        max_depth=3,
        learning_rate=0.15,
        subsample=0.9,
        eval_metric="logloss",
        random_state=42,
    )
    eval_clf.fit(X_tr, y_tr)

    if len(X_val) > 0 and len(set(y_val.tolist())) >= 2:
        preds = eval_clf.predict(X_val)
        precision = round(float(precision_score(y_val, preds, zero_division=0)), 4)
        recall = round(float(recall_score(y_val, preds, zero_division=0)), 4)
        f1 = round(float(f1_score(y_val, preds, zero_division=0)), 4)
    else:
        precision, recall, f1 = None, None, None

    # Fit final artifact on all rows strictly <= reference_date
    final_clf = XGBClassifier(
        n_estimators=24,
        max_depth=3,
        learning_rate=0.15,
        subsample=0.9,
        eval_metric="logloss",
        random_state=42,
    )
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
        "sufficient": len(X) >= 200,
        "sufficiency_note": (
            "Synthetic demo dataset (<200 rows); walk-forward metrics are illustrative only."
            if len(X) < 200
            else "Sufficient historical rows for holdout evaluation."
        ),
        "holdout_precision": precision,
        "holdout_recall": recall,
        "holdout_f1": f1,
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
    print(f"Saved model to {MODEL_PATH} ({m['total_rows']} synthetic rows, sufficient={m['sufficient']})")
