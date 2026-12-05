# SupplyChain Guardian AI

A predictive supply-chain control tower prototype designed for Bangladesh Ready-Made Garment (RMG) export factories. Built for **Aethermind 2026 (BUCC) — Track 2.5: Industry & Enterprise Automation (Round 1)** by **Team AlterEGO**.

**Live demo:** https://supplychainguardian.vercel.app

> **Static / Simulated Demo Notice:** This is a 100% static frontend prototype. There is no backend, database, external API, or live AI/ML/OCR/LLM inference. All data, OCR extractions, SQL/RAG copilot outputs, and approval workflows are simulated in-browser using deterministic math and hardcoded mock datasets. All figures are illustrative.

## Key Capabilities Demonstrated
- **Executive Control Tower (`/dashboard`)**: Active PO risk overview, air-freight exposure, OTIF 12-week trend, and 14-day Chattogram vessel cut-off timeline.
- **Active Purchase Orders (`/pos`)**: Searchable/filterable PO list with risk status and a detail drawer per PO.
- **BOM & Stock MRP (`/bom`)**: PO #409 breakdown showing how unlogged paper challans hide true yarn deficits (`1,400 kg` deficit on `2,200 kg` required), with live wastage % simulation.
- **Supplier Risk Intelligence (`/suppliers`)**: Supplier scorecards plus cross-factory SLA benchmarks locked behind a `k >= 5` k-anonymity threshold.
- **Switch Optimizer (`/switch`)**: Side-by-side comparison of "Wait + Air Freight" vs. "Switch to Buyer-Approved Mill C", computing net savings (`$25,800` default), UD amendment cut-off feasibility, MOQ deadstock warnings, and illustrative GLEC v3.2 / DEFRA CO₂e avoided.
- **Bangla/English Challan OCR (`/ocr`)**: Simulated 3-stage pipeline with Bangla numeral normalization (`১২০০` → `1200`) and strict `qty × unit_price == total` math verification gates.
- **Contract & Data Copilot (`/copilot`)**: Scripted deterministic answers combining parameterized SQL result tables (`bom_deficit_by_po`) with contract clause RAG citations (e.g., §7.2 liquidated damages), RBAC (`factory_id`), and price/PII redaction indicators.
- **Human-in-the-Loop Approvals (`/approvals`)**: Editable drafts for Buyer Mill-Waiver, UD Amendment, and Mill C PO #409 with an interactive audit log.
- **Role-Based Privacy (`Merchandiser` / `Factory MD` / `Buying House`)**: Buying House views hide factory unit prices and CM costs behind `"Hidden by factory privacy policy"`.
- **Bilingual UI (`EN / বাং`)**: Live English and Bangla interface translation.

## Tech Stack
- React 18 + TypeScript + Vite
- Tailwind CSS
- `react-router-dom` (`HashRouter` for static hosting)
- `recharts`
- `lucide-react`
- `framer-motion`
- `@fontsource/inter` & `@fontsource/noto-sans-bengali`

## Project Structure
```
├── docs/                  # Architecture, privacy/RBAC, and calculation methodology
├── src/
│   ├── components/
│   │   ├── layout/        # AppShell (sidebar, top bar, role switcher), nav config
│   │   └── ui/            # Reusable UI primitives (Card, Table, Modal, Drawer, Toast, ...)
│   ├── context/           # AppContext (role, language, approvals, simulator state)
│   ├── data/              # Hardcoded mock datasets (POs, BOM, suppliers, OCR, copilot, ...)
│   ├── lib/calc.ts        # Deterministic supply-chain, feasibility, and CO₂e formulas
│   ├── pages/             # 8 routed pages
│   ├── i18n.ts            # English / Bangla translations
│   ├── App.tsx            # Routes
│   └── main.tsx           # Entry point
├── index.html
├── package.json
└── vite.config.ts
```

## How to Run Locally

Requires **Node.js 18+**.

```bash
npm install
npm run dev
```

To build for production static deployment:

```bash
npm run build
npm run preview
```

## Static Deployment
- Deploy `dist/` to **Vercel** or **Netlify** (uses `HashRouter`, so no server rewrite rules are required).
- Live Deploy URL: https://supplychainguardian.vercel.app

## AI Tools & APIs Disclosure

### AI tools used during development
The team used the following AI tools to assist in building this project:

| Tool | Provider |
|---|---|
| Antigravity | Google |
| ChatGPT | OpenAI |
| Claude | Anthropic |
| Gemini | Google |
| GitHub Copilot | GitHub / Microsoft |
| Cursor | Anysphere |

These tools assisted with code generation and refactoring, debugging, UI/UX ideation, documentation writing, mock data drafting, and English–Bangla translation drafts. All AI-assisted output was reviewed, tested, and edited by the team, and the team takes full responsibility for the final code and content.

### AI models / external APIs used at runtime
**None.** The deployed application does not call any AI model, LLM, OCR service, or third-party API. Every "AI" feature (risk prediction, OCR extraction, SQL/RAG copilot answers, approval drafts) is a deterministic simulation driven by hardcoded data in `src/data/` and formulas in `src/lib/calc.ts`. No user data leaves the browser.

## Documentation
See the [`/docs`](./docs) folder:
- [`ARCHITECTURE.md`](./docs/ARCHITECTURE.md) — system architecture, directory structure, and privacy/RBAC design
- [`METHODOLOGY.md`](./docs/METHODOLOGY.md) — BOM, switch-optimizer, and SDG CO₂e calculation methodology

## License
This project is licensed under the [MIT License](./LICENSE).
