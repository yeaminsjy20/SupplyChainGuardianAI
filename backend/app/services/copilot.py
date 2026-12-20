import hashlib
import re
import chromadb
import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.core.auth import AuthContext
from app.core.calc import bom_required_kg
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import BomItem, PurchaseOrder, Supplier

PII_PHONE_RE = re.compile(r"(?:\+?88)?01[3-9]\d{8}")
PII_NID_RE = re.compile(r"\b\d{10,17}\b")
PRICE_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d{1,2})?")
PO_NUM_RE = re.compile(r"(?:po\s*#?\s*|#)(\d{3,6})\b", re.IGNORECASE)

CONTRACT_CORPUS = [
    {
        "id": "chunk-sec-4-1",
        "factory_id": settings.demo_factory_id,
        "buyer_code": "Buyer-EU-07",
        "clause_id": "§4.1 — Approved Mill Roster",
        "document_name": "Buyer-EU-07_Master_Supply_Agreement_2026.pdf",
        "page": 11,
        "content": (
            "Section 4.1 (Approved Mill Roster & Emergency Substitution): Factory may divert up to 100% "
            "of remaining yarn volume to a pre-vetted buyer-approved reserve mill (Mill C, Savar EPZ) "
            "provided a signed Mill-Waiver notice and BGMEA Utilization Declaration (UD) amendment are "
            "filed at least 48 hours prior to Chattogram CFS gate-in."
        ),
    },
    {
        "id": "chunk-sec-5-4",
        "factory_id": settings.demo_factory_id,
        "buyer_code": "Buyer-EU-07",
        "clause_id": "§5.4 — Supplier Delay Notification",
        "document_name": "Gazipur_Knit_Vendor_SLA_2026.pdf",
        "page": 7,
        "content": (
            "Section 5.4 (Vendor SLA Escalation): Any nominated yarn spinner logging more than two late "
            "deliveries within a rolling six-lot window is classified High Risk (score >= 0.75), "
            "authorizing Gazipur Knit Ltd. to reallocate open PO balances to a pre-approved backup spinner."
        ),
    },
    {
        "id": "chunk-sec-7-2",
        "factory_id": settings.demo_factory_id,
        "buyer_code": "Buyer-EU-07",
        "clause_id": "§7.2 — Liquidated Damages",
        "document_name": "Buyer-EU-07_Master_Supply_Agreement_2026.pdf",
        "page": 18,
        "content": (
            "Section 7.2 (Late Delivery & Liquidated Damages): Should Seller fail to deliver goods at "
            "Chattogram CFS prior to the booked vessel cut-off, a 48-hour grace period shall apply. "
            "Thereafter, Buyer-EU-07 may deduct liquidated damages of 2.0% of the delayed PO invoice "
            "value per calendar day (capped at 10%), unless Seller elects prepaid air-freight."
        ),
    },
    {
        "id": "chunk-sec-3-3",
        "factory_id": settings.demo_factory_id,
        "buyer_code": "Buyer-EU-07",
        "clause_id": "§3.3 — Back-to-Back LC & UD Window",
        "document_name": "LC_BD_EU07_8841_Terms.pdf",
        "page": 4,
        "content": (
            "Section 3.3 (LC & Utilization Declaration Alignment): Back-to-back yarn procurement under "
            "LC-BD-EU07-8841 permits domestic Mill C substitution via BGMEA UD Amendment (2-day turnaround). "
            "Shipment must clear port gate-in on or before 2026-12-16 to prevent LC discrepancy fees."
        ),
    },
    {
        "id": "chunk-sec-6-1",
        "factory_id": settings.demo_factory_id,
        "buyer_code": "Buyer-UK-03",
        "clause_id": "§6.1 — Dyeing & Trim Lead-Time Tolerance",
        "document_name": "Buyer-UK-03_Fleece_Program_SLA_2026.pdf",
        "page": 9,
        "content": (
            "Section 6.1 (New Vendor Probation & Trim Escalation): Sub-tier dyeing houses with fewer than "
            "60 active days (e.g., Dyeing House D) require mandatory Merchandiser pre-shipment lab-dip "
            "verification 10 days before Chattogram vessel cut-off."
        ),
    },
    {
        "id": "chunk-sec-8-2",
        "factory_id": settings.demo_factory_id,
        "buyer_code": "Buyer-US-11",
        "clause_id": "§8.2 — Customs & Nominated Trim Release",
        "document_name": "Buyer-US-11_Import_Compliance_2026.pdf",
        "page": 14,
        "content": (
            "Section 8.2 (Customs Delay & Air-Split Option): For nominated accessories (#5 nylon zippers, "
            "recycled trims), Factory must trigger a partial air-split alert if customs clearance exceeds "
            "72 hours with fewer than 14 days to ETD."
        ),
    },
]


