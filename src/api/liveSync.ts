import type { ApprovalDraft, ApprovalStatus } from '../data/approvals';
import { PO409_BOM, type BomItem } from '../data/bom';
import type { PurchaseOrder, POStatus, RiskLevel } from '../data/pos';
import type { SupplierProfile } from '../data/suppliers';
import { SUPPLIERS } from '../data/suppliers';
import type { UserRole } from '../i18n';
import {
  getBom,
  listApprovals,
  listStockAdjustments,
  getDashboard,
  getPos,
  getSuppliers,
} from './client';
import type {
  ApprovalDraftApi,
  BomResponse,
  DashboardResponse,
  FactoryPo,
  BuyingHousePo,
  StockLedgerEventApi,
  SuppliersResponse,
} from './types';
import { isBuyingHousePo } from './types';

const PO_STATUSES: POStatus[] = ['At Risk', 'In Production', 'Yarn Pending', 'Ready to Ship', 'Cut-Off Watch'];
const RISKS: RiskLevel[] = ['critical', 'warning', 'healthy'];
const APPROVAL_STATUSES: ApprovalStatus[] = [
  'Pending',
  'Submitted for MD',
  'Approved',
  'Rejected',
  'Changes Requested',
];

export interface LiveSnapshot {
  pos: PurchaseOrder[];
  bomByPo: Record<string, BomItem[]>;
  approvals: ApprovalDraft[];
  approvalVersions: Record<string, number>;
  pendingStockAdjustments: StockLedgerEventApi[];
  deficitKg: number;
  suppliers: SupplierProfile[];
  featureImportance: { feature: string; weightPct: number }[];
  modelNote: string;
  syntheticDemoCohort: boolean;
}

function asStatus(value: string): POStatus {
  return PO_STATUSES.includes(value as POStatus) ? (value as POStatus) : 'At Risk';
}

function asRisk(value: string): RiskLevel {
  return RISKS.includes(value as RiskLevel) ? (value as RiskLevel) : 'warning';
}

function asApprovalStatus(value: string): ApprovalStatus {
  return APPROVAL_STATUSES.includes(value as ApprovalStatus) ? (value as ApprovalStatus) : 'Pending';
}

export function mapPurchaseOrders(rows: Array<FactoryPo | BuyingHousePo>): PurchaseOrder[] {
  return rows.map((po) => ({
    id: po.id,
    poNumber: po.po_number,
    style: po.style,
    buyerCode: po.buyer_code,
    qty: po.qty,
    etd: po.etd,
    daysToCutoff: po.days_to_cutoff,
    vesselName: po.vessel_name,
    bomReadinessPct: po.bom_readiness_pct,
    status: asStatus(po.status),
    risk: asRisk(po.risk),
    airFreightRiskUsd: isBuyingHousePo(po) ? 0 : po.air_freight_risk_usd,
    unitPriceUsd: isBuyingHousePo(po) ? 0 : po.unit_price_usd,
    cmCostUsd: isBuyingHousePo(po) ? 0 : po.cm_cost_usd,
    supplierName: po.supplier_name,
    notes: po.notes,
  }));
}

export function mergeBom(poNumber: string, response: BomResponse, fallback: BomItem[]): BomItem[] {
  return response.items.map((item) => {
    const known = fallback.find((row) => row.id === item.id);
    return {
      id: item.id,
      poNumber,
      material: item.material,
      spec: item.spec ?? known?.spec ?? item.material,
      unit: item.unit === 'pcs' ? 'pcs' : 'kg',
      isYarn: item.is_yarn ?? known?.isYarn ?? item.unit === 'kg',
      poQty: item.po_qty ?? known?.poQty ?? item.required,
      gramsPerUnit: item.grams_per_unit ?? known?.gramsPerUnit,
      defaultWastagePct: item.wastage_pct ?? known?.defaultWastagePct ?? 10,
      fixedRequired: known?.fixedRequired ?? (item.unit === 'pcs' ? item.required : undefined),
      onHand: item.on_hand,
      allocated: item.allocated,
      inventoryRev: item.inventory_rev ?? known?.inventoryRev ?? 0,
      pendingAdjustments: item.pending_adjustments ?? 0,
      unitPriceUsd: item.unit_price_usd,
      cmImpactUsd: item.cm_impact_usd,
    };
  });
}

export function mapApprovals(rows: ApprovalDraftApi[]): {
  approvals: ApprovalDraft[];
  versions: Record<string, number>;
} {
  const versions: Record<string, number> = {};
  const approvals = rows.map((row) => {
    versions[row.id] = row.version;
    const category =
      row.category === 'UD Amendment' || row.category === 'Supplier PO'
        ? row.category
        : 'Buyer Mill-Waiver';
    return {
      id: row.id,
      title: row.title,
      category,
      poNumber: row.po_number,
      buyerCode: row.buyer_code,
      recipient: row.recipient,
      status: asApprovalStatus(row.status),
      subject: row.subject,
      body: row.body,
      financialSummary: row.financial_summary,
      buyingHouseSummary: 'Zero unit price change to buyer; vessel cut-off protected.',
      requiresPriceMasking: row.requires_price_masking,
      requiresMdApproval: row.requires_md_approval,
      lockedAt: row.locked_at ?? undefined,
    } satisfies ApprovalDraft;
  });
  return { approvals, versions };
}

