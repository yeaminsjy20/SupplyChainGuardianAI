# SupplyChain Guardian AI

A predictive supply-chain control tower and contract copilot for Bangladesh Ready-Made Garment (RMG) export factories. Built for **Aethermind 2026 (BUCC) — Track 2.5: Industry & Enterprise Automation** by **Team AlterEGO**.

**Live frontend:** https://supplychainguardian.vercel.app

## What's Inside (Round 2 Production MVP)
- **Closed-Loop React 18 + TypeScript Frontend (`src/`)**:
  - Live KPIs & PO risk mix synced across Dashboard, Active POs, BOM & Stock, Switch Optimizer, Challan OCR, AI Copilot, and Approvals.
  - Route-level RBAC guards (`RequireRole`), strict `Buying House` buyer-code scoping (`Buyer-EU-07` only) with zero `$` margin leaks, Merchandiser-vs-Factory-MD approval separation, and locked post-signoff drafts.
  - **Excel vs. Floor Reality** BOM diff, 1-click **100 kg MOQ Reallocation** to `PO #412`, fixed `udDays + 2 <= daysToCutoff` infeasibility gate, and 4s/20s API circuit breaker with offline replay fallback.
- **FastAPI + Non-Wrapper AI Backend (`backend/`)**:
  - **Tenant & Buyer Isolation:** Automatic SQLAlchemy `do_orm_execute` session hook enforcing `factory_id` (and `buyer_code` for `Buying House`) across both SQLite and PostgreSQL, plus strict Pydantic allowlist schemas.
  - **Bangla/English Challan OCR (`ocr_pipeline.py`):** Decompression-bomb guard (`MAX_IMAGE_PIXELS`, `4096×4096`, `10 MB`, magic bytes, EXIF strip), OpenCV deskew + CLAHE, `০-৯` → `0-9` normalization, and hard **HTTP `422`** `Decimal` math gate + **HTTP `409`** replay block.
  - **XGBoost Delay ML + `k >= 5` Anonymity (`risk_ml.py`):** Calibrated `XGBClassifier` trained on delivery history with `<60d` / `<5` deliveries rule-based fallback (`Dyeing House D`) and winsorized/bucketed `k >= 5` cross-factory benchmark lock.
  - **SciPy MILP Switch Optimizer (`switch_milp.py`):** Constrained `scipy.optimize.milp` solving Mill C switch & MOQ buffer reallocation.
  - **Zero-SQLi Copilot + ChromaDB RAG (`copilot.py`):** Whitelisted read-only SQL templates, pre-LLM PII/price redaction, RBAC-filtered ChromaDB contract citations, and fail-closed `OUT_OF_SCOPE` refusal.
  - **Programmatic PDF Export (`pdf_export.py`):** ReportLab Buyer Mill-Waiver & EU DPP Scope 3 Carbon Certificate (zero HTML/JS injection).

## 10-Minute Judge Quickstart

### 1. Frontend
```bash
npm install
npm test        # Vitest unit & closed-loop RBAC tests
npm run build   # TypeScript + Vite production bundle
npm run dev     # http://localhost:5173
```

### 2. Backend & Automated 7-Gate Verifier
```bash
pip install -r backend/requirements.txt
pytest backend/tests -v
python backend/run_release_gates.py
uvicorn app.main:app --app-dir backend --reload --port 8000
```

Health & readiness probes:
- `GET http://localhost:8000/api/v1/health`
- `GET http://localhost:8000/api/v1/health/ready`

## AI Tools & APIs Disclosure
- **Development assistance:** Google Antigravity, Gemini, Claude, ChatGPT, GitHub Copilot, Cursor (all generated code reviewed, tested, and verified by the team).
- **Runtime ML/AI stack:** Local `XGBoost`, `SciPy MILP`, `OpenCV`, `ChromaDB` (deterministic air-gapped embedder), and optional pre-redacted Vision API when `GEMINI_API_KEY` is configured.

## License
MIT License — see [LICENSE](./LICENSE).