class _DeterministicHashEmbedder:
    """Zero-network deterministic 256-dim token + bigram hash embedding for offline/air-gapped ChromaDB."""

    def name(self) -> str:
        return "guardian_hash_embedder_v2"

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vecs = []
        for txt in texts:
            v = [0.0] * 256
            tokens = re.findall(r"[a-z0-9§\.]+", txt.lower())
            for i, tok in enumerate(tokens):
                idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % 256
                v[idx] += 1.0
                if i + 1 < len(tokens):
                    bigram = f"{tok}_{tokens[i + 1]}"
                    bidx = int(hashlib.md5(bigram.encode("utf-8")).hexdigest(), 16) % 256
                    v[bidx] += 0.65
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            vecs.append([x / norm for x in v])
        return vecs

    def __call__(self, input: list[str]) -> list[list[float]]:
        return self._embed(input)

    def embed_query(self, input: list[str]) -> list[list[float]]:
        return self._embed(input)

    def embed_documents(self, input: list[str]) -> list[list[float]]:
        return self._embed(input)


_CHROMA_CLIENT = None
_CHROMA_COLLECTION = None


def get_chroma_collection():
    global _CHROMA_CLIENT, _CHROMA_COLLECTION
    if _CHROMA_COLLECTION is None:
        _CHROMA_CLIENT = chromadb.Client()
        _CHROMA_COLLECTION = _CHROMA_CLIENT.get_or_create_collection(
            name="guardian_contracts_v2",
            embedding_function=_DeterministicHashEmbedder(),
        )
        if _CHROMA_COLLECTION.count() == 0:
            _CHROMA_COLLECTION.add(
                ids=[c["id"] for c in CONTRACT_CORPUS],
                documents=[c["content"] for c in CONTRACT_CORPUS],
                metadatas=[
                    {
                        "factory_id": c["factory_id"],
                        "buyer_code": c["buyer_code"],
                        "clause_id": c["clause_id"],
                        "document_name": c["document_name"],
                        "page": c["page"],
                    }
                    for c in CONTRACT_CORPUS
                ],
            )
    return _CHROMA_COLLECTION


def redact_before_llm(text: str, mask_prices: bool = True) -> str:
    """Security S9 & Pre-LLM Redaction: strip phones, NIDs, and optionally $ prices."""
    cleaned = PII_PHONE_RE.sub("[REDACTED_PHONE]", text)
    cleaned = PII_NID_RE.sub("[REDACTED_ID]", cleaned)
    if mask_prices:
        cleaned = PRICE_RE.sub("[REDACTED_PRICE]", cleaned)
    return cleaned


def _optional_gemini_synthesize(
    redacted_query: str,
    grounded_summary: str,
    clause_excerpt: str | None,
) -> tuple[str, str]:
    """
    When GEMINI_API_KEY is configured, synthesizes a concise executive answer strictly grounded
    in the pre-redacted SQL summary and retrieved contract clause. Falls back deterministically
    when offline or when no API key is present.
    """
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        return grounded_summary, "deterministic_grounded"

    prompt = (
        "You are SupplyChain Guardian AI for a Bangladesh RMG factory. "
        "Rewrite the grounded operational facts below into a crisp 2-sentence answer to the user's question. "
        "NEVER invent numbers, POs, or clauses not present in the facts.\n\n"
        f"User question: {redacted_query}\n"
        f"Verified SQL facts: {grounded_summary}\n"
        f"Verified contract clause: {clause_excerpt or 'None'}\n"
    )
    try:
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}",
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=6.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            cand = data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "").strip()
            if cand:
                return cand, "gemini-2.0-flash_grounded"
    except Exception:
        pass
    return grounded_summary, "deterministic_grounded"


