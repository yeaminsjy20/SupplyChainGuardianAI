import atexit
import os
import sys
import tempfile
import uuid

import pytest

_TMP_DB = os.path.join(tempfile.gettempdir(), f"guardian_round3_{uuid.uuid4().hex[:8]}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["DEMO_MODE"] = "true"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402
from app.config import settings  # noqa: E402
from app.db.models import AuditLogRecord  # noqa: E402
from app.db.seed import seed_database  # noqa: E402
from app.db.session import engine, init_db, scoped_session  # noqa: E402
from app.main import app  # noqa: E402
from app.services.risk_ml import is_monsoon_or_peak  # noqa: E402
from app.services.switch_milp import optimize_switch_milp  # noqa: E402


def _cleanup():
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        p = f"{_TMP_DB}{suffix}"
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass


atexit.register(_cleanup)

init_db()
seed_database()
client = TestClient(app)


def tok(role: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/demo-switch", json={"role": role})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def reset_db():
    r = client.post("/api/v1/demo/reset", headers=tok("Factory MD"))
    assert r.status_code == 200


def test_waiver_requires_md_and_version_binding():
    reset_db()
    mr = tok("Merchandiser")
    md = tok("Factory MD")

    # S-1: Merchandiser cannot approve Buyer Mill-Waiver
    assert client.post("/api/v1/approvals/apr-waiver/decide", json={"status": "Approved", "version": 1}, headers=mr).status_code == 403

    # S-3: Merchandiser submits -> edit resets status to Pending and bumps version
    assert client.post("/api/v1/approvals/apr-waiver/decide", json={"status": "Submitted for MD", "version": 1}, headers=mr).status_code == 200
    edited = client.patch("/api/v1/approvals/apr-waiver", json={"subject": "Updated Waiver Subject", "version": 2}, headers=mr)
    assert edited.status_code == 200
    assert edited.json()["status"] == "Pending"
    assert edited.json()["version"] == 3

    # Stale version rejected (409)
    assert client.post("/api/v1/approvals/apr-waiver/decide", json={"status": "Approved", "version": 2}, headers=md).status_code == 409

    # Current version approved by MD succeeds
    ok = client.post("/api/v1/approvals/apr-waiver/decide", json={"status": "Approved", "version": 3}, headers=md)
    assert ok.status_code == 200
    assert ok.json()["status"] == "Approved"


def test_switch_decision_rejects_forged_deficit():
    reset_db()
    mr = tok("Merchandiser")
    forged = client.post(
        "/api/v1/switch/decisions",
        json={"po_number": "PO #409", "deficit_kg": 500, "moq_kg": 1500, "ud_days": 2, "days_to_cutoff": 9},
        headers=mr,
    )
    assert forged.status_code == 422
    assert forged.json()["detail"]["code"] == "deficit_mismatch"
    assert forged.json()["detail"]["server_deficit_kg"] == 1400


def test_dashboard_and_suppliers_buyer_scoped():
    reset_db()
    mr = tok("Merchandiser")
    bh = tok("Buying House")

    # Add a PO belonging to ANOTHER buyer (Buyer-UK-03) with a huge yarn deficit
    client.post(
        "/api/v1/pos",
        json={
            "po_number": "PO #777",
            "buyer_code": "Buyer-UK-03",
            "supplier_name": "Dyeing House D",
            "style": "Other Buyer Secret Order",
            "qty": 50000,
            "on_hand_kg": 0,
        },
        headers=mr,
    )

    dash_mr = client.get("/api/v1/dashboard", headers=mr).json()
    dash_bh = client.get("/api/v1/dashboard", headers=bh).json()
    assert dash_bh["total_portfolio_yarn_deficit_kg"] < dash_mr["total_portfolio_yarn_deficit_kg"]

    sup_bh = client.get("/api/v1/suppliers", headers=bh).json()
    assert sup_bh["privacy_masked"] is True
    for s in sup_bh["suppliers"]:
        assert "moq_kg" not in s
        assert "ud_lead_time_days" not in s
        assert "on_time_pct" not in s
        assert "risk_score" not in s


def test_rejects_infinity_nan_and_bad_csv():
    reset_db()
    mr = tok("Merchandiser")

    bad_inf = client.post(
        "/api/v1/pos",
        content='{"po_number":"PO #INF","buyer_code":"Buyer-EU-07","supplier_name":"Mill A","style":"Test","qty":100,"air_freight_risk_usd":Infinity}',
        headers={**mr, "Content-Type": "application/json"},
    )
    assert bad_inf.status_code == 422

    csv_bytes = (
        "po_number,buyer_code,supplier_name,style,qty,air_freight_risk_usd\n"
        "PO #801,Buyer-EU-07,Mill A,Valid Tee,1000,12000\n"
        "PO #802,Buyer-EU-07,Mill A,Bad Float,1000,Infinity\n"
    ).encode("utf-8")
    imp = client.post(
        "/api/v1/pos/import-csv",
        files={"file": ("mixed.csv", csv_bytes, "text/csv")},
        headers=mr,
    )
    assert imp.status_code == 200
    body = imp.json()
    assert body["imported_pos"] == ["PO #801"]
    assert len(body["errors"]) == 1
    assert body["errors"][0]["po_number"] == "PO #802"
    # /pos still loads cleanly
    assert client.get("/api/v1/pos", headers=mr).status_code == 200


def test_manual_stock_adjustment_policy_idempotency_and_reconcile():
    reset_db()
    mr = tok("Merchandiser")
    md = tok("Factory MD")

    # 1. Small increase (+100 kg <= min(200, ceil(0.05*2200)=110)) auto-posts for Merchandiser
    r1 = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": 100, "reason_code": "PHYSICAL_COUNT", "note": "Recounted Store A shelf", "expected_inventory_rev": 0},
        headers={**mr, "Idempotency-Key": "idem-1"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "posted"
    assert r1.json()["on_hand"] == 1500
    assert r1.json()["inventory_rev"] == 1

    # Replay with same Idempotency-Key returns replayed=True without double posting
    r1_rep = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": 100, "reason_code": "PHYSICAL_COUNT", "note": "Recounted Store A shelf", "expected_inventory_rev": 0},
        headers={**mr, "Idempotency-Key": "idem-1"},
    )
    assert r1_rep.status_code == 200
    assert r1_rep.json()["replayed"] is True

    # Stale expected_inventory_rev returns 409
    stale = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": 10, "reason_code": "PHYSICAL_COUNT", "note": "Stale rev attempt test", "expected_inventory_rev": 0},
        headers={**mr, "Idempotency-Key": "idem-stale"},
    )
    assert stale.status_code == 409

    # 2. Cannot drop below allocated (600 kg)
    below = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "set", "qty": 500, "reason_code": "PHYSICAL_COUNT", "note": "Counted below allocated", "expected_inventory_rev": 1},
        headers={**md, "Idempotency-Key": "idem-below"},
    )
    assert below.status_code == 422

    # 3. Over-cap (+500 kg) by Merchandiser queues as pending_approval; stock unchanged
    over = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": 500, "reason_code": "PHYSICAL_COUNT", "note": "Found extra yarn pallet", "expected_inventory_rev": 1},
        headers={**mr, "Idempotency-Key": "idem-over"},
    )
    assert over.status_code == 200
    assert over.json()["status"] == "pending_approval"
    ev_id = over.json()["event"]["id"]

    # Merchandiser CANNOT approve own request (403)
    assert client.post(f"/api/v1/stock-adjustments/{ev_id}/decide", json={"decision": "approve"}, headers=mr).status_code == 403

    # Factory MD approves -> stock jumps 1500 -> 2000
    md_app = client.post(f"/api/v1/stock-adjustments/{ev_id}/decide", json={"decision": "approve"}, headers=md)
    assert md_app.status_code == 200
    assert md_app.json()["on_hand"] == 2000

    # 4. Any reduction by Merchandiser goes pending_approval
    red = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": -50, "reason_code": "DAMAGE_SHRINKAGE", "note": "Water damaged yarn cones", "expected_inventory_rev": 2},
        headers={**mr, "Idempotency-Key": "idem-red"},
    )
    assert red.status_code == 200
    assert red.json()["status"] == "pending_approval"

    # 5. Ledger reconciles with zero drift
    rec = client.get("/api/v1/bom/PO%20%23409/reconcile", headers=mr).json()
    assert rec["ok"] is True
    assert all(it["drift"] == 0 for it in rec["items"])


