import atexit
from concurrent.futures import ThreadPoolExecutor
import io
import os
import sys
import tempfile
import threading
import uuid

from PIL import Image
import pytest

# Isolated unique temp DB per pytest run (B0: never collides with release gates)
_TMP_DB = os.path.join(tempfile.gettempdir(), f"guardian_pytest_{uuid.uuid4().hex[:8]}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["DEMO_MODE"] = "true"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402
from app.config import DEFAULT_DEV_JWT_SECRET, Settings, settings  # noqa: E402
from app.core.auth import AuthContext, create_access_token  # noqa: E402
from app.db.models import BomItem, ChallanUpload, StockLedgerEvent  # noqa: E402
from app.db.seed import OTHER_FID, SCENARIO, seed_database  # noqa: E402
from app.db.session import engine, init_db, scoped_session  # noqa: E402
from app.main import app  # noqa: E402
from xgboost import XGBClassifier  # noqa: E402


def _cleanup_tmp_db():
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        p = f"{_TMP_DB}{suffix}"
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass


atexit.register(_cleanup_tmp_db)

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

    # Merchandiser CANNOT final-approve high-value Mill C PO OR Buyer Mill-Waiver (S-1)
    assert client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 1}, headers=mr_hdr).status_code == 403
    assert client.post("/api/v1/approvals/apr-waiver/decide", json={"status": "Approved", "version": 1}, headers=mr_hdr).status_code == 403

    # Factory MD approves -> locks permanently (version increments 1 -> 2)
    r_ok = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 1}, headers=md_hdr)
    assert r_ok.status_code == 200
    assert client.post("/api/v1/approvals/apr-po/decide", json={"status": "Rejected", "version": 2}, headers=md_hdr).status_code == 409

    # PDF export works via ReportLab
    pdf = client.get("/api/v1/approvals/apr-waiver/pdf", headers=md_hdr)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")


def test_b0_production_secret_guard_and_demo_reset():
    # Production boot refuses default dev secret when DEMO_MODE=false
    insecure = Settings(demo_mode=False, jwt_secret=DEFAULT_DEV_JWT_SECRET)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        insecure.validate_production_security()

    secure = Settings(demo_mode=False, jwt_secret="strong-prod-secret-value-123456")
    secure.validate_production_security()  # Should not raise

    # Unauthenticated /demo/reset is rejected (401); Buying House & Merchandiser are rejected (403)
    assert client.post("/api/v1/demo/reset").status_code == 401
    bh_hdr = token_for("Buying House")
    assert client.post("/api/v1/demo/reset", headers=bh_hdr).status_code == 403
    mr_hdr = token_for("Merchandiser")
    assert client.post("/api/v1/demo/reset", headers=mr_hdr).status_code == 403

    # Authenticated Factory MD demo reset restores PO #409 deficit to 1400 kg from scenario.json
    md_hdr = token_for("Factory MD")
    reset_resp = client.post("/api/v1/demo/reset", headers=md_hdr)
    assert reset_resp.status_code == 200
    body = reset_resp.json()
    assert body["status"] == "reset"
    assert body["scenario_version"] == SCENARIO["scenario_version"]
    assert body["po_409_deficit_kg"] == 1400

    dash = client.get("/api/v1/dashboard", headers=mr_hdr).json()
    assert dash["yarn_deficit_kg"] == 1400


def _md_reset():
    client.post("/api/v1/demo/reset", headers=token_for("Factory MD"))


