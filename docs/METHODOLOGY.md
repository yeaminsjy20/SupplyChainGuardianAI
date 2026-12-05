# Calculation & SDG Methodology (Illustrative)

## 1. BOM & Deficit Math (`src/lib/calc.ts`)
- `bomRequired(qty, gramsPerUnit, wastagePct)`:
  `Math.round((qty * gramsPerUnit * (1 + wastagePct / 100)) / 1000)` kg
  *(Note: For PO #409, 10,000 shirts × 220 g/shirt incl. wastage = 2,200 kg; with base 200 g/shirt and 10% wastage, `10000 * 200 * 1.10 / 1000 = 2200` kg.)*
- `deficit(required, free)`:
  `Math.max(0, required - free)` kg

## 2. Switch Optimizer
- `switchNetSavings(airFreight, millPremium, udFee)`:
  `airFreight - millPremium - udFee`
  Default PO #409: `$28,000 - $1,850 - $350 = $25,800`.
- `feasibility(udDays, daysToCutoff, deficit, moq)`:
  - If `udDays > daysToCutoff` → infeasible (`UD amendment misses vessel cut-off`).
  - If `deficit < moq` → feasible with deadstock warning (`deficit < Mill C MOQ`).

## 3. Emissions Avoided (SDG 9.4 / 12.5)
- `co2eAvoided(tonnes, km)`:
  `tonnes * km * (602 - 14) / 1_000_000` (tonnes CO₂e)
  Based on illustrative GLEC v3.2 / DEFRA air freight (~602 g CO₂e/t·km) vs. ocean freight (~14 g CO₂e/t·km) emission factor differential.
