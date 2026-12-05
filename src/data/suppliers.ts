import type { RiskLevel } from './pos';

export interface SupplierProfile {
  id: string;
  name: string;
  location: string;
  specialty: string;
  riskScore: number;
  riskLevel: RiskLevel;
  onTimePct: number;
  lateDeliveriesNote: string;
  projectedSlippageDays: number;
  buyerApproved: boolean;
  udLeadTimeDays: number;
  moqKg: number;
  ruleBasedFallback?: boolean;
  fallbackReason?: string;
  sparkline: { wk: string; onTime: number }[];
}

export const SUPPLIERS: SupplierProfile[] = [
  {
    id: 'mill-a',
    name: 'Mill A (Narayanganj Spinners)',
    location: 'Narayanganj',
    specialty: 'Combed Cotton Yarn 24s–30s',
    riskScore: 0.24,
    riskLevel: 'healthy',
    onTimePct: 94,
    lateDeliveriesNote: '1 of last 12 deliveries minor delay (+1d)',
    projectedSlippageDays: 0,
    buyerApproved: true,
    udLeadTimeDays: 3,
    moqKg: 1000,
    sparkline: [
      { wk: 'W1', onTime: 92 },
      { wk: 'W2', onTime: 95 },
      { wk: 'W3', onTime: 91 },
      { wk: 'W4', onTime: 94 },
      { wk: 'W5', onTime: 96 },
      { wk: 'W6', onTime: 94 },
    ],
  },
  {
    id: 'supplier-b',
    name: 'Supplier B (Gazipur)',
    location: 'Gazipur',
    specialty: '30s Combed Cotton & Piqué Yarn',
    riskScore: 0.84,
    riskLevel: 'critical',
    onTimePct: 33,
    lateDeliveriesNote: '4 of last 6 deliveries late',
    projectedSlippageDays: 5,
    buyerApproved: true,
    udLeadTimeDays: 4,
    moqKg: 1200,
    sparkline: [
      { wk: 'W1', onTime: 78 },
      { wk: 'W2', onTime: 65 },
      { wk: 'W3', onTime: 50 },
      { wk: 'W4', onTime: 42 },
      { wk: 'W5', onTime: 35 },
      { wk: 'W6', onTime: 33 },
    ],
  },
  {
    id: 'mill-c',
    name: 'Mill C (Savartex Reserve)',
    location: 'Savar EPZ',
    specialty: 'Buyer-Approved Backup 30s Combed Yarn',
    riskScore: 0.19,
    riskLevel: 'healthy',
    onTimePct: 96,
    lateDeliveriesNote: '0 late in last 8 deliveries',
    projectedSlippageDays: 0,
    buyerApproved: true,
    udLeadTimeDays: 2,
    moqKg: 1500,
    sparkline: [
      { wk: 'W1', onTime: 94 },
      { wk: 'W2', onTime: 95 },
      { wk: 'W3', onTime: 97 },
      { wk: 'W4', onTime: 96 },
      { wk: 'W5', onTime: 96 },
      { wk: 'W6', onTime: 96 },
    ],
  },
  {
    id: 'dyeing-d',
    name: 'Dyeing House D',
    location: 'Ashulia',
    specialty: 'Reactive Fleece & Trim Dyeing',
    riskScore: 0.52,
    riskLevel: 'warning',
    onTimePct: 75,
    lateDeliveriesNote: 'Rule-based prior (3 deliveries logged)',
    projectedSlippageDays: 2,
    buyerApproved: false,
    udLeadTimeDays: 3,
    moqKg: 800,
    ruleBasedFallback: true,
    fallbackReason: 'Rule-based fallback active (new supplier, <60 days data)',
    sparkline: [
      { wk: 'W1', onTime: 75 },
      { wk: 'W2', onTime: 75 },
      { wk: 'W3', onTime: 70 },
      { wk: 'W4', onTime: 78 },
      { wk: 'W5', onTime: 75 },
      { wk: 'W6', onTime: 75 },
    ],
  },
];

export const FEATURE_IMPORTANCE_DATA = [
  { feature: 'Lead-time variance', weightPct: 38 },
  { feature: 'Recent lateness (last 6)', weightPct: 31 },
  { feature: 'PO size vs capacity', weightPct: 19 },
  { feature: 'Monsoon / peak season', weightPct: 12 },
];

export const OTIF_12W_TREND = [
  { week: 'W1', otif: 81, target: 95 },
  { week: 'W2', otif: 83, target: 95 },
  { week: 'W3', otif: 80, target: 95 },
  { week: 'W4', otif: 82, target: 95 },
  { week: 'W5', otif: 84, target: 95 },
  { week: 'W6', otif: 83, target: 95 },
  { week: 'W7', otif: 85, target: 95 },
  { week: 'W8', otif: 82, target: 95 },
  { week: 'W9', otif: 84, target: 95 },
  { week: 'W10', otif: 87, target: 95 },
  { week: 'W11', otif: 85, target: 95 },
  { week: 'W12', otif: 86, target: 95 },
];

export const SUPPLIER_RISK_DISTRIBUTION = [
  { name: 'Low Risk', value: 14, color: '#22C55E' },
  { name: 'Watchlist', value: 6, color: '#F59E0B' },
  { name: 'Critical', value: 4, color: '#EF4444' },
];