def test_b1_file_upload_no_sample_defaults_and_validation():
    mr_hdr = token_for("Merchandiser")
    _md_reset()

    # Build a minimal valid PNG in memory
    img = Image.new("RGB", (64, 64), color=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    # Upload with NO manual text fields -> must NOT inject 1200/3.20/3840 sample defaults
    upl = client.post(
        "/api/v1/ocr/challans",
        files={"file": ("challan.png", png_bytes, "image/png")},
        data={"po_ref": "PO #409", "unit": "kg"},
        headers=mr_hdr,
    )
    assert upl.status_code == 200
    u = upl.json()
    assert u["id"].startswith("ch-")
    assert u["needs_review"] is True
    assert u["math_gate_passed"] is False
    assert u["extracted_qty"] == 0.0
    assert u["extracted_total_usd"] == 0.0

    # Pending row exists in DB
    with scoped_session(settings.demo_factory_id) as db:
        row = db.query(ChallanUpload).filter(ChallanUpload.id == u["id"]).first()
        assert row is not None
        assert row.status == "pending_review"

    # Attempting to commit empty/zero upload fails with 422
    assert client.post(f"/api/v1/ocr/challans/{u['id']}/commit", headers=mr_hdr).status_code == 422

    # Unknown PO -> 404
    bad_po = client.post(
        "/api/v1/ocr/challans/extract",
        json={
            "challan_no": "CH-BAD-PO",
            "po_number": "PO #999-MISSING",
            "raw_qty": "100",
            "raw_unit_price": "3.20",
            "raw_total": "320.00",
        },
        headers=mr_hdr,
    )
    assert bad_po.status_code == 404

    # Unsupported unit -> 422
    bad_unit = client.post(
        "/api/v1/ocr/challans/extract",
        json={
            "challan_no": "CH-BAD-UNIT",
            "po_number": "PO #409",
            "unit": "tons",
            "raw_qty": "100",
            "raw_unit_price": "3.20",
            "raw_total": "320.00",
        },
        headers=mr_hdr,
    )
    assert bad_unit.status_code == 422


def test_b1_commit_persists_full_payload_and_audit_hash_64():
    mr_hdr = token_for("Merchandiser")
    _md_reset()

    ext = client.post(
        "/api/v1/ocr/challans/extract",
        json={
            "challan_no": "CH-B1-PERSIST",
            "po_number": "PO #409",
            "raw_qty": "১২০০",
            "raw_unit_price": "৩.২০",
            "raw_total": "৪,০০০.০০",
        },
        headers=mr_hdr,
    ).json()
    cid = ext["id"]

    # 422 leaves BomItem completely untouched (on_hand still 1400)
    assert client.post(f"/api/v1/ocr/challans/{cid}/commit", headers=mr_hdr).status_code == 422
    with scoped_session(settings.demo_factory_id) as db:
        yarn = db.query(BomItem).filter(BomItem.po_number == "PO #409", BomItem.is_yarn == True).first()  # noqa: E712
        assert yarn.on_hand == 1400

    # Valid commit returns full payload & 64-char SHA-256 audit hash
    ok = client.post(
        f"/api/v1/ocr/challans/{cid}/commit",
        json={"qty": 1200, "unit_price_usd": 3.20, "total_usd": 3840.00},
        headers=mr_hdr,
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["challan_id"] == cid
    assert body["required_kg"] == 2200
    assert body["on_hand_kg"] == 2600
    assert body["free_kg"] == 2000
    assert body["new_deficit_kg"] == 200
    assert body["bom_readiness_pct"] == 91
    assert len(body["audit_hash"]) == 64

    # Persisted across fresh DB session and visible on dashboard
    with scoped_session(settings.demo_factory_id) as db:
        yarn = db.query(BomItem).filter(BomItem.po_number == "PO #409", BomItem.is_yarn == True).first()  # noqa: E712
        assert yarn.on_hand == 2600
    assert client.get("/api/v1/dashboard", headers=mr_hdr).json()["yarn_deficit_kg"] == 200


def test_b1_concurrent_double_commit_creates_single_ledger_event():
    mr_hdr = token_for("Merchandiser")
    _md_reset()

    ext = client.post(
        "/api/v1/ocr/challans/extract",
        json={
            "challan_no": "CH-B1-RACE",
            "po_number": "PO #409",
            "raw_qty": "500",
            "raw_unit_price": "3.20",
            "raw_total": "1600.00",
        },
        headers=mr_hdr,
    ).json()
    cid = ext["id"]

    barrier = threading.Barrier(2)

    def _attempt_commit():
        barrier.wait(timeout=5)
        r = client.post(
            f"/api/v1/ocr/challans/{cid}/commit",
            json={"qty": 500, "unit_price_usd": 3.20, "total_usd": 1600.00},
            headers=mr_hdr,
        )
        return r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt_commit)
        f2 = pool.submit(_attempt_commit)
        codes = sorted([f1.result(), f2.result()])

    assert codes == [200, 409]

    with scoped_session(settings.demo_factory_id) as db:
        events = db.query(StockLedgerEvent).filter(StockLedgerEvent.challan_id == cid).all()
        assert len(events) == 1
        yarn = db.query(BomItem).filter(BomItem.po_number == "PO #409", BomItem.is_yarn == True).first()  # noqa: E712
        assert yarn.on_hand == 1900  # 1400 + 500 once, never double-credited


def test_b2_saved_switch_reallocation_and_stale_inventory():
    mr_hdr = token_for("Merchandiser")
    _md_reset()

    # NO_SHORTAGE and NOT_ECONOMICAL verdicts
    no_short = client.post("/api/v1/switch/simulate", json={"deficit_kg": 0}, headers=mr_hdr).json()
    assert no_short["verdict"] == "NO_SHORTAGE"
    assert no_short["feasible"] is False

    not_econ = client.post(
        "/api/v1/switch/simulate",
        json={"deficit_kg": 1400, "air_freight_usd": 1000, "mill_premium_usd": 1850, "ud_fee_usd": 350},
        headers=mr_hdr,
    ).json()
    assert not_econ["verdict"] == "NOT_ECONOMICAL"
    assert not_econ["feasible"] is False

    # Blocked UD=8 cannot be saved (422)
    blk_save = client.post(
        "/api/v1/switch/decisions",
        json={"po_number": "PO #409", "ud_days": 8, "days_to_cutoff": 9, "deficit_kg": 1400, "moq_kg": 1500},
        headers=mr_hdr,
    )
    assert blk_save.status_code == 422

    # Feasible switch saved -> deadstock_kg=100, inventory_revision=1400
    saved = client.post(
        "/api/v1/switch/decisions",
        json={"po_number": "PO #409", "ud_days": 2, "days_to_cutoff": 9, "deficit_kg": 1400, "moq_kg": 1500},
        headers=mr_hdr,
    )
    assert saved.status_code == 200
    dec = saved.json()
    assert dec["inventory_revision"] == 1400
    assert dec["deadstock_kg"] == 100
    assert dec["co2e_avoided_exact_tonnes"] == 11.025

    # Reallocate > remaining surplus (150 > 100) fails with 422
    over = client.post(
        "/api/v1/switch/reallocate",
        json={"decision_id": dec["id"], "target_po_number": "PO #412", "kg": 150},
        headers=mr_hdr,
    )
    assert over.status_code == 422

    # Reallocate 100 kg onto PO #412 succeeds and updates real readiness
    ok_re = client.post(
        "/api/v1/switch/reallocate",
        json={"decision_id": dec["id"], "target_po_number": "PO #412", "kg": 100},
        headers=mr_hdr,
    )
    assert ok_re.status_code == 200
    assert ok_re.json()["reallocated_kg"] == 100
    assert ok_re.json()["remaining_surplus_kg"] == 0

    # Generate drafts from decision, then commit a receipt to change on_hand -> approving stale draft returns 409 stale_inventory
    drafts_resp = client.post(f"/api/v1/switch/decisions/{dec['id']}/drafts", headers=mr_hdr)
    assert drafts_resp.status_code == 200
    po_draft_id = next(d["id"] for d in drafts_resp.json()["drafts"] if d["category"] == "Supplier PO")

    ext = client.post(
        "/api/v1/ocr/challans/extract",
        json={"challan_no": "CH-STALE-1", "po_number": "PO #409", "raw_qty": "200", "raw_unit_price": "3.20", "raw_total": "640.00"},
        headers=mr_hdr,
    ).json()
    assert client.post(f"/api/v1/ocr/challans/{ext['id']}/commit", headers=mr_hdr).status_code == 200

    md_hdr = token_for("Factory MD")
    stale_decide = client.post(f"/api/v1/approvals/{po_draft_id}/decide", json={"status": "Approved", "version": 1}, headers=md_hdr)
    assert stale_decide.status_code == 409
    assert stale_decide.json()["detail"]["code"] == "stale_inventory"


def test_b3_approvals_crud_patch_and_dynamic_pdf():
    mr_hdr = token_for("Merchandiser")
    md_hdr = token_for("Factory MD")
    _md_reset()

    lst = client.get("/api/v1/approvals", headers=mr_hdr)
    assert lst.status_code == 200
    assert len(lst.json()["approvals"]) >= 3

    # Edit draft subject & body with version=1
    custom_subject = "Amended Mill C PO #409-R — Verified 11.025 tCO2e Estimate"
    patched = client.patch(
        "/api/v1/approvals/apr-po",
        json={"subject": custom_subject, "body": "Approved after MD review of Mill C MOQ lot.", "version": 1},
        headers=md_hdr,
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == 2

    # Stale version=1 patch rejected with 409
    assert client.patch("/api/v1/approvals/apr-po", json={"subject": "Old", "version": 1}, headers=md_hdr).status_code == 409

    # Draft PDF before approval says DRAFT
    draft_pdf = client.get("/api/v1/approvals/apr-po/pdf", headers=md_hdr)
    assert draft_pdf.status_code == 200
    assert draft_pdf.content.startswith(b"%PDF-")

    # Invalid status rejected with 422
    assert client.post("/api/v1/approvals/apr-po/decide", json={"status": "BogusStatus", "version": 2}, headers=md_hdr).status_code == 422

    # Merchandiser submits for MD (v2 -> v3), Factory MD approves (v3 -> v4)
    assert client.post("/api/v1/approvals/apr-po/decide", json={"status": "Submitted for MD", "version": 2}, headers=mr_hdr).status_code == 200
    approved = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 3}, headers=md_hdr)
    assert approved.status_code == 200
    audit_hash = approved.json()["audit_hash"]
    assert len(audit_hash) == 64

    # Locked draft cannot be edited (409)
    assert client.patch("/api/v1/approvals/apr-po", json={"subject": "Tamper", "version": 2}, headers=md_hdr).status_code == 409

    # Final PDF contains the edited subject, 11.025 estimate, and full 64-char SHA-256 hash
    final_pdf = client.get("/api/v1/approvals/apr-po/pdf", headers=md_hdr)
    assert final_pdf.status_code == 200
    import pymupdf
    doc = pymupdf.open(stream=final_pdf.content, filetype="pdf")
    pdf_text = "\n".join(page.get_text() for page in doc)
    assert custom_subject[:50] in pdf_text
    assert audit_hash in pdf_text
    assert "11.025" in pdf_text
    assert "APPROVED" in pdf_text


