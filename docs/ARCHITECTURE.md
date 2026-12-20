# Architecture & Design Overview (Round 3 / Demo Day Production MVP)

## Scope
SupplyChain Guardian AI is a full-stack predictive supply-chain control tower built for Bangladesh RMG export factories in **Aethermind 2026 (Track 2.5)**. It pairs a React 18 + TypeScript frontend (`src/`) with a hardened FastAPI + SQLAlchemy backend (`backend/`), offline XGBoost delay scoring, PyMuPDF + OpenCV + Tesseract challan OCR, SciPy MILP switch optimization, and a zero-SQLi multi-PO Contract Copilot.

## Directory Structure
- `src/api/`: Typed REST client (`client.ts`), Zod runtime schemas (`types.ts`), and closed-loop live state sync (`liveSync.ts`).
- `src/lib/calc.ts`: Pure deterministic supply-chain, switch-feasibility, and UN SDG 9.4 CO₂e formulas.
- `src/i18n.ts`: English (`en`) and Bangla (`bn`) translation dictionary.
- `src/context/AppContext.tsx`: React Context + `useReducer` managing role, language, approvals, OCR ledger updates, switch simulator parameters, and live API synchronization.
- `src/components/auth/RequireRole.tsx`: Route-level RBAC enforcement.
- `src/pages/*`: 8 lazy-loaded pages (`/dashboard`, `/pos`, `/bom`, `/suppliers`, `/switch`, `/ocr`, `/copilot`, `/approvals`).
- `backend/app/main.py`: FastAPI REST API (`/api/v1/*`) including PO creation, Zero-ERP CSV import, OCR upload/commit, switch decisions, approvals, and PDF export.
- `backend/app/db/`: SQLAlchemy 2.0 models (`TenantScopedMixin`), automatic `do_orm_execute` tenant/buyer isolation hook, SHA-256 hash-chained audit log, and Alembic PostgreSQL RLS migration (`0001_initial_schema_and_rls.py`).
- `backend/app/services/`: `ocr_pipeline.py` (PyMuPDF + OpenCV + Tesseract + Decimal gate), `risk_ml.py` (offline XGBoost + `<60d` cold-start + `k >= 5` benchmarks), `switch_milp.py` (SciPy MILP), `copilot.py` (multi-PO ORM + ChromaDB + optional pre-redacted Gemini), and `pdf_export.py` (ReportLab).
- `docs/BUSINESS_MODEL.md`: BDT SaaS pricing, TAM/SAM/SOM, unit economics, GTM, and UN SDG 9.4 / 12.5 impact model.

## Privacy & RBAC Rules (Enforced Server-Side)
- Buyers are referenced exclusively by anonymized codes (e.g., `Buyer-EU-07`).
- Switching to the **Buying House** role enforces server-side Pydantic allowlists (`BuyingHousePoOut`, `BuyingHouseSwitchOut`) so factory unit prices, CM costs, and air-freight financials never leave the server.
- Cross-factory SLA benchmarks remain locked behind a `k >= 5` k-anonymity threshold with 5%–95% winsorization and 5% bucketing.
- AI never executes POs or payments autonomously; all drafts route through `/approvals` with Factory MD sign-off and permanent post-approval locking.
