# SupplyChain Guardian AI — Business Model, Market & UN SDG Impact

> **Event:** Aethermind 2026 (BUCC) — Track 2.5: Industry & Enterprise Automation · **Team AlterEGO**  
> **Theme Alignment:** AI and Software for Social Good with a Sustainable Business Model

---

## 1. The Bangladesh RMG Problem & Why Existing Tools Fail
Bangladesh's Ready-Made Garment (RMG) sector exports **$38B–$45B+ annually** across **~3,500+ active BGMEA/BKMEA export factories** (concentrated in Gazipur, Savar/Ashulia, Narayanganj, and Chattogram).

- **The Operational Bleed:** Yarn and trim deliveries arrive with paper challans (often Bangla/English printed or semi-structured slips) that sit unlogged in store rooms while merchandisers track BOM readiness in fragmented Excel sheets.
- **The Financial Cliff:** A hidden 3–5 day yarn deficit (e.g., `1,400 kg` on `PO #409`) causes factories to miss Chattogram CFS vessel cut-offs. The factory MD faces two brutal penalties:
  1. **Prepaid Emergency Air-Freight:** `$25,000–$80,000+` per missed shipment (wiping out 100% of Cut & Make profit on the PO), OR
  2. **Contractual Liquidated Damages (§7.2):** `2%/day` invoice deductions (capped at 10%) plus buyer scorecard downgrade.
- **Why Legacy ERPs Fail:** Mid-tier factories cannot afford `$150k+` SAP/Oracle rollouts or 12-month change-management cycles. They need a **Zero-ERP overlay** that ingests their existing Excel/CSV POs (`POST /api/v1/pos/import-csv`) and printed/PDF challans in 48 hours—while strictly shielding factory CM/unit-price margins from Buying Houses (`privacy_masked` RBAC).

---

## 2. Revenue Model & BDT SaaS Pricing Tiers
**Model:** B2B Multi-Tenant SaaS (Monthly/Annual Subscription per Factory + Compliance Portal Seat for Buying Houses).

| Tier | Target Customer | Monthly Price (BDT) | Approx. USD | Included Capabilities |
| :--- | :--- | :---: | :---: | :--- |
| **Starter** | Small knit/woven factory (10–25 sewing lines) | **BDT 35,000 / mo** | ~$290/mo | Up to 100 active POs/mo, Excel/CSV PO import, Challan OCR + Decimal Math Gate, Cut-off Alerts |
| **Growth** *(Core)* | Mid-size export factory (25–60 lines, Gazipur/Savar) | **BDT 75,000 / mo** | ~$625/mo | Unlimited POs, XGBoost Delay Risk Scoring, Mill Switch + MOQ Reallocation Optimizer, Multi-PO Contract Copilot, MD Approval Lock & SHA-256 Audit |
| **Enterprise Group** | Multi-factory RMG group (3–10 units) | **BDT 150,000 / mo** | ~$1,250/mo | Multi-factory PostgreSQL RLS tenant isolation, ERP webhook/API sync, cross-unit yarn buffer pooling, EU DPP Scope 3 emissions export |
| **Buying House Seat** | EU/UK/US Buying Houses & Liaison Offices | **BDT 45,000 / mo** | ~$375/mo | Privacy-safe live vessel cut-off visibility across nominated factories (zero factory CM/unit-price exposure) |

### Customer Payback / ROI Proof
- **Cost of Growth Tier (1 full year):** `BDT 75,000 × 12 = BDT 900,000 (~$7,500/year)`.
- **Savings from preventing JUST ONE emergency air-freight shipment (`PO #409`):** **`$25,800` net savings** (`$28,000` air-freight avoided minus `$1,850` Mill C premium and `$350` BGMEA UD fee).
- **Payback Period:** **< 3.5 months** (a single prevented air-freight event pays for **3.4 years** of software!).

---