def test_b4_ocr_review_gate_and_pdf_rasterization():
    mr_hdr = token_for("Merchandiser")
    _md_reset()

    # Corrupted PDF upload returns 400
    bad_pdf = client.post(
        "/api/v1/ocr/challans",
        files={"file": ("broken.pdf", b"%PDF-1.4\n%fake", "application/pdf")},
        data={"po_ref": "PO #409", "unit": "kg"},
        headers=mr_hdr,
    )
    assert bad_pdf.status_code == 400

    # Valid PDF challan is rasterized via PyMuPDF and accepted (200)
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((30, 50), "Qty 1200\nRate 3.20\nTotal 3840.00")
    valid_pdf_bytes = doc.tobytes()
    doc.close()

    good_pdf = client.post(
        "/api/v1/ocr/challans",
        files={"file": ("challan.pdf", valid_pdf_bytes, "application/pdf")},
        data={"po_ref": "PO #409", "unit": "kg"},
        headers=mr_hdr,
    )
    assert good_pdf.status_code == 200
    assert good_pdf.json()["id"].startswith("ch-")

    # Upload checked-in PNG fixture -> needs_review, PATCH review clears it, commit succeeds
    fixture_png = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "fixtures", "challans", "challan_po409_passing.png")
    )
    with open(fixture_png, "rb") as fp:
        upl = client.post(
            "/api/v1/ocr/challans",
            files={"file": ("challan_po409_passing.png", fp.read(), "image/png")},
            data={"po_ref": "PO #409", "unit": "kg"},
            headers=mr_hdr,
        )
    assert upl.status_code == 200
    cid = upl.json()["id"]

    # Human PATCH review sets reviewed_by and valid numbers -> commit succeeds
    rev = client.patch(
        f"/api/v1/ocr/challans/{cid}",
        json={"qty": 1200, "unit_price_usd": 3.20, "total_usd": 3840.00},
        headers=mr_hdr,
    )
    assert rev.status_code == 200
    assert rev.json()["needs_review"] is False
    assert rev.json()["reviewed_by"] is not None

    c_ok = client.post(f"/api/v1/ocr/challans/{cid}/commit", headers=mr_hdr)
    assert c_ok.status_code == 200
    assert c_ok.json()["new_deficit_kg"] == 200


