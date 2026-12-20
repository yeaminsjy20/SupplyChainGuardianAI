# SupplyChain Guardian AI — Technical & Security Documentation

> **Repository:** https://github.com/yeaminsjy20/SupplyChainGuardianAI  
> **Live Frontend:** https://supplychainguardian.vercel.app  
> **Business Model & SDG Impact:** [docs/BUSINESS_MODEL.md](./BUSINESS_MODEL.md)  
> **Event:** Aethermind 2026 (BUCC) — Track 2.5: Industry & Enterprise Automation · **Team AlterEGO**

---

## 1. Overview & Problem Solved
**SupplyChain Guardian AI** is a predictive supply-chain control tower and contract copilot built for Bangladesh Ready-Made Garment (RMG) export factories.

- **Core RMG Pain:** Unlogged paper/PDF Bangla & English challans hide true yarn deficits (e.g., `2,200 kg` required vs. `800 kg` free = `1,400 kg` deficit on `PO #409`). Just a 3–5 day yarn or trim delay misses Chattogram vessel cut-offs, triggering `$25,000–$80,000+` emergency air-freight penalties or `§7.2` `2%/day` liquidated damages.
- **Zero-ERP Replacement:** Plugs in over Excel/CSV exports (`POST /api/v1/pos/import-csv`) in 48 hours—extracting printed/PDF Bangla & English challans via PyMuPDF + OpenCV + Tesseract, scoring supplier delay risk with a 387-row multi-factor XGBoost model, optimizing buyer-approved mill switches with SciPy MILP, and answering multi-PO contract/stock queries via whitelisted ORM + ChromaDB RAG while keeping managers in 100% sign-off control.

---

## 2. System Architecture

```mermaid
flowchart LR
    UI["React 18 + TypeScript (Vite)\nRequireRole + Closed-Loop Context\n4s/20s API Circuit Breaker"] -->|JWT + HTTPS| API["FastAPI Backend (backend/app/main.py)\nCORS + Security Headers + Rate Limiter"]
    API --> HOOK["SQLAlchemy do_orm_execute Hook\nfactory_id + buyer_scope_id"]
    HOOK --> DB["PostgreSQL 16 / SQLite\nAppend-Only Ledger & SHA-256 Audit"]
    API --> OCR["OpenCV Deskew + CLAHE\nBangla Norm + Decimal 422 Gate"]
    API --> ML["XGBoost Delay Classifier\n<60d Cold-Start + k>=5 Benchmarks"]
    API --> MILP["SciPy MILP Optimizer\nMill Switch & MOQ Reallocation"]
    API --> RAG["Whitelisted Read-Only SQL\nPre-LLM Redactor + ChromaDB RAG"]
    API --> PDF["ReportLab PDF Generator\nWaiver & EU DPP Carbon Cert"]
```

### Repository Layout
```text
SupplyChainGuardianAI/
├── .github/workflows/ci.yml                 # Automated CI (frontend + backend + 7 gates)
├── src/
│   ├── api/client.ts                        # Typed API client (4s read / 20s AI timeouts + offline fallback)
│   ├── components/
│   │   ├── AppErrorBoundary.tsx             # Global React Error Boundary
│   │   ├── auth/RequireRole.tsx             # Route-level RBAC enforcement
│   │   ├── layout/AppShell.tsx              # Live search, Reset Demo, role-scoped alerts, EN/বাং toggle
│   │   └── ui/                              # Accessible UI primitives
│   ├── context/AppContext.tsx               # Closed-loop state (OCR -> BOM -> Dashboard -> Switch -> Approvals)
│   ├── data/                                # Buyer-safe datasets (alerts, approvals, bom, copilot, ocr, pos, suppliers)
│   ├── lib/calc.ts                          # Deterministic BOM, cut-off feasibility, CO₂e, Bangla numeral norm
│   └── pages/                               # 8 lazy-loaded pages (Dashboard, POs, BOM, Suppliers, Switch, OCR, Copilot, Approvals)
└── backend/
    ├── requirements.txt
    ├── run_release_gates.py                 # Automated 7-gate security & safety verifier
    ├── tests/test_security_and_gates.py     # Pytest suite (7 tests)
    └── app/
        ├── config.py                        # Pydantic Settings (DB, JWT, DEMO_MODE, k=5, upload caps)
        ├── main.py                          # FastAPI routes, middleware, rate limiting, health probes
        ├── core/
        │   ├── auth.py                      # JWT auth, RBAC dependencies, Buying House strict allowlist schemas
        │   ├── calc.py                      # Exact Decimal math + CSV/Excel formula-injection sanitizer
        │   └── contract.py                  # Canonical Verdict / Directive fail-closed envelope
        ├── db/
        │   ├── models.py                    # 9 SQLAlchemy models (TenantScopedMixin + UNIQUE challan constraint)
        │   ├── session.py                   # Automatic do_orm_execute tenant/buyer hook + SHA-256 audit helper
        │   └── seed.py                      # Idempotent demo seed (Gazipur Knit Ltd. + competitor factory test row)
        └── services/
            ├── ocr_pipeline.py              # Upload bomb guard, OpenCV deskew/CLAHE, Bangla norm, Decimal gate
            ├── risk_ml.py                   # XGBoost classifier, <60d cold-start fallback, k>=5 benchmark gate
            ├── switch_milp.py               # SciPy MILP constrained switch + MOQ buffer reallocation
            ├── copilot.py                   # Whitelisted SQL templates, pre-LLM redactor, ChromaDB contract RAG
            └── pdf_export.py                # Programmatic ReportLab Waiver & EU DPP Carbon PDF generator
```

