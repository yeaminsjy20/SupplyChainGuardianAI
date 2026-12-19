# SupplyChain Guardian AI

A predictive supply-chain control tower and contract copilot for Bangladesh Ready-Made Garment (RMG) export factories. Built for **Aethermind 2026 (BUCC) — Track 2.5: Industry & Enterprise Automation** by **Team AlterEGO**.

**Live frontend:** https://supplychainguardian.vercel.app

## What's Inside (Round 2 demo)
- **React frontend (`src/`)**: when the API is up, the dashboard, BOM, OCR, switch, approvals, suppliers, and copilot read and write the local FastAPI database. If the API is down, the older in-browser sample path still runs and is labeled as simulated.
- **Roles:** Merchandiser, Factory MD, and Buying House. Buying House sees `Buyer-EU-07` only and does not receive unit price, CM, or air-freight fields.
- **Backend (`backend/`)**: SQLite demo database, JWT demo login, challan commit with a Decimal math gate, saved switch decisions, approval lock, and ReportLab PDF.
- **OCR:** PNG/JPEG upload is read with Tesseract when it is installed. A printed fixture can be read; handwriting is not claimed. PDF upload returns 415. Sample buttons still send the known challan text.
- **Supplier scores:** loaded from `backend/models/delay_xgb.json`. The delivery history is synthetic and the metrics file says the sample is not large enough for a calibration claim. Dyeing House D uses the cold-start rule.
- **Copilot:** four fixed query templates plus sample contract clauses. Unrelated questions return `OUT_OF_SCOPE` with no citation.
- **PostgreSQL row policies** exist as a migration file. The hall demo runs on SQLite. Those policies have not been executed against a live PostgreSQL server.

## 10-Minute Judge Quickstart

Use Node 26 and Python 3.12.

```bash
npm ci
uv venv --python 3.12 backend/.venv
uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
./start.sh
```

Open http://localhost:5173. Demo roles: Merchandiser, Factory MD, Buying House.

Checks:

```bash
npm test
backend/.venv/bin/python -m pytest backend/tests -q
backend/.venv/bin/python backend/run_release_gates.py
```

Health probes:
- `GET http://localhost:8000/api/v1/health`
- `GET http://localhost:8000/api/v1/health/ready`

## AI Tools & APIs Disclosure
- **Development assistance:** Google Antigravity, Gemini, Claude, ChatGPT, GitHub Copilot, Cursor (all generated code reviewed, tested, and verified by the team).
- **Runtime stack:** Local `XGBoost`, `SciPy MILP`, `OpenCV`, `Tesseract`, `ChromaDB` (deterministic air-gapped embedder), and `PyMuPDF` for PDF text checks. `GEMINI_API_KEY` is unused.

## License
MIT License — see [LICENSE](./LICENSE).