function mapSuppliers(response: SuppliersResponse): SupplierProfile[] {
  return response.suppliers.map((supplier) => {
    const known = SUPPLIERS.find((row) => row.id === supplier.id);
    if ('privacy_masked' in supplier) {
      return {
        id: supplier.id,
        name: supplier.name,
        location: supplier.location,
        specialty: supplier.specialty,
        riskScore: 0,
        riskLevel: asRisk(supplier.risk_level),
        onTimePct: 0,
        lateDeliveriesNote: 'Hidden by factory privacy policy',
        projectedSlippageDays: 0,
        buyerApproved: supplier.buyer_approved,
        udLeadTimeDays: 0,
        moqKg: 0,
        ruleBasedFallback: false,
        sparkline: [],
      };
    }
    return {
      id: supplier.id,
      name: supplier.name,
      location: supplier.location,
      specialty: supplier.specialty,
      riskScore: supplier.risk_score,
      riskLevel: asRisk(supplier.risk_level),
      onTimePct: supplier.on_time_pct,
      lateDeliveriesNote: known?.lateDeliveriesNote ?? `${supplier.on_time_pct}% on-time`,
      projectedSlippageDays: known?.projectedSlippageDays ?? 0,
      buyerApproved: supplier.buyer_approved,
      udLeadTimeDays: supplier.ud_lead_time_days,
      moqKg: supplier.moq_kg,
      ruleBasedFallback: supplier.rule_based_fallback,
      fallbackReason: supplier.rule_based_fallback
        ? 'Fewer than 60 days or fewer than 5 deliveries. Rule fallback is active.'
        : undefined,
      sparkline: [],
    };
  });
}

function yarnOnHandFromDeficit(deficitKg: number, fallback: BomItem[]): BomItem[] {
  const required = 2200;
  const free = Math.max(0, required - deficitKg);
  return fallback.map((item) =>
    item.isYarn ? { ...item, onHand: free + item.allocated } : { ...item },
  );
}

export async function loadLiveSnapshot(
  role: UserRole,
  currentBom: BomItem[],
  selectedPoNumber = 'PO #409',
): Promise<LiveSnapshot | null> {
  const [posResult, dashboardResult, suppliersResult] = await Promise.all([
    getPos(),
    getDashboard(),
    getSuppliers(),
  ]);
  if (!posResult.ok || !dashboardResult.ok || !suppliersResult.ok) return null;

  const dashboard: DashboardResponse = dashboardResult.body;
  const bomByPo: Record<string, BomItem[]> = {};
  if (role !== 'Buying House') {
    const targetPo = selectedPoNumber || 'PO #409';
    const bomResult = await getBom(targetPo);
    if (bomResult.ok && bomResult.body.items.length > 0) {
      bomByPo[targetPo] = mergeBom(targetPo, bomResult.body, targetPo === 'PO #409' && currentBom.length ? currentBom : PO409_BOM);
    }
    if (targetPo !== 'PO #409') {
      const bom409 = await getBom('PO #409');
      if (bom409.ok && bom409.body.items.length > 0) {
        bomByPo['PO #409'] = mergeBom('PO #409', bom409.body, currentBom.length ? currentBom : PO409_BOM);
      }
    }
  } else {
    bomByPo['PO #409'] = yarnOnHandFromDeficit(dashboard.yarn_deficit_kg, currentBom.length ? currentBom : PO409_BOM);
  }

  let approvals: ApprovalDraft[] = [];
  let approvalVersions: Record<string, number> = {};
  let pendingStockAdjustments: StockLedgerEventApi[] = [];
  if (role !== 'Buying House') {
    const [approvalResult, adjResult] = await Promise.all([
      listApprovals(),
      listStockAdjustments('pending_approval'),
    ]);
    if (!approvalResult.ok) return null;
    const mapped = mapApprovals(approvalResult.body.approvals);
    approvals = mapped.approvals;
    approvalVersions = mapped.versions;
    if (adjResult.ok) {
      pendingStockAdjustments = adjResult.body.adjustments;
    }
  }

  const metrics = suppliersResult.body.metrics;
  const isSynthetic =
    Boolean(suppliersResult.body.synthetic_demo_cohort) ||
    Boolean(metrics?.synthetic_demo_cohort) ||
    suppliersResult.body.data_source === 'synthetic_demo_history';
  const modelNote = metrics
    ? `${isSynthetic ? 'synthetic demo cohort' : suppliersResult.body.data_source ?? 'supplier history'} · metrics sufficient: ${metrics.sufficient ? 'yes' : 'no'}`
    : suppliersResult.body.model_engine;

  return {
    pos: mapPurchaseOrders(posResult.body as Array<FactoryPo | BuyingHousePo>),
    bomByPo,
    approvals,
    approvalVersions,
    pendingStockAdjustments,
    deficitKg: dashboard.yarn_deficit_kg,
    suppliers: mapSuppliers(suppliersResult.body),
    featureImportance: suppliersResult.body.feature_importance,
    modelNote,
    syntheticDemoCohort: isSynthetic,
  };
}