---

## 3. Canonical Fail-Closed Contract (`Verdict` → `Directive`)
Every decision endpoint returns an explicit, fail-closed `verdict` and `directive` defined in `backend/app/core/contract.py` and mirrored in `src/lib/calc.ts`:

| Verdict | Trigger Condition | Mandatory Directive | Enforcement |
|---|---|---|---|
| `PRIVACY_MASKED` | `Buying House` requests factory unit cost / CM / air-freight margin, or `k < 5` benchmarks | `STOP` | Strict Pydantic allowlist schemas; zero financial fields serialized |
| `MATH_MISMATCH` | OCR `abs(qty * unit_price - total) > 0.01` | `HUMAN_FIX_REQUIRED` | Hard HTTP `422` block on `/ocr/challans/{id}/commit` |
| `BLOCKED_CUTOFF` | `ud_days + mill_lead_days > days_to_cutoff` (e.g., `8 + 2 = 10 > 9`) | `STOP` | Disables approval draft generation; returns infeasible banner |
| `INSUFFICIENT_HISTORY` | Supplier `< 60 days` active or `< 5` deliveries (`Dyeing House D`) | `ESCALATE_REVIEW` | Disables XGBoost weights; activates deterministic SLA prior |
| `FEASIBLE_WITH_DEADSTOCK` | Cut-off met, `0 < deficit_kg < moq_kg` | `PROCEED_WITH_REALLOCATION` | Recommends switch + 1-click MOQ buffer allocation to `PO #412` |
| `SUPPORTED_APPROVED` | All gates pass; SQL & contract citations verified | `PROCEED_AND_CITE` | Enables draft generation & verified source citation modal |
| `OUT_OF_SCOPE` | Copilot query outside indexed SQL templates & contract clauses | `ASK_USER` | Refuses cleanly with `rag: null` and zero hallucination |

---

## 4. REST API Reference (`/api/v1`)

| Method & Endpoint | Allowed Roles | Description |
|---|---|---|
| `GET /api/v1/health` | Public | Liveness probe |
| `GET /api/v1/health/ready` | Public | Readiness probe (DB, seeded POs, ChromaDB chunks, XGBoost, SciPy MILP) |
| `POST /api/v1/auth/demo-switch` | Public *(only when `DEMO_MODE=true`)* | Issues short-lived (15m) JWT pinned to sandbox `fac-gazipur-knit-001` (returns `404` when `DEMO_MODE=false`) |
| `GET /api/v1/dashboard` | All authenticated | Live PO counts, yarn deficit, air-freight exposure (`null` for `Buying House`) |
| `GET /api/v1/pos` | All authenticated | Tenant-scoped POs; `Buying House` scoped to `Buyer-EU-07` via strict allowlist schema |
| `POST /api/v1/pos` | `Merchandiser`, `Factory MD` | Creates a new Purchase Order + yarn BOM item with SHA-256 audit entry |
| `POST /api/v1/pos/import-csv` | `Merchandiser`, `Factory MD` | Zero-ERP Excel/CSV bulk PO & BOM intake with formula-injection sanitization |
| `GET /api/v1/bom/{po_number}` | `Merchandiser` | Live BOM requirements, on-hand, allocated, free stock, and deficits (`403` for `Buying House`) |
| `POST /api/v1/ocr/challans/extract` | `Merchandiser` | Bangla/English challan normalization + `Decimal` math gate |
| `POST /api/v1/ocr/challans` | `Merchandiser` | File upload (PNG/JPEG/PDF) with bomb/magic-byte validation + OpenCV deskew/CLAHE |
| `POST /api/v1/ocr/challans/{id}/commit` | `Merchandiser` | Atomic stock ledger commit + BOM/PO sync (**HTTP `422`** on math mismatch, **HTTP `409`** on replay) |
| `POST /api/v1/switch/simulate` | All authenticated | Exact `Decimal` feasibility + CO₂e + SciPy MILP optimization (financial fields stripped for `Buying House`) |
| `GET /api/v1/suppliers` | All authenticated | XGBoost delay risk scores, feature importances, and `<60d` cold-start fallback flags |
| `GET /api/v1/suppliers/{key}/benchmarks` | All authenticated | Cross-factory `k >= 5` anonymized benchmark (`unlocked: false` with zero numbers below 5 factories) |
| `POST /api/v1/copilot/query` | `Merchandiser`, `Factory MD` | Whitelisted read-only SQL templates + pre-LLM redaction + RBAC ChromaDB RAG |
| `POST /api/v1/approvals/{id}/decide` | `Merchandiser`, `Factory MD` | Records decision + SHA-256 audit entry (`Factory MD` required for high-value PO/UD; `409` once locked) |
| `GET /api/v1/approvals/{id}/pdf` | `Merchandiser`, `Factory MD` | Streams programmatic ReportLab Buyer Mill-Waiver & EU DPP Scope 3 Carbon Certificate PDF |