def test_wastage_patch_invalidates_saved_decision():
    reset_db()
    mr = tok("Merchandiser")
    md = tok("Factory MD")

    saved = client.post(
        "/api/v1/switch/decisions",
        json={"po_number": "PO #409", "deficit_kg": 1400, "moq_kg": 1500, "ud_days": 2, "days_to_cutoff": 9},
        headers=mr,
    ).json()
    drafts = client.post(f"/api/v1/switch/decisions/{saved['id']}/drafts", headers=mr).json()
    draft_id = drafts["drafts"][0]["id"]

    # Persist wastage change (bumps inventory_rev even though on_hand stays 1400!)
    pw = client.patch("/api/v1/bom/PO%20%23409/items/bom-yarn", json={"wastage_pct": 14}, headers=mr)
    assert pw.status_code == 200
    assert pw.json()["deficit"] == 1480

    # Saved decision is now stale (409)
    stale = client.post(f"/api/v1/approvals/{draft_id}/decide", json={"status": "Approved", "version": 1}, headers=md)
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "stale_inventory"


def test_audit_chain_verify_and_tamper_detection():
    reset_db()
    md = tok("Factory MD")
    ok = client.get("/api/v1/audit/verify", headers=md).json()
    assert ok["ok"] is True
    assert ok["checked"] >= 1

    # Tamper with an audit entry directly in DB and verify chain catches it
    with scoped_session(settings.demo_factory_id) as db:
        row = db.query(AuditLogRecord).first()
        assert row is not None
        row.target = "TAMPERED"
        db.commit()

    broken = client.get("/api/v1/audit/verify", headers=md).json()
    assert broken["ok"] is False


def test_milp_cost_includes_deadstock_credit_and_monsoon_uses_etd():
    res = optimize_switch_milp(
        deficit_kg=1400,
        moq_kg=1500,
        air_freight_usd=28000.0,
        mill_premium_usd=1850.0,
        ud_fee_usd=350.0,
        ud_days=2,
        days_to_cutoff=9,
    )
    assert res["recommend_switch"] is True
    assert res["allocated_buffer_kg"] == 100
    # 1850 + 350 - 3.20 * 100 = 1880.0
    assert res["optimal_cost_usd"] == 1880.0

    assert is_monsoon_or_peak("2026-07-15") == 1.0
    assert is_monsoon_or_peak("2026-03-15") == 0.0
