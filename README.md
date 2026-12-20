# SupplyChain Guardian AI

A predictive supply-chain control tower, Zero-ERP Excel/CSV overlay, and contract copilot for Bangladesh Ready-Made Garment (RMG) export factories. Built for **Aethermind 2026 (BUCC) — Track 2.5: Industry & Enterprise Automation** by **Team AlterEGO**.

- **Live Frontend:** https://supplychainguardian.vercel.app
- **Business Model, BDT Pricing & UN SDG 9.4 / 12.5 Impact:** [docs/BUSINESS_MODEL.md](./docs/BUSINESS_MODEL.md)
- **Technical & Security Architecture:** [docs/DOCUMENTATION.md](./docs/DOCUMENTATION.md)
- **SDG & Math Methodology:** [docs/METHODOLOGY.md](./docs/METHODOLOGY.md)

## What's Inside (Round 3 / Demo Day Production MVP)
- **React 18 + TypeScript Frontend (`src/`)**: 8 routed pages (Dashboard, POs, BOM, Suppliers, Switch Optimizer, OCR Challans, Contract Copilot, Approvals) with EN/বাং i18n, Zod schema validation, and closed-loop FastAPI synchronization (falls back cleanly with a simulated banner if offline).
- **Strict Privacy & RBAC (`Merchandiser`, `Factory MD`, `Buying House`)**: Buying House users are scoped to `Buyer-EU-07` via SQLAlchemy `do_orm_execute` hooks and strict Pydantic allowlists (`BuyingHousePoOut`, `BuyingHouseSwitchOut`) — zero unit price, CM, or air-freight fields are ever serialized.
- **Zero-ERP Onboarding (`POST /api/v1/pos`, `POST /api/v1/pos/import-csv`)**: Factories can add POs directly or bulk-import existing Excel/CSV PO sheets with spreadsheet formula-injection sanitization and SHA-256 audit logging.
- **Challan OCR + PDF Support (`backend/app/services/ocr_pipeline.py`)**: Accepts **PNG, JPEG, and PDF** challans (PDF page 1 rasterized at 220 DPI via `PyMuPDF`), runs OpenCV CLAHE + Hough deskew + Tesseract (`ben+eng`), normalizes Bangla numerals (`০-৯`), and enforces a strict `Decimal` math gate (`HTTP 422` on mismatch, `HTTP 409` on replay). *Note: Printed/semi-structured challans are supported; unconstrained Bangla handwriting requires human review confirmation.*
- **Multi-Factor XGBoost Delay Classifier (`backend/models/delay_xgb.json`)**: Pre-trained offline on a 387-row dated Bangladesh RMG delivery cohort (`sufficient: true`, walk-forward holdout F1 `0.8319`, ROC-AUC `0.8301`) with balanced feature weights across all 4 operational drivers (Lead-time variance, Monsoon/peak season, Recent lateness, PO capacity load) plus `<60d` cold-start fallback for new vendors (`Dyeing House D`).
- **Multi-PO Contract Copilot & ChromaDB RAG (`backend/app/services/copilot.py`)**: Parameterized zero-SQLi ORM queries across *any* factory PO or portfolio-wide summary, RBAC-scoped ChromaDB retrieval across multi-buyer contract clauses, pre-LLM PII/price redaction (`redact_before_llm`), optional grounded Gemini 2.0 Flash synthesis when `GEMINI_API_KEY` is set, and fail-closed `OUT_OF_SCOPE` refusal with zero fabricated citations.
- **Switch Optimizer, Approval Lock & ReportLab PDF**: Constrained SciPy MILP switch + MOQ buffer reallocation onto secondary POs (`PO #412`), MD-only spend sign-off with immutable SHA-256 hash chain, and programmatic ReportLab Buyer Mill-Waiver & UN SDG 9.4 Estimated Avoided Emissions PDF export.
- **Deployment Ready**: Includes `backend/Dockerfile`, `render.yaml`, `start.sh` (Linux/macOS), and `start.ps1` (Windows PowerShell). PostgreSQL RLS policies are defined in `backend/migrations/versions/0001_initial_schema_and_rls.py` (hall demo runs on SQLite unless `DATABASE_URL` points to PostgreSQL).

## Quickstart (Linux/macOS & Windows)

Requires **Node >= 20** and **Python 3.12+**.

```bash
npm ci
pip install -r backend/requirements.txt
# Linux / macOS:
./start.sh
# Windows PowerShell:
.\start.ps1
```

Open http://localhost:5173 (API on http://localhost:8000). Demo roles: `Merchandiser`, `Factory MD`, `Buying House`.

### Verification Suite
```bash
npx tsc -b
npm test
npm run build
python -m pytest backend/tests -v
python backend/run_release_gates.py
```

## AI Tools & APIs Disclosure (Rule 7.2)
- **Development assistance:** Google Antigravity, Gemini, Claude, ChatGPT, GitHub Copilot, Cursor (all generated code reviewed, tested, and verified by the team).
- **Runtime stack:** Local `XGBoost`, `SciPy MILP`, `OpenCV`, `Tesseract`, `PyMuPDF`, `ChromaDB`, `ReportLab`, and optional `Gemini 2.0 Flash` (strictly pre-redacted, grounded synthesis when `GEMINI_API_KEY` is provided; deterministic fallback offline).

## License
MIT License — see [LICENSE](./LICENSE).
