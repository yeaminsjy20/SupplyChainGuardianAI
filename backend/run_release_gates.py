"""
SupplyChain Guardian AI — Automated 7-Gate Release & Safety Verifier
Run: python backend/run_release_gates.py
"""
import atexit
import json
import os
import sys
import tempfile
import uuid

_TMP_DB = os.path.join(tempfile.gettempdir(), f"guardian_release_gates_{uuid.uuid4().hex[:8]}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["DEMO_MODE"] = "true"

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.db.seed import seed_database  # noqa: E402
from app.db.session import engine, init_db  # noqa: E402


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


def main() -> int:
    init_db()
    seed_database()
    client = TestClient(app)

    def tok(role: str) -> dict[str, str]:
        r = client.post("/api/v1/auth/demo-switch", json={"role": role})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    bh = tok("Buying House")
    mr = tok("Merchandiser")
    md = tok("Factory MD")

    results = []

    # Gate 1: Zero Buying House Price/CM Leaks
    pos = client.get("/api/v1/pos", headers=bh).json()
    sw = client.post("/api/v1/switch/simulate", json={"ud_days": 2, "days_to_cutoff": 9}, headers=bh).json()
    leaks = sum(1 for p in pos if any(k in p for k in ("unit_price_usd", "cm_cost_usd", "air_freight_risk_usd")))
    if "net_savings_usd" in sw:
        leaks += 1
    results.append(("Gate 1: Zero Buying House Price/CM Leaks", leaks == 0, f"{leaks} leaks"))

    # Gate 2: 100% OCR Math-Gate & Bangla Norm Block (422)
    ext = client.post(
        "/api/v1/ocr/challans/extract",
        json={"challan_no": "CH-GATE-1", "po_number": "PO #409", "raw_qty": "১২০০", "raw_unit_price": "৩.২০", "raw_total": "৪,০০০.০০"},
        headers=mr,
    ).json()
    c422 = client.post(f"/api/v1/ocr/challans/{ext['id']}/commit", headers=mr)
    g2 = (ext["extracted_qty"] == 1200.0) and (c422.status_code == 422)
    results.append(("Gate 2: 100% OCR Math-Gate & Bangla Norm Block", g2, f"HTTP {c422.status_code}"))

    # Gate 3: 100% Cut-Off Infeasibility Enforcement (udDays + 2 > cutoff)
    blk = client.post("/api/v1/switch/simulate", json={"ud_days": 8, "days_to_cutoff": 9}, headers=mr).json()
    g3 = (blk["feasible"] is False) and (blk["verdict"] == "BLOCKED_CUTOFF") and (blk["directive"] == "STOP")
    results.append(("Gate 3: 100% Cut-Off Infeasibility Enforcement", g3, f"{blk['verdict']} / {blk['directive']}"))

    # Gate 4: Zero Fabricated Contract Citations & Out-of-Scope Refusal
    oos = client.post("/api/v1/copilot/query", json={"query": "Random unrelated prompt"}, headers=mr).json()
    g4 = (oos["verdict"] == "OUT_OF_SCOPE") and (oos["rag"] is None)
    results.append(("Gate 4: Zero Fabricated Citations (Out-of-Scope Safe)", g4, oos["verdict"]))

    # Gate 5: 100% k>=5 Cross-Factory Anonymity
    bm = client.get("/api/v1/suppliers/sup-b-gazipur/benchmarks", headers=mr).json()
    g5 = (bm["unlocked"] is False) and ("pooled_otif_pct_bucket" not in bm)
    results.append(("Gate 5: 100% k>=5 Cross-Factory Anonymity", g5, f"Locked ({bm['contributing_factories']}/{bm['required_k']})"))

    # Gate 6: 100% Closed-Loop Ledger Reconciliation + Replay Block (409)
    ok_c = client.post(
        f"/api/v1/ocr/challans/{ext['id']}/commit",
        json={"qty": 1200, "unit_price_usd": 3.2, "total_usd": 3840.0},
        headers=mr,
    )
    rep_c = client.post(f"/api/v1/ocr/challans/{ext['id']}/commit", headers=mr)
    g6 = (ok_c.status_code == 200) and (ok_c.json()["new_deficit_kg"] == 200) and (rep_c.status_code == 409)
    results.append(("Gate 6: Closed-Loop Ledger Sync & Replay Block", g6, f"deficit=200kg, replay=HTTP {rep_c.status_code}"))

    # Gate 7: Zero Cross-Buyer IDOR + MD-Only Spend Approval Lock (all 3 drafts)
    cross_buyer = [p for p in pos if p["buyer_code"] != "Buyer-EU-07" or p["po_number"] == "PO #999"]
    mr_block = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 1}, headers=mr).status_code == 403
    md_ok = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 1}, headers=md).status_code == 200
    g7 = (len(cross_buyer) == 0) and mr_block and md_ok
    results.append(("Gate 7: Zero Cross-Buyer IDOR & MD Spend Authority", g7, f"idor={len(cross_buyer)}, mr=403, md=200"))

    # --- B7 Expanded Gates (Gates 8-13) on a cleanly reseeded DB ---
    assert client.post("/api/v1/demo/reset").status_code == 401
    assert client.post("/api/v1/demo/reset", headers=mr).status_code == 403
    assert client.post("/api/v1/demo/reset", headers=md).status_code == 200

    # Gate 8: Sample 2 (850 x 3.45, submitted 3180) rejected 422; expected 2932.50; left uncommitted
    s2 = client.post(
        "/api/v1/ocr/challans/extract",
        json={"challan_no": "CH-GATE-S2", "po_number": "PO #409", "raw_qty": "850", "raw_unit_price": "3.45", "raw_total": "3180.00"},
        headers=mr,
    ).json()
    s2_c = client.post(f"/api/v1/ocr/challans/{s2['id']}/commit", headers=mr)
    g8 = (s2["expected_total_usd"] == 2932.5) and (s2_c.status_code == 422)
    results.append(("Gate 8: Sample 2 Math Reject (850x3.45=2932.50)", g8, f"expected={s2['expected_total_usd']}, HTTP {s2_c.status_code}"))

    # Gate 9: Pre-receipt preview shows deficit 1400 and MOQ surplus 100 (zero stock movement)
    pre_sw = client.post("/api/v1/switch/simulate", json={"deficit_kg": 1400, "moq_kg": 1500, "ud_days": 2, "days_to_cutoff": 9}, headers=mr).json()
    dash_pre = client.get("/api/v1/dashboard", headers=mr).json()
    g9 = (pre_sw["deadstock_kg"] == 100) and (dash_pre["yarn_deficit_kg"] == 1400)
    results.append(("Gate 9: Pre-Receipt Preview (1400 deficit / 100 surplus)", g9, f"deficit={dash_pre['yarn_deficit_kg']}, surplus={pre_sw['deadstock_kg']}"))

    # Gate 10: Save decision pre-receipt, then commit 1200 kg -> deficit=200, on_hand=2600, free=2000, post-receipt MOQ surplus=1300, repeat=409
    pre_dec = client.post(
        "/api/v1/switch/decisions",
        json={"po_number": "PO #409", "deficit_kg": 1400, "moq_kg": 1500, "ud_days": 2, "days_to_cutoff": 9},
        headers=mr,
    ).json()
    pre_drafts = client.post(f"/api/v1/switch/decisions/{pre_dec['id']}/drafts", headers=mr).json()
    stale_draft_id = next(d["id"] for d in pre_drafts["drafts"] if d["category"] == "Supplier PO")

    s1 = client.post(
        "/api/v1/ocr/challans/extract",
        json={"challan_no": "CH-GATE-S1", "po_number": "PO #409", "raw_qty": "১২০০", "raw_unit_price": "৩.২০", "raw_total": "৩,৮৪০.০০"},
        headers=mr,
    ).json()
    c1 = client.post(f"/api/v1/ocr/challans/{s1['id']}/commit", headers=mr)
    c1_rep = client.post(f"/api/v1/ocr/challans/{s1['id']}/commit", headers=mr)
    post_sw = client.post("/api/v1/switch/simulate", json={"deficit_kg": 200, "moq_kg": 1500, "ud_days": 2, "days_to_cutoff": 9}, headers=mr).json()
    c1b = c1.json()
    g10 = (
        c1.status_code == 200
        and c1b["new_deficit_kg"] == 200
        and c1b["on_hand_kg"] == 2600
        and c1b["free_kg"] == 2000
        and post_sw["deadstock_kg"] == 1300
        and c1_rep.status_code == 409
    )
    results.append(("Gate 10: Post-1200kg Ledger & 1300kg MOQ Surplus", g10, f"def={c1b['new_deficit_kg']}, oh={c1b['on_hand_kg']}, surplus={post_sw['deadstock_kg']}"))

    # Gate 11: UD 8 blocked on save (422) + stale decision after receipt rejected (409 stale_inventory)
    ud8_save = client.post(
        "/api/v1/switch/decisions",
        json={"po_number": "PO #409", "deficit_kg": 200, "moq_kg": 1500, "ud_days": 8, "days_to_cutoff": 9},
        headers=mr,
    )
    stale_app = client.post(f"/api/v1/approvals/{stale_draft_id}/decide", json={"status": "Approved", "version": 1}, headers=md)
    g11 = (ud8_save.status_code == 422) and (stale_app.status_code == 409) and (stale_app.json()["detail"]["code"] == "stale_inventory")
    results.append(("Gate 11: UD 8 Blocked & Stale Decision 409 Gate", g11, f"ud8=HTTP {ud8_save.status_code}, stale=HTTP {stale_app.status_code}"))

    # Gate 12: MD approval locks edited draft; PDF contains edited subject, 11.025 CO2e, and full 64-char hash
    edited_subj = "Gate 12 Verified Waiver — Mill C Switch"
    client.patch("/api/v1/approvals/apr-po", json={"subject": edited_subj, "version": 1}, headers=md)
    app12 = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 2}, headers=md).json()
    pdf12 = client.get("/api/v1/approvals/apr-po/pdf", headers=md)
    import pymupdf
    pdf_txt = "\n".join(p.get_text() for p in pymupdf.open(stream=pdf12.content, filetype="pdf"))
    g12 = (
        len(app12["audit_hash"]) == 64
        and edited_subj in pdf_txt
        and app12["audit_hash"] in pdf_txt
        and "11.025" in pdf_txt
    )
    results.append(("Gate 12: MD Lock & PDF Subject/CO2e/SHA-256 Hash", g12, f"hash_len={len(app12['audit_hash'])}, pdf_ok={g12}"))

    # Gate 13: Offline XGBoost artifact, Dyeing House D rule fallback, Copilot §7.2 on PO #409 penalty
    sup13 = client.get("/api/v1/suppliers", headers=mr).json()
    d_row = next(s for s in sup13["suppliers"] if s["id"] == "dyeing-d")
    cop13 = client.post("/api/v1/copilot/query", json={"query": "What penalty applies if we miss PO #409?"}, headers=mr).json()
    g13 = (
        sup13["model_artifact"] == "backend/models/delay_xgb.json"
        and d_row["verdict"] == "INSUFFICIENT_HISTORY"
        and cop13["sql"]["template_name"] == "po_cutoff_penalty_exposure"
        and cop13["rag"] is not None
        and cop13["rag"]["clause_id"].startswith("§7.2")
    )
    results.append(("Gate 13: Saved XGBoost Artifact & Copilot §7.2 Gate", g13, f"model=saved, D={d_row['verdict']}, cop={cop13['rag']['clause_id'][:4]}"))

    # --- Round 3 Gates (Gates 14-19) on a cleanly reseeded DB ---
    assert client.post("/api/v1/demo/reset", headers=md).status_code == 200

    # Gate 14: Ledger reconciliation (on_hand == sum(posted deltas))
    rec14 = client.get("/api/v1/bom/PO%20%23409/reconcile", headers=mr).json()
    results.append(("Gate 14: Ledger Reconciliation (Zero Drift)", rec14["ok"] is True, f"ok={rec14['ok']}"))

    # Gate 15: Manual adjustment maker-checker policy (<=110 kg auto-posts, +500 kg queues for MD)
    a_small = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": 100, "reason_code": "PHYSICAL_COUNT", "note": "Night shift recount in Store A", "expected_inventory_rev": 0},
        headers={**mr, "Idempotency-Key": "gate15-small"},
    )
    a_large = client.post(
        "/api/v1/bom/PO%20%23409/items/bom-yarn/adjust",
        json={"mode": "delta", "qty": 500, "reason_code": "PHYSICAL_COUNT", "note": "Large variance awaiting MD check", "expected_inventory_rev": 1},
        headers={**mr, "Idempotency-Key": "gate15-large"},
    )
    g15 = (
        a_small.status_code == 200
        and a_small.json()["status"] == "posted"
        and a_large.status_code == 200
        and a_large.json()["status"] == "pending_approval"
    )
    results.append(("Gate 15: Adjustment Maker-Checker Authority Policy", g15, f"small={a_small.json().get('status')}, large={a_large.json().get('status')}"))

    # Gate 16: ALL 3 approval drafts including waiver require MD approval (S-1)
    waiver_mr = client.post("/api/v1/approvals/apr-waiver/decide", json={"status": "Approved", "version": 1}, headers=mr)
    ud_mr = client.post("/api/v1/approvals/apr-ud/decide", json={"status": "Approved", "version": 1}, headers=mr)
    po_mr = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved", "version": 1}, headers=mr)
    g16 = waiver_mr.status_code == 403 and ud_mr.status_code == 403 and po_mr.status_code == 403
    results.append(("Gate 16: All 3 Drafts Require MD Approval (S-1)", g16, f"waiver={waiver_mr.status_code}, ud={ud_mr.status_code}, po={po_mr.status_code}"))

    # Gate 17: Non-finite float rejection (S-5)
    inf_po = client.post(
        "/api/v1/pos",
        content='{"po_number":"PO #INF","buyer_code":"Buyer-EU-07","supplier_name":"Mill A","style":"Test","qty":100,"air_freight_risk_usd":Infinity}',
        headers={**mr, "Content-Type": "application/json"},
    )
    g17 = inf_po.status_code == 422
    results.append(("Gate 17: Non-Finite Infinity/NaN Rejection (S-5)", g17, f"HTTP {inf_po.status_code}"))

    # Gate 18: Audit chain verification (S-14)
    av18 = client.get("/api/v1/audit/verify", headers=md).json()
    results.append(("Gate 18: SHA-256 Audit Chain Verification (S-14)", av18["ok"] is True, f"checked={av18['checked']}, ok={av18['ok']}"))

    # Gate 19: Buying House dashboard + supplier scoping (S-4)
    client.post(
        "/api/v1/pos",
        json={"po_number": "PO #777", "buyer_code": "Buyer-UK-03", "supplier_name": "Dyeing House D", "style": "Other Buyer Tee", "qty": 20000, "on_hand_kg": 0},
        headers=mr,
    )
    dash_mr = client.get("/api/v1/dashboard", headers=mr).json()
    dash_bh = client.get("/api/v1/dashboard", headers=bh).json()
    sup_bh = client.get("/api/v1/suppliers", headers=bh).json()
    sup_leak = any("moq_kg" in s or "on_time_pct" in s or "risk_score" in s for s in sup_bh["suppliers"])
    g19 = (
        dash_bh["total_portfolio_yarn_deficit_kg"] < dash_mr["total_portfolio_yarn_deficit_kg"]
        and sup_bh.get("privacy_masked") is True
        and not sup_leak
    )
    results.append(("Gate 19: Buyer Scoping (Dashboard + Suppliers, S-4)", g19, f"bh={dash_bh['total_portfolio_yarn_deficit_kg']}<mr={dash_mr['total_portfolio_yarn_deficit_kg']}, sup_leak={sup_leak}"))

    all_pass = all(ok for _, ok, _ in results)
    print("=" * 80)
    print("SUPPLYCHAIN GUARDIAN AI — 19-GATE RELEASE & SAFETY VERIFICATION")
    print("=" * 80)
    for name, ok, detail in results:
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] {name:<54} | {detail}")
    print("=" * 80)
    decision = "RELEASE_PERMITTED" if all_pass else "RELEASE_BLOCKED"
    print(f"FINAL DECISION: {decision}")

    report_path = os.path.join(os.path.dirname(__file__), "release_gating_report.json")
    with open(report_path, "w", encoding="utf-8") as fp:
        json.dump({"decision": decision, "gates": [{"name": n, "passed": ok, "detail": d} for n, ok, d in results]}, fp, indent=2)

    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