## 3. Market Size (TAM / SAM / SOM — Bangladesh RMG)
- **TAM (Total Addressable Market):** ~3,500 active BGMEA/BKMEA export factories + ~600 registered buying houses in Bangladesh ≈ **BDT 3.47 Billion / year (~$28.9M ARR)**.
- **SAM (Serviceable Available Market):** ~1,200 mid-to-large export-oriented knit/woven factories in Gazipur, Savar/Ashulia, Narayanganj, and Chattogram facing frequent EU/UK fast-fashion cut-offs ≈ **BDT 1.08 Billion / year (~$9.0M ARR)**.
- **SOM (Year 1–2 Obtainable Market):** 40 pilot-to-paid factories + 10 buying houses (3.3% of SAM) = **BDT 41.4 Million ARR (~$345k ARR)** within 24 months.

---

## 4. Unit Economics & Long-Term Sustainability
| Metric | Projected Value (Growth Tier) | Basis / Assumption |
| :--- | :---: | :--- |
| **ARPU (Blended)** | BDT 75,000 / mo (~$625) | Growth tier core factory plan |
| **Cloud + AI COGS / Factory** | ~BDT 9,500 / mo (~$79) | Shared Postgres/Docker compute + Tesseract/PyMuPDF + bounded Gemini synthesis |
| **Gross Margin** | **~87%** | Deterministic local math/ML/OCR keeps LLM token spend minimal |
| **CAC (Customer Acquisition Cost)** | BDT 180,000 (~$1,500) | Direct B2B field sales + BGMEA/BKMEA workshop & Buying House referrals |
| **CAC Payback** | **2.8 months** | `BDT 180,000 / (BDT 75,000 × 0.87)` |
| **LTV (36-month retention)** | BDT 2,349,000 (~$19,575) | High switching cost once BOM/audit ledgers & buyer waivers live on platform |
| **LTV : CAC Ratio** | **13.0 : 1** | Highly capital-efficient B2B industrial SaaS |

---

## 5. Go-To-Market (GTM) & Adoption Strategy
1. **Phase 1 (Months 1–3 — Gazipur/Savar Design Pilots):** Onboard 5 mid-size knit factories on a 60-day zero-fee pilot using CSV PO upload (`POST /api/v1/pos/import-csv`) alongside their existing Excel workflows. Measure avoided air-freight events and challan reconciliation time.
2. **Phase 2 (Months 4–9 — Buying House Pull-Through):** Offer European/UK Buying Houses free read-only `Buying House` seats (`privacy_masked`) so they pull their nominated Bangladeshi suppliers onto the platform for transparent cut-off tracking without exposing factory margins.
3. **Phase 3 (Months 10–24 — BGMEA/BKMEA Scale & Data Network):** Once `k >= 5` factories share a `global_supplier_key`, unlock anonymized cross-factory spinner OTIF benchmarks (`k`-anonymity + 5% bucketing), creating a defensible data moat.

---

## 6. Measurable UN SDG Impact (Targets 9.4 & 12.5)

| UN SDG Target | Mechanism in Product | Formula / Verification | Projected Impact (At 40 Factories / Year) |
| :--- | :--- | :--- | :--- |
| **SDG 9.4** *(Upgrade industrial infrastructure & clean tech)* | Early yarn-deficit detection + buyer-approved Mill C switch prevents emergency air-freight on Chattogram–EU routes. | `tonnes × km × (602 - 14) / 1,000,000` (GLEC v3.2 / DEFRA air vs. ocean differential). Single `PO #409` (`2.5t × 7,500km`) avoids **11.025 tCO₂e**. | If each factory avoids just **4 air-freight events/year**, 40 factories avoid **~1,764 tonnes CO₂e/year** and **~$4.1M/year** in wasted freight penalties. |
| **SDG 12.5** *(Substantially reduce industrial waste)* | MOQ buffer reallocation (`POST /api/v1/switch/reallocate`) redirects surplus mill yarn lots onto compatible secondary POs (`PO #412`) instead of abandoning deadstock. | Tracked atomically in `SwitchDecision.reallocated_kg` and `StockLedgerEvent`. | Redirecting `300 kg/month` per factory prevents **~144 tonnes/year** of deadstock cotton yarn waste across 40 factories. |
