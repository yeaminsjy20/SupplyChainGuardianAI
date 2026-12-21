export interface BomItem {
  id: string;
  poNumber: string;
  material: string;
  spec: string;
  unit: 'kg' | 'pcs';
  isYarn: boolean;
  poQty: number;
  gramsPerUnit?: number;
  defaultWastagePct: number;
  fixedRequired?: number;
  onHand: number;
  allocated: number;
  inventoryRev?: number;
  pendingAdjustments?: number;
  unitPriceUsd: number;
  cmImpactUsd: number;
}

export const PO409_BOM: BomItem[] = [
  {
    id: 'bom-yarn',
    poNumber: 'PO #409',
    material: 'Combed Cotton Yarn (30s)',
    spec: '180 GSM · 200 g base + wastage (~220 g/shirt)',
    unit: 'kg',
    isYarn: true,
    poQty: 10000,
    gramsPerUnit: 200,
    defaultWastagePct: 10,
    onHand: 1400,
    allocated: 600,
    unitPriceUsd: 3.2,
    cmImpactUsd: 0.42,
  },
  {
    id: 'bom-zipper',
    poNumber: 'PO #409',
    material: 'Zipper (#5 Nylon Neck Trim)',
    spec: 'DTM Black · YKK Spec',
    unit: 'pcs',
    isYarn: false,
    poQty: 10000,
    defaultWastagePct: 2,
    fixedRequired: 10200,
    onHand: 11500,
    allocated: 1200,
    unitPriceUsd: 0.18,
    cmImpactUsd: 0.08,
  },
  {
    id: 'bom-button',
    poNumber: 'PO #409',
    material: 'Button (18L Recycled Resin)',
    spec: '2-hole matte finish (spare pack)',
    unit: 'pcs',
    isYarn: false,
    poQty: 10000,
    defaultWastagePct: 3,
    fixedRequired: 10300,
    onHand: 12000,
    allocated: 1500,
    unitPriceUsd: 0.04,
    cmImpactUsd: 0.03,
  },
  {
    id: 'bom-label',
    poNumber: 'PO #409',
    material: 'Woven Main + Care Label',
    spec: 'Buyer-EU-07 EU Bilingual Spec',
    unit: 'pcs',
    isYarn: false,
    poQty: 10000,
    defaultWastagePct: 2,
    fixedRequired: 10200,
    onHand: 10800,
    allocated: 400,
    unitPriceUsd: 0.06,
    cmImpactUsd: 0.04,
  },
  {
    id: 'bom-polybag',
    poNumber: 'PO #409',
    material: 'Poly Bag (Recycled LDPE)',
    spec: 'Self-adhesive suffocation warning',
    unit: 'pcs',
    isYarn: false,
    poQty: 10000,
    defaultWastagePct: 2,
    fixedRequired: 10200,
    onHand: 11000,
    allocated: 800,
    unitPriceUsd: 0.05,
    cmImpactUsd: 0.02,
  },
];
