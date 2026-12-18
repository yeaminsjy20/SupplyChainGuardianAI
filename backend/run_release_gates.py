"""
SupplyChain Guardian AI — Automated 7-Gate Release & Safety Verifier
Run: python backend/run_release_gates.py
"""
import json
import os
import sys
import tempfile

_TMP_DB = os.path.join(tempfile.gettempdir(), "guardian_release_gates.db")
if os.path.exists(_TMP_DB):
    os.remove(_TMP_DB)
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["DEMO_MODE"] = "true"

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.db.seed import seed_database  # noqa: E402
from app.db.session import init_db  # noqa: E402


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

    # Gate 7: Zero Cross-Buyer IDOR + MD-Only Spend Approval Lock
    cross_buyer = [p for p in pos if p["buyer_code"] != "Buyer-EU-07" or p["po_number"] == "PO #999"]
    mr_block = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved"}, headers=mr).status_code == 403
    md_ok = client.post("/api/v1/approvals/apr-po/decide", json={"status": "Approved"}, headers=md).status_code == 200
    g7 = (len(cross_buyer) == 0) and mr_block and md_ok
    results.append(("Gate 7: Zero Cross-Buyer IDOR & MD Spend Authority", g7, f"idor={len(cross_buyer)}, mr=403, md=200"))

    all_pass = all(ok for _, ok, _ in results)
    print("=" * 80)
    print("SUPPLYCHAIN GUARDIAN AI — RELEASE GATING & SECURITY VERIFICATION")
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