def test_b5_offline_model_zero_fit_and_copilot_intent_order(monkeypatch):
    mr_hdr = token_for("Merchandiser")

    # Monkeypatch XGBClassifier.fit to fail if called during GET /suppliers
    def _forbid_fit(*args, **kwargs):
        raise AssertionError("XGBClassifier.fit() must NEVER be called during GET /api/v1/suppliers")

    monkeypatch.setattr(XGBClassifier, "fit", _forbid_fit)

    r1 = client.get("/api/v1/suppliers", headers=mr_hdr)
    r2 = client.get("/api/v1/suppliers", headers=mr_hdr)
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["data_source"] == "synthetic_demo_history"
    assert r1.json()["suppliers"] == r2.json()["suppliers"]

    # Copilot: question mentioning BOTH "PO #409" and "penalty" routes to penalty template & §7.2
    cop = client.post(
        "/api/v1/copilot/query",
        json={"query": "What penalty applies if we miss PO #409?"},
        headers=mr_hdr,
    )
    assert cop.status_code == 200
    assert cop.json()["sql"]["template_name"] == "po_cutoff_penalty_exposure"
    assert cop.json()["rag"] is not None
    assert cop.json()["rag"]["clause_id"].startswith("§7.2")


def test_b6_cross_factory_token_isolation():
    # Mint a test-only token for the competitor factory (Narayanganj) without exposing factory choice on /demo-switch
    other_ctx = AuthContext(user_id="test-other-mr", factory_id=OTHER_FID, role="Merchandiser")
    other_hdr = {"Authorization": f"Bearer {create_access_token(other_ctx)}"}
    gazipur_hdr = token_for("Merchandiser")

    # Gazipur never sees PO #999
    g_pos = client.get("/api/v1/pos", headers=gazipur_hdr).json()
    assert all(p["po_number"] != "PO #999" for p in g_pos)

    # Competitor factory sees ONLY PO #999 and NEVER sees Gazipur PO #409
    o_pos = client.get("/api/v1/pos", headers=other_hdr).json()
    assert [p["po_number"] for p in o_pos] == ["PO #999"]


