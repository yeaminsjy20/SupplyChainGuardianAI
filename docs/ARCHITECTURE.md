# Architecture & Design Overview (Prototype)

## Scope
SupplyChain Guardian AI is a **static frontend prototype** engineered for deterministic, zero-backend demonstration in Round 1 of Aethermind 2026.

## Directory Structure
- `src/lib/calc.ts`: Pure deterministic supply-chain, switch-feasibility, and CO₂e formulas.
- `src/data/*.ts`: Cohesive mock datasets centered on Gazipur Knit Ltd. (demo), PO #409 (`Buyer-EU-07`), Supplier B, Mill C, and Dyeing House D.
- `src/i18n.ts`: English (`en`) and Bangla (`bn`) translation dictionary.
- `src/context/AppContext.tsx`: React Context + `useReducer` managing role, language, approvals, OCR ledger updates, switch simulator parameters, and toast notifications.
- `src/components/ui/`: Reusable accessible UI primitives (`Card`, `KpiCard`, `RiskChip`, `Badge`, `Button`, `Table`, `Drawer`, `Modal`, `Toast`, `Tabs`, `Stepper`, `EmptyState`, `LockedPanel`, `Skeleton`).
- `src/components/layout/AppShell.tsx`: Responsive collapsible sidebar (mobile drawer at `375px`), top bar with persistent `Simulated demo data` badge, role switcher, and disclaimer footer.
- `src/pages/*`: 8 routed pages (`/dashboard`, `/pos`, `/bom`, `/suppliers`, `/switch`, `/ocr`, `/copilot`, `/approvals`) using `HashRouter`; `/`, `/overview`, and unknown paths redirect to `/dashboard`.

## Privacy & RBAC Rules (Simulated)
- Buyers are referenced exclusively by anonymized codes (e.g., `Buyer-EU-07`).
- Switching to the **Buying House** role masks all factory unit prices and CM (Cut & Make) costs with a lock icon and `"Hidden by factory privacy policy"`.
- Cross-factory SLA benchmarks remain locked behind a `k >= 5` k-anonymity threshold (`LockedPanel`).
- AI never executes POs or payments autonomously; all drafts route through `/approvals` with manager sign-off.
