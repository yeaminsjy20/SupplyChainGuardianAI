import hashlib
import re
import chromadb
from sqlalchemy.orm import Session

from app.config import settings
from app.core.auth import AuthContext
from app.core.calc import bom_required_kg
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict
from app.db.models import BomItem, PurchaseOrder, Supplier

PII_PHONE_RE = re.compile(r"(?:\+?88)?01[3-9]\d{8}")
PII_NID_RE = re.compile(r"\b\d{10,17}\b")
PRICE_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d{1,2})?")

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
]


class _DeterministicHashEmbedder:
    """Zero-network deterministic 128-dim token-hash embedding for offline/air-gapped ChromaDB."""

    def name(self) -> str:
        return "guardian_hash_embedder"

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vecs = []
        for txt in texts:
            v = [0.0] * 128
            for tok in re.findall(r"[a-z0-9§\.]+", txt.lower()):
                idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % 128
                v[idx] += 1.0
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
            name="guardian_contracts",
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


def run_copilot_query(db: Session, user: AuthContext, query: str) -> dict:
    """
    Zero-SQLi Copilot:
      - Intent priority order: penalty/cut-off -> supplier/OTIF -> LC/UD -> deficit/BOM -> OUT_OF_SCOPE.
      - Retrieves RBAC-filtered (factory_id) contract citations from ChromaDB using the user's query text,
        accepting ONLY the clause allowed for the matched template (otherwise rag=None).
      - Fails closed with OUT_OF_SCOPE if unrecognized.
    """
    q = query.lower().strip()
    col = get_chroma_collection()

    def retrieve_allowed_clause(user_query_text: str, allowed_prefix: str) -> dict | None:
        res = col.query(
            query_texts=[user_query_text],
            n_results=min(4, max(1, col.count())),
            where={"factory_id": user.factory_id},
        )
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        for doc, meta in zip(docs, metas):
            if str(meta.get("clause_id", "")).startswith(allowed_prefix):
                return {
                    "clause_id": meta["clause_id"],
                    "document_name": meta["document_name"],
                    "page": meta["page"],
                    "excerpt": doc[:220] + ("..." if len(doc) > 220 else ""),
                    "full_source_text": doc,
                    "is_sample_clause": True,
                }
        return None

    # 1. Penalty & cut-off words BEFORE bare PO number (word-boundary safe)
    if re.search(r"\b(?:penalty|penalties|cut-?off|miss|7\.2|liquidated)\b", q):
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == "PO #409").first()
        exposure_cell = "[REDACTED]" if user.is_buying_house else (f"${int(po.air_freight_risk_usd):,}" if po else "$28,000")
        days_left = po.days_to_cutoff if po else 9
        summary = (
            "Missing the Buyer-EU-07 Chattogram cut-off triggers §7.2 liquidated damages of 2%/day after 48h grace."
            if user.is_buying_house
            else f"Missing the Buyer-EU-07 Chattogram cut-off ({days_left} days left) triggers §7.2 liquidated damages of 2%/day after 48h grace, or forces {exposure_cell} emergency air-freight."
        )
        return {
            "verdict": Verdict.SUPPORTED_APPROVED.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.SUPPORTED_APPROVED].value,
            "summary": redact_before_llm(summary, mask_prices=user.is_buying_house),
            "sql": {
                "template_name": "po_cutoff_penalty_exposure",
                "columns": ["PO #", "Buyer Code", "Cut-Off", "Air-Freight Exposure"],
                "rows": [["PO #409", "Buyer-EU-07", f"{days_left} days", exposure_cell]],
            },
            "rag": retrieve_allowed_clause(query, "§7.2"),
            "redacted_pre_llm": True,
        }

    # 2. Supplier / OTIF words (word-boundary safe: never matches "unrelated")
    if re.search(r"\b(?:supplier|on[- ]time|otif|late|delay|delayed)\b", q):
        sups = db.query(Supplier).filter(Supplier.id.in_(["supplier-b", "mill-c"])).all()
        rows = [[s.name, f"{s.ud_lead_time_days}d UD", f"{s.moq_kg} kg", "Yes" if s.buyer_approved else "Waiver"] for s in sups]
        summary = (
            "Supplier B (Gazipur) logs recurring delays in the synthetic delivery history, "
            "whereas buyer-approved Mill C (Savar EPZ) meets the 2-day UD lead window."
        )
        return {
            "verdict": Verdict.SUPPORTED_APPROVED.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.SUPPORTED_APPROVED].value,
            "summary": redact_before_llm(summary, mask_prices=user.is_buying_house),
            "sql": {
                "template_name": "supplier_otif_last_6",
                "columns": ["Supplier", "UD Lead", "MOQ", "Buyer-Approved"],
                "rows": rows,
            },
            "rag": retrieve_allowed_clause(query, "§5.4"),
            "redacted_pre_llm": True,
        }

    # 3. LC / UD words
    if re.search(r"\b(?:lc|expiry|credit|ud)\b", q):
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == "PO #409").first()
        lc_ref = po.lc_reference if po else "LC-BD-EU07-8841"
        lc_exp = po.lc_expiry_date if po else "2026-12-23"
        summary = f"Master LC {lc_ref} for Buyer-EU-07 expires on {lc_exp} (latest ship date 2026-12-16). Switching to Mill C keeps shipment inside the LC validity window."
        return {
            "verdict": Verdict.SUPPORTED_APPROVED.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.SUPPORTED_APPROVED].value,
            "summary": redact_before_llm(summary, mask_prices=user.is_buying_house),
            "sql": {
                "template_name": "lc_validity_schedule",
                "columns": ["LC Reference", "Buyer Code", "LC Expiry"],
                "rows": [[lc_ref, "Buyer-EU-07", lc_exp]],
            },
            "rag": retrieve_allowed_clause(query, "§3.3"),
            "redacted_pre_llm": True,
        }

    # 4. Deficit / BOM / PO 409 words
    if re.search(r"\b(?:409|deficit|yarn|bom|shortage)\b", q):
        items = db.query(BomItem).filter(BomItem.po_number == "PO #409").all()
        rows = []
        yarn_req = 2200
        yarn_def = 0
        yarn_free = 0
        for it in items[:2]:
            req = bom_required_kg(it.po_qty, it.grams_per_unit, it.wastage_pct) if it.is_yarn and it.grams_per_unit else (it.fixed_required or it.po_qty)
            free = max(0, it.on_hand - it.allocated)
            d = max(0, req - free)
            if it.is_yarn:
                yarn_req, yarn_def, yarn_free = req, d, free
            rows.append([it.po_number, it.material, req, free, d])
        summary = (
            f"PO #409 requires {yarn_req:,} kg of 30s combed cotton yarn. Current unallocated free stock is {yarn_free:,} kg, "
            f"leaving a {yarn_def:,} kg deficit with Chattogram vessel cut-off in 9 days."
        )
        return {
            "verdict": Verdict.SUPPORTED_APPROVED.value,
            "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.SUPPORTED_APPROVED].value,
            "summary": redact_before_llm(summary, mask_prices=user.is_buying_house),
            "sql": {
                "template_name": "bom_deficit_by_po",
                "columns": ["PO #", "Material", "Required", "Free", "Deficit"],
                "rows": rows,
            },
            "rag": retrieve_allowed_clause(query, "§4.1"),
            "redacted_pre_llm": True,
        }

    # Fail-closed OUT_OF_SCOPE refusal (zero fabricated citations)
    return {
        "verdict": Verdict.OUT_OF_SCOPE.value,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[Verdict.OUT_OF_SCOPE].value,
        "summary": "This question is outside verified SQL templates and indexed contract clauses. Ask about PO #409 deficit, Supplier B OTIF, §7.2 cut-off penalties, or LC expiry.",
        "out_of_scope": True,
        "sql": {
            "template_name": "out_of_scope_guardrail",
            "columns": ["Supported Query"],
            "rows": [
                ["What is the yarn deficit for PO #409?"],
                ["What is Supplier B on-time rate?"],
                ["What penalty applies if we miss the cut-off?"],
                ["When is the LC expiry date for Buyer-EU-07?"],
            ],
        },
        "rag": None,
        "redacted_pre_llm": True,
    }