def test_b7_multi_po_creation_csv_import_and_copilot():
    mr_hdr = token_for("Merchandiser")
    _md_reset()

    # 1. Create a new PO dynamically
    created = client.post(
        "/api/v1/pos",
        json={
            "po_number": "PO #520",
            "buyer_code": "Buyer-EU-07",
            "supplier_name": "Mill C (Savartex Reserve)",
            "style": "5,000 Organic Tees",
            "qty": 5000,
            "days_to_cutoff": 10,
            "on_hand_kg": 400,
        },
        headers=mr_hdr,
    )
    assert created.status_code == 201
    assert created.json()["po_number"] == "PO #520"
    assert len(created.json()["audit_hash"]) == 64

    # 2. Zero-ERP CSV import with formula-injection neutralization
    csv_payload = (
        "po_number,buyer_code,supplier_name,style,qty,days_to_cutoff,on_hand_kg\n"
        "PO #521,Buyer-UK-03,Mill A,=CMD() Fleece,4000,12,500\n"
    ).encode("utf-8")
    imp = client.post(
        "/api/v1/pos/import-csv",
        files={"file": ("factory_pos.csv", csv_payload, "text/csv")},
        headers=mr_hdr,
    )
    assert imp.status_code == 200
    assert imp.json()["imported_count"] == 1
    assert imp.json()["imported_pos"] == ["PO #521"]

    # 3. Multi-PO Copilot answers about PO #520 and portfolio summary (not hardcoded to PO #409)
    c520 = client.post("/api/v1/copilot/query", json={"query": "What is the yarn deficit for PO #520?"}, headers=mr_hdr)
    assert c520.status_code == 200
    assert "PO #520" in c520.json()["summary"]

    c_all = client.post("/api/v1/copilot/query", json={"query": "Show all POs portfolio risk summary"}, headers=mr_hdr)
    assert c_all.status_code == 200
    assert c_all.json()["sql"]["template_name"] == "portfolio_po_risk_summary"
    assert len(c_all.json()["sql"]["rows"]) >= 6

    # 4. Honest synthetic demo flag: sufficient is False while trained on synthetic cohort
    sups = client.get("/api/v1/suppliers", headers=mr_hdr).json()
    assert sups["metrics"]["sufficient"] is False
    assert sups["synthetic_demo_cohort"] is True
    assert sups["metrics"]["total_rows"] >= 300
    assert all(f["weightPct"] > 0 for f in sups["feature_importance"])
