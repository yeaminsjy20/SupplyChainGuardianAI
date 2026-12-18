import os
import sys
import tempfile

# Isolated temp DB for pytest
_TMP_DB = os.path.join(tempfile.gettempdir(), "guardian_pytest.db")
if os.path.exists(_TMP_DB):
    os.remove(_TMP_DB)
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["DEMO_MODE"] = "true"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.db.seed import seed_database  # noqa: E402
from app.db.session import init_db  # noqa: E402

init_db()
seed_database()
client = TestClient(app)


def token_for(role: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/demo-switch", json={"role": role})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health_and_readiness():
    assert client.get("/api/v1/health").status_code == 200
    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["rag_chunks_indexed"] >= 4
    assert body["ml_engine"] == "xgboost"


def test_tenant_isolation_and_buying_house_zero_leaks():
    bh_hdr = token_for("Buying House")
    # 1. Buying House cannot access Merchandiser-only BOM or OCR endpoints
    assert client.get("/api/v1/bom/PO #409", headers=bh_hdr).status_code == 403
    assert client.post("/api/v1/copilot/query", json={"query": "PO 409"}, headers=bh_hdr).status_code == 403

    # 2. Buying House sees ONLY Buyer-EU-07 POs and NEVER competitor factory PO #999 or other buyers
    pos_resp = client.get("/api/v1/pos", headers=bh_hdr)
    assert pos_resp.status_code == 200
    pos = pos_resp.json()
    assert len(pos) > 0
    for p in pos:
        assert p["buyer_code"] == "Buyer-EU-07"
        assert p["po_number"] != "PO #999"
        assert "unit_price_usd" not in p
        assert "cm_cost_usd" not in p
        assert "air_freight_risk_usd" not in p

    # 3. Buying House Switch Simulator strips all financial fields (strict allowlist)
    sw = client.post("/api/v1/switch/simulate", json={"ud_days": 2, "days_to_cutoff": 9}, headers=bh_hdr)
    assert sw.status_code == 200
    sw_body = sw.json()
    assert sw_body["privacy_masked"] is True
    assert "net_savings_usd" not in sw_body
    assert "effective_air_freight_usd" not in sw_body


def test_cutoff_infeasibility_gate_and_milp():
    mr_hdr = token_for("Merchandiser")
    # ud_days=8 + mill_lead_days=2 = Day 10 > Day 9 cut-off -> BLOCKED_CUTOFF
    blocked = client.post(
        "/api/v1/switch/simulate",
        json={"ud_days": 8, "days_to_cutoff": 9, "deficit_kg": 1400, "moq_kg": 1500},
        headers=mr_hdr,
    )
    assert blocked.status_code == 200
    b = blocked.json()
    assert b["feasible"] is False
    assert b["misses_cutoff"] is True
    assert b["verdict"] == "BLOCKED_CUTOFF"
    assert b["directive"] == "STOP"

    # Feasible switch -> SciPy MILP recommends Mill C + 100 kg reallocation
    ok = client.post(
        "/api/v1/switch/simulate",
        json={"ud_days": 2, "days_to_cutoff": 9, "deficit_kg": 1400, "moq_kg": 1500},
        headers=mr_hdr,
    )
    assert ok.status_code == 200
    o = ok.json()
    assert o["feasible"] is True
    assert o["net_savings_usd"] == 25800.0
    assert o["milp"]["recommend_switch"] is True
    assert o["milp"]["allocated_buffer_kg"] == 100


def test_ocr_math_gate_422_and_replay_409():
    mr_hdr = token_for("Merchandiser")
    # Mismatched total: 1200 * 3.20 = 3840 != 4200
    ext = client.post(
        "/api/v1/ocr/challans/extract",
        json={
            "challan_no": "CH-TEST-001",
            "po_number": "PO #409",
            "raw_qty": "১২০০",
            "raw_unit_price": "৩.২০",
            "raw_total": "৪,২০০.০০",
        },
        headers=mr_hdr,
    )
    assert ext.status_code == 200
    cid = ext.json()["id"]
    assert ext.json()["math_gate_passed"] is False
    assert ext.json()["verdict"] == "MATH_MISMATCH"

    # Hard 422 on commit while mismatched
    bad_commit = client.post(f"/api/v1/ocr/challans/{cid}/commit", headers=mr_hdr)
    assert bad_commit.status_code == 422

    # Fix total -> commit succeeds (200) and updates PO #409 deficit from 1400 -> 200
    good_commit = client.post(
        f"/api/v1/ocr/challans/{cid}/commit",
        json={"qty": 1200, "unit_price_usd": 3.2, "total_usd": 3840.0},
        headers=mr_hdr,
    )
    assert good_commit.status_code == 200
    assert good_commit.json()["new_deficit_kg"] == 200

    # Replay attempt blocked with 409
    replay = client.post(f"/api/v1/ocr/challans/{cid}/commit", headers=mr_hdr)
    assert replay.status_code == 409


def test_xgboost_cold_start_and_k_anonymity():
    mr_hdr = token_for("Merchandiser")
    sup_resp = client.get("/api/v1/suppliers", headers=mr_hdr)
    assert sup_resp.status_code == 200
    sups = {s["id"]: s for s in sup_resp.json()["suppliers"]}
    assert sups["dyeing-d"]["rule_based_fallback"] is True
    assert sups["dyeing-d"]["verdict"] == "INSUFFICIENT_HISTORY"
    assert sups["supplier-b"]["risk_score"] > sups["mill-c"]["risk_score"]

    # k >= 5 benchmark stays locked (only 2 factories seeded)
    bm = client.get("/api/v1/suppliers/sup-b-gazipur/benchmarks", headers=mr_hdr)
    assert bm.status_code == 200
    assert bm.json()["unlocked"] is False
    assert "pooled_otif_pct_bucket" not in bm.json()


def test_copilot_chromadb_and_out_of_scope():
    mr_hdr = token_for("Merchandiser")
    r1 = client.post("/api/v1/copilot/query", json={"query": "What penalty applies if we miss the cut-off?"}, headers=mr_hdr)
    assert r1.status_code == 200
    assert r1.json()["sql"]["template_name"] == "po_cutoff_penalty_exposure"
    assert "§7.2" in r1.json()["rag"]["clause_id"]

    r_oos = client.post("/api/v1/copilot/query", json={"query": "Tell me tomorrow's weather in London"}, headers=mr_hdr)
    assert r_oos.status_code == 200
    assert r_oos.json()["verdict"] == "OUT_OF_SCOPE"
    assert r_oos.json()["rag"] is None


def test_approval_role_separation_and_pdf():
    mr_hdr = token_for("Merchandiser")
    md_hdr = token_for("Factory MD")

    # Merchandiser CANNOT final-approve high-value Mill C PO
    r_forbid = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved"}, headers=mr_hdr)
    assert r_forbid.status_code == 403

    # Factory MD approves -> locks permanently
    r_ok = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved"}, headers=md_hdr)
    assert r_ok.status_code == 200
    assert client.post("/api/v1/approvals/apr-po/decide", json={"status": "Rejected"}, headers=md_hdr).status_code == 409

    # PDF export works via ReportLab
    pdf = client.get("/api/v1/approvals/apr-waiver/pdf", headers=md_hdr)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")