---

## 5. Security Architecture & Hardened Guardrails

1. **Multi-Tenant & Cross-Buyer Isolation (`S1`, `S3`):**
   - `backend/app/db/session.py` registers a SQLAlchemy `do_orm_execute` listener that automatically injects `factory_id == ctx.factory_id` on every `TenantScopedMixin` query and `buyer_code == ctx.buyer_scope_id` for `Buying House` users—working consistently across both **SQLite** and **PostgreSQL** (with PostgreSQL RLS supported as defense-in-depth).
2. **Strict Allowlist Privacy Serialization (`S4`):**
   - `Buying House` endpoints return `BuyingHousePoOut` and `BuyingHouseSwitchOut` Pydantic models where `unit_price_usd`, `cm_cost_usd`, `air_freight_risk_usd`, and `net_savings_usd` do not exist on the schema at all—eliminating Network-tab and side-channel leaks.
3. **Production-Safe Demo Auth (`S2`):**
   - `/api/v1/auth/demo-switch` returns `404` unless `DEMO_MODE=true`, hard-binds tokens to `demo_factory_id`, and expires tokens in 15 minutes.
4. **Role-Separated Approvals & Immutable Audit Chain:**
   - `Merchandiser` can edit and submit drafts (`Submitted for MD`), while only `Factory MD` can grant final `Approved` / `Rejected` sign-off on `UD Amendment` and `Mill C PO #409-R` (`403` otherwise). Signed drafts lock permanently (`409` on re-decision), and every ledger commit / approval writes a SHA-256 hash-chained `AuditLogRecord`.
5. **OCR File Upload Hardening & Replay Protection (`S6`, `S7`):**
   - Validates `<= 10 MB`, strict magic bytes (`PNG`, `JPEG`, `PDF`), `PIL.Image.MAX_IMAGE_PIXELS = 25_000_000`, max `4096×4096` dimensions, and re-encodes images to clean PNG bytes (stripping EXIF).
   - `UNIQUE (factory_id, challan_no)` + atomic commit status check prevents double-credit replay attacks (`409 Conflict`).
6. **AI Safety & PDPA Compliance (`S5`, `S8`, `S9`):**
   - Zero LLM-generated SQL (4 fixed whitelisted parameterized ORM templates only).
   - `redact_before_llm()` strips Bangladesh phone numbers, NIDs, and `$` prices before external LLM calls.
   - `k >= 5` cross-factory benchmarks apply 5%–95% winsorization and 5% bucketing to mitigate differencing attacks.
   - `sanitize_spreadsheet_cell()` neutralizes `=+-@` Excel formula injection; `ReportLab` renders PDFs programmatically with zero HTML/JS evaluation.
7. **HTTP Hygiene:**
   - Strict CORS allowlist, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and 30 req/min rate limiting on `/ocr` and `/copilot`.

---

## 6. Local Setup, Running & Verification

### Frontend
```bash
cd SupplyChainGuardianAI
npm install
npx tsc -b        # TypeScript check
npm test          # Vitest unit & closed-loop RBAC tests (7 tests)
npm run build     # Production build with code-split chunks
npm run dev       # Starts Vite on http://localhost:5173
```

### Backend & Automated 13-Gate Release Verifier
```bash
cd SupplyChainGuardianAI
pip install -r backend/requirements.txt
pytest backend/tests -v                # 15 security, AI, CSV, multi-PO & PDF tests
python backend/run_release_gates.py    # Runs all 13 safety gates -> RELEASE_PERMITTED
uvicorn app.main:app --app-dir backend --reload --port 8000
```

### Latest Verified Results (`feat/round2-production-mvp` · `6171c90`)
- `npx tsc -b` → **PASS (0 errors)**
- `npm test` → **7/7 passed** (`calc.test.ts`, `closedLoop.test.tsx`)
- `npm run build` → **PASS** (`vite build` in `10.77s`)
- `pytest backend/tests -v` → **7/7 passed**
- `python backend/run_release_gates.py` → **7/7 gates PASS (`FINAL DECISION: RELEASE_PERMITTED`)**:
  1. Zero Buying House Price/CM Leaks (`0 leaks`)
  2. 100% OCR Math-Gate & Bangla Norm Block (`HTTP 422`)
  3. 100% Cut-Off Infeasibility Enforcement (`BLOCKED_CUTOFF / STOP`)
  4. Zero Fabricated Citations (`OUT_OF_SCOPE`)
  5. 100% `k >= 5` Cross-Factory Anonymity (`Locked 2/5`)
  6. Closed-Loop Ledger Sync & Replay Block (`deficit=200kg, replay=HTTP 409`)
  7. Zero Cross-Buyer IDOR & MD Spend Authority (`idor=0, mr=403, md=200`)