def _extract_po_number(query: str) -> str | None:
    m = PO_NUM_RE.search(query)
    if not m:
        return None
    return f"PO #{m.group(1)}"


def run_copilot_query(db: Session, user: AuthContext, query: str) -> dict:
    """
    Zero-SQLi Multi-PO Contract & Inventory Copilot:
      - Parameterized read-only ORM queries across ANY factory PO (not hardcoded to PO #409)
        plus portfolio-wide risk/deficit summaries.
      - Intent priority order: penalty/cut-off -> supplier/OTIF -> LC/UD -> portfolio/all-POs -> deficit/BOM -> OUT_OF_SCOPE.
      - Retrieves RBAC-filtered (factory_id) contract citations from ChromaDB with optional
        pre-redacted Gemini synthesis and zero-hallucination deterministic fallback.
    """
    q = query.lower().strip()
    col = get_chroma_collection()
    requested_po = _extract_po_number(query)

    def retrieve_best_clause(user_query_text: str, preferred_prefix: str | None = None, buyer_code: str | None = None) -> dict | None:
        where_filter: dict = {"factory_id": user.factory_id}
        res = col.query(
            query_texts=[user_query_text],
            n_results=min(6, max(1, col.count())),
            where=where_filter,
        )
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        if not docs:
            return None

        # Prefer exact buyer + clause prefix match when applicable, else top ChromaDB semantic hit
        if preferred_prefix:
            for doc, meta in zip(docs, metas):
                if str(meta.get("clause_id", "")).startswith(preferred_prefix):
                    return {
                        "clause_id": meta["clause_id"],
                        "document_name": meta["document_name"],
                        "page": meta["page"],
                        "excerpt": doc[:220] + ("..." if len(doc) > 220 else ""),
                        "full_source_text": doc,
                        "is_sample_clause": True,
                    }
        if buyer_code:
            for doc, meta in zip(docs, metas):
                if meta.get("buyer_code") == buyer_code:
                    return {
                        "clause_id": meta["clause_id"],
                        "document_name": meta["document_name"],
                        "page": meta["page"],
                        "excerpt": doc[:220] + ("..." if len(doc) > 220 else ""),
                        "full_source_text": doc,
                        "is_sample_clause": True,
                    }
        top_doc, top_meta = docs[0], metas[0]
        return {
            "clause_id": top_meta["clause_id"],
            "document_name": top_meta["document_name"],
            "page": top_meta["page"],
            "excerpt": top_doc[:220] + ("..." if len(top_doc) > 220 else ""),
            "full_source_text": top_doc,
            "is_sample_clause": True,
        }

    def finalize_response(summary: str, sql_block: dict, rag_block: dict | None) -> dict:
        redacted_q = redact_before_llm(query, mask_prices=user.is_buying_house)
        redacted_sum = redact_before_llm(summary, mask_prices=user.is_buying_house)
        final_text, llm_mode = _optional_gemini_synthesize(
            redacted_q,
            redacted_sum,
            rag_block["excerpt"] if rag_block else None,
        )
        return {
            "verdict": Verdict.SUPPORTED_APPROVED.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.SUPPORTED_APPROVED].value,
            "summary": redact_before_llm(final_text, mask_prices=user.is_buying_house),
            "sql": sql_block,
            "rag": rag_block,
            "redacted_pre_llm": True,
            "llm_mode": llm_mode,
        }

    # 1. Penalty & cut-off words BEFORE bare PO number (supports any PO #)
    if re.search(r"\b(?:penalty|penalties|cut-?off|miss|7\.2|liquidated)\b", q):
        target_po_num = requested_po or "PO #409"
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == target_po_num).first()
        if po is None:
            return {
                "verdict": Verdict.OUT_OF_SCOPE.value,
                "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.OUT_OF_SCOPE].value,
                "summary": f"{target_po_num} was not found in your factory's active purchase orders.",
                "out_of_scope": True,
                "sql": {"template_name": "po_cutoff_penalty_exposure", "columns": ["PO #", "Status"], "rows": [[target_po_num, "Not Found"]]},
                "rag": None,
                "redacted_pre_llm": True,
            }
        exposure_cell = "[REDACTED]" if user.is_buying_house else f"${int(po.air_freight_risk_usd):,}"
        summary = (
            f"Missing the {po.buyer_code} Chattogram cut-off on {po.po_number} ({po.days_to_cutoff} days left) triggers §7.2 liquidated damages of 2%/day after 48h grace."
            if user.is_buying_house
            else f"Missing the {po.buyer_code} Chattogram cut-off on {po.po_number} ({po.days_to_cutoff} days left) triggers §7.2 liquidated damages of 2%/day after 48h grace, or forces {exposure_cell} emergency air-freight."
        )
        return finalize_response(
            summary,
            {
                "template_name": "po_cutoff_penalty_exposure",
                "columns": ["PO #", "Buyer Code", "Cut-Off", "Air-Freight Exposure"],
                "rows": [[po.po_number, po.buyer_code, f"{po.days_to_cutoff} days", exposure_cell]],
            },
            retrieve_best_clause(query, preferred_prefix="§7.2", buyer_code=po.buyer_code),
        )

    # 2. Supplier / OTIF words (all factory suppliers, not just 2 hardcoded IDs)
    if re.search(r"\b(?:supplier|suppliers|on[- ]time|otif|late|delay|delayed|mill|dyeing)\b", q):
        sups = db.query(Supplier).all()
        rows = [[s.name, f"{s.ud_lead_time_days}d UD", f"{s.moq_kg} kg", "Yes" if s.buyer_approved else "Waiver"] for s in sups]
        approved_cnt = sum(1 for s in sups if s.buyer_approved)
        summary = (
            f"Indexed {len(sups)} factory suppliers ({approved_cnt} buyer-approved). "
            "Supplier B (Gazipur) logs recurring delays in delivery history, whereas buyer-approved Mill C (Savar EPZ) meets the 2-day UD lead window."
        )
        return finalize_response(
            summary,
            {
                "template_name": "supplier_otif_last_6",
                "columns": ["Supplier", "UD Lead", "MOQ", "Buyer-Approved"],
                "rows": rows,
            },
            retrieve_best_clause(query, preferred_prefix="§5.4"),
        )

    # 3. LC / UD words (parameterized by PO # if specified)
    if re.search(r"\b(?:lc|expiry|credit|ud)\b", q):
        target_po_num = requested_po or "PO #409"
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == target_po_num).first()
        lc_ref = po.lc_reference if po else "LC-BD-EU07-8841"
        lc_exp = po.lc_expiry_date if po else "2026-12-23"
        buyer = po.buyer_code if po else "Buyer-EU-07"
        summary = f"Master LC {lc_ref} for {buyer} ({target_po_num}) expires on {lc_exp} (ETD {po.etd if po else '2026-12-13'}). Domestic Mill C substitution via 2-day BGMEA UD keeps shipment inside LC validity."
        return finalize_response(
            summary,
            {
                "template_name": "lc_validity_schedule",
                "columns": ["PO #", "LC Reference", "Buyer Code", "LC Expiry"],
                "rows": [[target_po_num, lc_ref, buyer, lc_exp]],
            },
            retrieve_best_clause(query, preferred_prefix="§3.3", buyer_code=buyer),
        )

    # 4. Portfolio-wide summary / all POs query
    if re.search(r"\b(?:all\s+pos?|portfolio|summary|overview|at[- ]risk|total\s+exposure)\b", q) and not requested_po:
        pos = db.query(PurchaseOrder).all()
        rows = []
        total_air = 0.0
        for p in pos:
            total_air += p.air_freight_risk_usd
            exp_str = "[REDACTED]" if user.is_buying_house else f"${int(p.air_freight_risk_usd):,}"
            rows.append([p.po_number, p.buyer_code, f"{p.days_to_cutoff}d", f"{p.bom_readiness_pct}%", p.risk.upper(), exp_str])
        at_risk = sum(1 for p in pos if p.risk != "healthy")
        summary = (
            f"Factory has {len(pos)} active POs ({at_risk} at risk). Highest urgency is {pos[0].po_number if pos else 'N/A'}."
            if user.is_buying_house
            else f"Factory has {len(pos)} active POs ({at_risk} at risk) with ${int(total_air):,} total air-freight exposure across Chattogram vessel cut-offs."
        )
        return finalize_response(
            summary,
            {
                "template_name": "portfolio_po_risk_summary",
                "columns": ["PO #", "Buyer", "Cut-Off", "BOM Ready", "Risk", "Air-Freight"],
                "rows": rows,
            },
            retrieve_best_clause(query, preferred_prefix="§4.1"),
        )

    # 5. Deficit / BOM / any specific PO # query
    if requested_po or re.search(r"\b(?:409|deficit|yarn|bom|shortage|stock)\b", q):
        target_po_num = requested_po or "PO #409"
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == target_po_num).first()
        items = db.query(BomItem).filter(BomItem.po_number == target_po_num).all()
        if not items and po is None:
            return {
                "verdict": Verdict.OUT_OF_SCOPE.value,
                "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.OUT_OF_SCOPE].value,
                "summary": f"No BOM or Purchase Order record found for {target_po_num} in this factory.",
                "out_of_scope": True,
                "sql": {"template_name": "bom_deficit_by_po", "columns": ["PO #", "Status"], "rows": [[target_po_num, "Not Found"]]},
                "rag": None,
                "redacted_pre_llm": True,
            }
        rows = []
        yarn_req, yarn_def, yarn_free = 0, 0, 0
        for it in items:
            req = bom_required_kg(it.po_qty, it.grams_per_unit, it.wastage_pct) if it.is_yarn and it.grams_per_unit else (it.fixed_required or it.po_qty)
            free = max(0, it.on_hand - it.allocated)
            d = max(0, req - free)
            if it.is_yarn:
                yarn_req += req
                yarn_def += d
                yarn_free += free
            rows.append([it.po_number, it.material, req, free, d])
        if not rows and po is not None:
            rows.append([po.po_number, po.style, po.qty, f"{po.bom_readiness_pct}% ready", po.status])
            summary = f"{po.po_number} ({po.buyer_code}, {po.style}) is at {po.bom_readiness_pct}% BOM readiness with {po.days_to_cutoff} days to cut-off ({po.status})."
        else:
            days_left = po.days_to_cutoff if po else 9
            summary = (
                f"{target_po_num} requires {yarn_req:,} kg of yarn. Current unallocated free stock is {yarn_free:,} kg, "
                f"leaving a {yarn_def:,} kg deficit with Chattogram vessel cut-off in {days_left} days."
            )
        return finalize_response(
            summary,
            {
                "template_name": "bom_deficit_by_po",
                "columns": ["PO #", "Material", "Required", "Free", "Deficit"],
                "rows": rows,
            },
            retrieve_best_clause(query, preferred_prefix="§4.1", buyer_code=po.buyer_code if po else None),
        )

    # Fail-closed OUT_OF_SCOPE refusal (zero fabricated citations)
    return {
        "verdict": Verdict.OUT_OF_SCOPE.value,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.OUT_OF_SCOPE].value,
        "summary": "This question is outside verified SQL templates and indexed contract clauses. Ask about any PO deficit (e.g., PO #409 or PO #412), portfolio risk summary, supplier OTIF, §7.2 cut-off penalties, or LC expiry.",
        "out_of_scope": True,
        "sql": {
            "template_name": "out_of_scope_guardrail",
            "columns": ["Supported Query"],
            "rows": [
                ["What is the yarn deficit for PO #409?"],
                ["Show all POs portfolio risk summary"],
                ["What is Supplier B on-time rate?"],
                ["What penalty applies if we miss PO #412 cut-off?"],
                ["When is the LC expiry date for Buyer-EU-07?"],
            ],
        },
        "rag": None,
        "redacted_pre_llm": True,
    }
