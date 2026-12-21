import React, { createContext, useContext, useReducer, useCallback, useEffect } from 'react';
import { i18n, type Language, type UserRole, type TranslationDict } from '../i18n';
import { ACTIVE_POS, type PurchaseOrder } from '../data/pos';
import { PO409_BOM, type BomItem } from '../data/bom';
import {
  INITIAL_APPROVAL_DRAFTS,
  INITIAL_AUDIT_LOG,
  type ApprovalDraft,
  type ApprovalStatus,
  type AuditLogEntry,
} from '../data/approvals';
import { bomRequired, co2eAvoided, deficit, feasibility, formatCurrency, switchNetSavings } from '../lib/calc';
import type { SupplierProfile } from '../data/suppliers';
import { loadLiveSnapshot, type LiveSnapshot } from '../api/liveSync';
import { demoSwitch } from '../api/client';
import type { StockLedgerEventApi, StockReasonCode } from '../api/types';

export const BUYING_HOUSE_BUYER_SCOPE = 'Buyer-EU-07';
const UI_PREFS_KEY = 'scg_ui_prefs_v1';

export interface SwitchInputs {
  deficitKg: number;
  airFreightUsd: number;
  millPremiumUsd: number;
  udFeeUsd: number;
  udDays: number;
  daysToCutoff: number;
  moqKg: number;
  partialAirFreight: boolean;
  tonnes: number;
  km: number;
}

export interface LedgerEntry {
  id: string;
  challanNo: string;
  supplier: string;
  poRef: string;
  material: string;
  qty: number;
  unit: string;
  totalUsd: number;
  verifiedAt: string;
}

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant: 'success' | 'warning' | 'error' | 'info';
}

interface AppState {
  language: Language;
  role: UserRole;
  buyerScope: string | null;
  sidebarCollapsed: boolean;
  mobileDrawerOpen: boolean;
  recommendedBannerDismissed: boolean;
  pos: PurchaseOrder[];
  selectedPoNumber: string;
  bomByPo: Record<string, BomItem[]>;
  wastagePctByPo: Record<string, number>;
  pendingStockAdjustments: StockLedgerEventApi[];
  localStockLedger: StockLedgerEventApi[];
  moqAllocatedToPo412: boolean;
  switchInputs: SwitchInputs;
  approvals: ApprovalDraft[];
  auditLog: AuditLogEntry[];
  ledgerRows: LedgerEntry[];
  toasts: ToastMessage[];
  apiMode: 'live' | 'offline';
  savedDecisionId: string | null;
  approvalVersions: Record<string, number>;
  liveSuppliers: SupplierProfile[] | null;
  liveFeatureImportance: { feature: string; weightPct: number }[] | null;
  modelNote: string | null;
  syntheticDemoCohort: boolean;
}

export const DEFAULT_SWITCH_INPUTS: SwitchInputs = {
  deficitKg: 1400,
  airFreightUsd: 28000,
  millPremiumUsd: 1850,
  udFeeUsd: 350,
  udDays: 2,
  daysToCutoff: 9,
  moqKg: 1500,
  partialAirFreight: false,
  tonnes: 2.5,
  km: 7500,
};

function loadUiPrefs(): { language: Language; sidebarCollapsed: boolean } {
  try {
    const raw = window.localStorage.getItem(UI_PREFS_KEY);
    if (!raw) return { language: 'en', sidebarCollapsed: false };
    const parsed = JSON.parse(raw);
    return {
      language: parsed.language === 'bn' ? 'bn' : 'en',
      sidebarCollapsed: Boolean(parsed.sidebarCollapsed),
    };
  } catch {
    return { language: 'en', sidebarCollapsed: false };
  }
}

function buildInitialState(prefs?: { language: Language; sidebarCollapsed: boolean }): AppState {
  const ui = prefs ?? loadUiPrefs();
  return {
    language: ui.language,
    role: 'Merchandiser',
    buyerScope: null,
    sidebarCollapsed: ui.sidebarCollapsed,
    mobileDrawerOpen: false,
    recommendedBannerDismissed: false,
    pos: ACTIVE_POS.map((p) => ({ ...p })),
    selectedPoNumber: 'PO #409',
    bomByPo: {
      'PO #409': PO409_BOM.map((item) => ({ ...item })),
    },
    wastagePctByPo: { 'PO #409': 10 },
    pendingStockAdjustments: [],
    localStockLedger: [],
    moqAllocatedToPo412: false,
    switchInputs: { ...DEFAULT_SWITCH_INPUTS },
    approvals: INITIAL_APPROVAL_DRAFTS.map((d) => ({ ...d })),
    auditLog: INITIAL_AUDIT_LOG.map((l) => ({ ...l })),
    ledgerRows: [],
    toasts: [],
    apiMode: 'offline',
    savedDecisionId: null,
    approvalVersions: {},
    liveSuppliers: null,
    liveFeatureImportance: null,
    modelNote: null,
    syntheticDemoCohort: true,
  };
}

type Action =
  | { type: 'SET_LANGUAGE'; payload: Language }
  | { type: 'TOGGLE_LANGUAGE' }
  | { type: 'SET_ROLE'; payload: UserRole }
  | { type: 'SET_API_MODE'; payload: 'live' | 'offline' }
  | { type: 'TOGGLE_SIDEBAR' }
  | { type: 'SET_MOBILE_DRAWER'; payload: boolean }
  | { type: 'DISMISS_RECOMMENDED_BANNER' }
  | { type: 'SET_SELECTED_PO'; payload: string }
  | { type: 'SET_WASTAGE_PCT'; payload: { poNumber: string; wastagePct: number } }
  | {
      type: 'ADJUST_STOCK_OFFLINE';
      payload: {
        poNumber: string;
        itemId: string;
        mode: 'delta' | 'set';
        qty: number;
        reasonCode: StockReasonCode;
        note: string;
      };
    }
  | {
      type: 'DECIDE_STOCK_ADJUSTMENT_OFFLINE';
      payload: { eventId: string; decision: 'approve' | 'reject' };
    }
  | { type: 'UPDATE_SWITCH_INPUTS'; payload: Partial<SwitchInputs> }
  | { type: 'RESET_SWITCH_INPUTS' }
  | { type: 'GENERATE_APPROVALS_FROM_SWITCH' }
  | { type: 'MOQ_REALLOCATE'; payload: { bufferKg: number; targetPo: string } }
  | {
      type: 'UPDATE_APPROVAL_DRAFT';
      payload: { id: string; subject?: string; body?: string; status?: ApprovalStatus };
    }
  | { type: 'ADD_AUDIT_LOG'; payload: Omit<AuditLogEntry, 'id' | 'timestamp'> }
  | { type: 'ADD_LEDGER_ROW'; payload: Omit<LedgerEntry, 'id' | 'verifiedAt'> }
  | { type: 'RECORD_LEDGER_ROW'; payload: Omit<LedgerEntry, 'id' | 'verifiedAt'> }
  | { type: 'SET_SAVED_DECISION'; payload: string | null }
  | { type: 'HYDRATE_LIVE'; payload: LiveSnapshot }
  | { type: 'ADD_TOAST'; payload: ToastMessage }
  | { type: 'DISMISS_TOAST'; payload: string }
  | { type: 'RESET_DEMO' };

function nowStamp(): string {
  const d = new Date();
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  const hh = String(d.getHours()).padStart(2, '0');
  const min = String(d.getMinutes()).padStart(2, '0');
  return `${yyyy}-${mm}-${dd} ${hh}:${min}`;
}

function makeShortHash(seed: string): string {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, '0') + Math.abs(seed.length * 9973).toString(16).slice(0, 8);
}

function makeId(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

function computePo409YarnDeficit(bom: BomItem[], wastagePct: number): { required: number; free: number; def: number } {
  const yarn = bom.find((b) => b.isYarn);
  if (!yarn || !yarn.gramsPerUnit) return { required: 2200, free: 800, def: 1400 };
  const required = bomRequired(yarn.poQty, yarn.gramsPerUnit, wastagePct);
  const free = Math.max(0, yarn.onHand - yarn.allocated);
  return { required, free, def: deficit(required, free) };
}

function appReducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case 'SET_LANGUAGE':
      return { ...state, language: action.payload };
    case 'TOGGLE_LANGUAGE':
      return { ...state, language: state.language === 'en' ? 'bn' : 'en' };
    case 'SET_ROLE': {
      const nextRole = action.payload;
      const restoreOfflineDrafts =
        state.role === 'Buying House' && nextRole !== 'Buying House' && state.approvals.length === 0;
      return {
        ...state,
        role: nextRole,
        buyerScope: nextRole === 'Buying House' ? BUYING_HOUSE_BUYER_SCOPE : null,
        approvals:
          nextRole === 'Buying House'
            ? []
            : restoreOfflineDrafts
              ? INITIAL_APPROVAL_DRAFTS.map((draft) => ({ ...draft }))
              : state.approvals,
        liveSuppliers: null,
        pos: state.pos.map((po) =>
          nextRole === 'Buying House'
            ? { ...po, airFreightRiskUsd: 0, unitPriceUsd: 0, cmCostUsd: 0 }
            : po,
        ),
      };
    }
    case 'SET_API_MODE':
      return { ...state, apiMode: action.payload };
    case 'TOGGLE_SIDEBAR':
      return { ...state, sidebarCollapsed: !state.sidebarCollapsed };
    case 'SET_MOBILE_DRAWER':
      return { ...state, mobileDrawerOpen: action.payload };
    case 'DISMISS_RECOMMENDED_BANNER':
      return { ...state, recommendedBannerDismissed: true };

    case 'SET_SELECTED_PO':
      return { ...state, selectedPoNumber: action.payload };

    case 'ADJUST_STOCK_OFFLINE': {
      const { poNumber, itemId, mode, qty, reasonCode, note } = action.payload;
      const bom = state.bomByPo[poNumber] ?? (poNumber === 'PO #409' ? PO409_BOM : []);
      const item = bom.find((b) => b.id === itemId);
      if (!item) return state;
      const before = item.onHand;
      const delta = mode === 'delta' ? Math.round(qty) : Math.round(qty) - before;
      const after = before + delta;
      if (delta === 0 || after < item.allocated) return state;
      const w = state.wastagePctByPo[poNumber] ?? item.defaultWastagePct;
      const required =
        item.isYarn && item.gramsPerUnit
          ? bomRequired(item.poQty, item.gramsPerUnit, w)
          : item.fixedRequired ?? Math.round(item.poQty * (1 + item.defaultWastagePct / 100));
      const cap = Math.min(200, Math.ceil(0.05 * Math.max(1, required)));
      const needsMd = state.role !== 'Factory MD' && !(delta > 0 && delta <= cap);
      const stamp = nowStamp();
      const ev: StockLedgerEventApi = {
        id: makeId('ev'),
        bom_item_id: item.id,
        po_number: poNumber,
        event_type: 'manual_adjustment',
        delta_qty: delta,
        unit: item.unit,
        total_usd: 0,
        actor_user_id: `demo-${state.role.toLowerCase().replace(' ', '-')}`,
        actor_role: state.role,
        reason_code: reasonCode,
        note,
        before_qty: before,
        after_qty: after,
        status: needsMd ? 'pending_approval' : 'posted',
        created_at: stamp,
      };
      if (needsMd) {
        return {
          ...state,
          pendingStockAdjustments: [ev, ...state.pendingStockAdjustments],
          localStockLedger: [ev, ...state.localStockLedger],
          bomByPo: {
            ...state.bomByPo,
            [poNumber]: bom.map((b) =>
              b.id === itemId ? { ...b, pendingAdjustments: (b.pendingAdjustments ?? 0) + 1 } : b,
            ),
          },
          auditLog: [
            {
              id: makeId('log'),
              timestamp: stamp,
              actorRole: state.role,
              action: 'Stock Adjustment Queued',
              target: `${poNumber} | ${item.material} | ${delta > 0 ? `+${delta}` : delta} ${item.unit} | ${reasonCode} | pending MD`,
              entryHash: makeShortHash(`${stamp}|adj|${item.id}|${delta}`),
            },
            ...state.auditLog,
          ],
        };
      }
      const nextBom = bom.map((b) =>
        b.id === itemId
          ? { ...b, onHand: after, inventoryRev: (b.inventoryRev ?? 0) + 1 }
          : b,
      );
      const { required: reqY, free: freeY, def: defY } = computePo409YarnDeficit(nextBom, w);
      const readinessPct = Math.min(100, Math.round((freeY / Math.max(1, reqY)) * 100));
      return {
        ...state,
        bomByPo: { ...state.bomByPo, [poNumber]: nextBom },
        localStockLedger: [ev, ...state.localStockLedger],
        switchInputs: poNumber === 'PO #409' && item.isYarn ? { ...state.switchInputs, deficitKg: defY } : state.switchInputs,
        pos: item.isYarn
          ? state.pos.map((po) =>
              po.poNumber === poNumber
                ? {
                    ...po,
                    bomReadinessPct: readinessPct,
                    risk: defY === 0 ? 'healthy' : defY <= 400 ? 'warning' : 'critical',
                    status: defY === 0 ? 'Ready to Ship' : defY <= 400 ? 'Cut-Off Watch' : 'At Risk',
                  }
                : po,
            )
          : state.pos,
        auditLog: [
          {
            id: makeId('log'),
            timestamp: stamp,
            actorRole: state.role,
            action: 'Stock Adjusted',
            target: `${poNumber} | ${item.material} | ${delta > 0 ? `+${delta}` : delta} ${item.unit} | ${reasonCode} | ${before}->${after}`,
            entryHash: makeShortHash(`${stamp}|adj|${item.id}|${delta}|posted`),
          },
          ...state.auditLog,
        ],
      };
    }

    case 'DECIDE_STOCK_ADJUSTMENT_OFFLINE': {
      if (state.role !== 'Factory MD') return state;
      const ev = state.pendingStockAdjustments.find((e) => e.id === action.payload.eventId);
      if (!ev) return state;
      const remaining = state.pendingStockAdjustments.filter((e) => e.id !== ev.id);
      const bom = state.bomByPo[ev.po_number] ?? (ev.po_number === 'PO #409' ? PO409_BOM : []);
      const stamp = nowStamp();
      if (action.payload.decision === 'reject') {
        return {
          ...state,
          pendingStockAdjustments: remaining,
          bomByPo: {
            ...state.bomByPo,
            [ev.po_number]: bom.map((b) =>
              b.id === ev.bom_item_id
                ? { ...b, pendingAdjustments: Math.max(0, (b.pendingAdjustments ?? 1) - 1) }
                : b,
            ),
          },
          localStockLedger: state.localStockLedger.map((l) =>
            l.id === ev.id ? { ...l, status: 'rejected' } : l,
          ),
          auditLog: [
            {
              id: makeId('log'),
              timestamp: stamp,
              actorRole: state.role,
              action: 'Stock Adjustment Rejected',
              target: `${ev.po_number} | ${ev.delta_qty > 0 ? `+${ev.delta_qty}` : ev.delta_qty} ${ev.unit}`,
              entryHash: makeShortHash(`${stamp}|rej|${ev.id}`),
            },
            ...state.auditLog,
          ],
        };
      }
      const nextBom = bom.map((b) =>
        b.id === ev.bom_item_id
          ? {
              ...b,
              onHand: Math.max(b.allocated, b.onHand + Math.round(ev.delta_qty)),
              inventoryRev: (b.inventoryRev ?? 0) + 1,
              pendingAdjustments: Math.max(0, (b.pendingAdjustments ?? 1) - 1),
            }
          : b,
      );
      const w = state.wastagePctByPo[ev.po_number] ?? 10;
      const { required: reqY, free: freeY, def: defY } = computePo409YarnDeficit(nextBom, w);
      const readinessPct = Math.min(100, Math.round((freeY / Math.max(1, reqY)) * 100));
      return {
        ...state,
        pendingStockAdjustments: remaining,
        bomByPo: { ...state.bomByPo, [ev.po_number]: nextBom },
        localStockLedger: state.localStockLedger.map((l) =>
          l.id === ev.id ? { ...l, status: 'posted', approved_by: 'demo-factory-md' } : l,
        ),
        switchInputs: ev.po_number === 'PO #409' ? { ...state.switchInputs, deficitKg: defY } : state.switchInputs,
        pos: state.pos.map((po) =>
          po.poNumber === ev.po_number
            ? {
                ...po,
                bomReadinessPct: readinessPct,
                risk: defY === 0 ? 'healthy' : defY <= 400 ? 'warning' : 'critical',
              }
            : po,
        ),
        auditLog: [
          {
            id: makeId('log'),
            timestamp: stamp,
            actorRole: state.role,
            action: 'Stock Adjustment Approved',
            target: `${ev.po_number} | ${ev.delta_qty > 0 ? `+${ev.delta_qty}` : ev.delta_qty} ${ev.unit}`,
            entryHash: makeShortHash(`${stamp}|app|${ev.id}`),
          },
          ...state.auditLog,
        ],
      };
    }

    case 'SET_WASTAGE_PCT': {
      const { poNumber, wastagePct } = action.payload;
      const nextWastage = { ...state.wastagePctByPo, [poNumber]: wastagePct };
      if (poNumber !== 'PO #409') {
        return { ...state, wastagePctByPo: nextWastage };
      }
      const bom = state.bomByPo['PO #409'] ?? PO409_BOM;
      const { required, free, def } = computePo409YarnDeficit(bom, wastagePct);
      const readinessPct = Math.min(100, Math.round((free / Math.max(1, required)) * 100));
      return {
        ...state,
        wastagePctByPo: nextWastage,
        switchInputs: { ...state.switchInputs, deficitKg: def },
        pos: state.pos.map((po) =>
          po.poNumber === 'PO #409' ? { ...po, bomReadinessPct: readinessPct } : po
        ),
      };
    }

    case 'UPDATE_SWITCH_INPUTS':
      return {
        ...state,
        switchInputs: { ...state.switchInputs, ...action.payload },
      };

    case 'RESET_SWITCH_INPUTS': {
      const bom = state.bomByPo['PO #409'] ?? PO409_BOM;
      const w = state.wastagePctByPo['PO #409'] ?? 10;
      const { def } = computePo409YarnDeficit(bom, w);
      return { ...state, switchInputs: { ...DEFAULT_SWITCH_INPUTS, deficitKg: def } };
    }

    case 'GENERATE_APPROVALS_FROM_SWITCH': {
      const inp = state.switchInputs;
      const effectiveAir = inp.partialAirFreight ? Math.round(inp.airFreightUsd * 0.5) : inp.airFreightUsd;
      const net = switchNetSavings(effectiveAir, inp.millPremiumUsd, inp.udFeeUsd);
      const feas = feasibility(inp.udDays, inp.daysToCutoff, inp.deficitKg, inp.moqKg);
      const orderQty = Math.max(inp.deficitKg, inp.moqKg);
      const co2 = co2eAvoided(inp.tonnes, inp.km);
      const stamp = nowStamp();

      const updatedApprovals = state.approvals.map((d) => {
        if (d.status === 'Approved' || d.status === 'Rejected') return d;
        if (d.id === 'apr-waiver') {
          return {
            ...d,
            subject: `Mill Substitution Waiver Request — PO #409 (${inp.deficitKg.toLocaleString()} kg Combed Yarn)`,
            body: `Dear Buyer-EU-07 Sourcing Team,

To protect the Chattogram vessel cut-off in ${inp.daysToCutoff} days for PO #409 (10,000 T-shirts, 180 GSM), Gazipur Knit Ltd. requests formal mill-waiver confirmation under Master Agreement §4.1 to source the ${inp.deficitKg.toLocaleString()} kg 30s combed cotton yarn shortfall from pre-approved backup Mill C (Savar EPZ).

- Quality spec: Identical 30s Combed Cotton, 180 GSM, OEKO-TEX Standard 100
- Delivery timeline: UD cleared Day ${inp.udDays}, Mill C delivered Day ${feas.millDeliveryDay} vs Day ${inp.daysToCutoff} cut-off
- Scope 3 carbon avoided: ${co2.toFixed(2)} tCO₂e (ocean freight preserved)

Please confirm waiver approval so our compliance team can finalize the UD amendment.`,
            financialSummary: `Protects ${formatCurrency(effectiveAir)} air-freight exposure; zero unit price change to buyer.`,
            buyingHouseSummary: `Zero unit price change to buyer; vessel cut-off (${inp.daysToCutoff}d) protected.`,
          };
        }
        if (d.id === 'apr-ud') {
          return {
            ...d,
            body: `Commercial Compliance Filing Summary:

- Master LC: LC-BD-EU07-8841 (Buyer-EU-07)
- PO Reference: PO #409 (10,000 pcs 180 GSM T-Shirt)
- Amendment: Reallocate ${orderQty.toLocaleString()} kg (${inp.deficitKg.toLocaleString()} kg deficit${feas.deadstockKg > 0 ? ` + ${feas.deadstockKg.toLocaleString()} kg MOQ buffer` : ''}) 30s Combed Cotton Yarn from Supplier B to Mill C (Savar EPZ)
- Processing Window: ${inp.udDays} days (Mill C delivers Day ${feas.millDeliveryDay} vs Day ${inp.daysToCutoff} cut-off)
- Statutory Fee: ${formatCurrency(inp.udFeeUsd)}`,
            financialSummary: `UD amendment fee: ${formatCurrency(inp.udFeeUsd)} · Processing window: ${inp.udDays} days.`,
          };
        }
        if (d.id === 'apr-po') {
          return {
            ...d,
            subject: `Urgent Yarn PO #409-R — ${orderQty.toLocaleString()} kg 30s Combed Cotton`,
            body: `Purchase Order Draft — Gazipur Knit Ltd.

- Supplier: Mill C (Savar EPZ) — Buyer-Approved
- Item: 30s Combed Cotton Yarn (180 GSM Spec)
- Quantity: ${orderQty.toLocaleString()} kg (covers ${inp.deficitKg.toLocaleString()} kg PO #409 deficit; Mill C MOQ ${inp.moqKg.toLocaleString()} kg)
- Mill Premium vs baseline: +${formatCurrency(inp.millPremiumUsd)} total lot
- Delivery SLA: Day ${feas.millDeliveryDay} (48h post-UD confirmation) to Gazipur Knit Store A
- Net factory savings vs air freight: ${formatCurrency(net)}`,
            financialSummary: `Mill C premium +${formatCurrency(inp.millPremiumUsd)} + UD ${formatCurrency(inp.udFeeUsd)} vs ${formatCurrency(effectiveAir)} air freight = ${formatCurrency(net)} net savings.`,
          };
        }
        return d;
      });

      const entry: AuditLogEntry = {
        id: makeId('log'),
        timestamp: stamp,
        actorRole: state.role,
        action: 'Drafts Regenerated',
        target: `PO #409 Switch Package (${orderQty.toLocaleString()} kg · Net ${formatCurrency(net)})`,
        entryHash: makeShortHash(`${stamp}|${state.role}|${orderQty}|${net}`),
      };
      return {
        ...state,
        approvals: updatedApprovals,
        auditLog: [entry, ...state.auditLog],
      };
    }

    case 'MOQ_REALLOCATE': {
      const { bufferKg, targetPo } = action.payload;
      if (state.moqAllocatedToPo412) return state;
      const stamp = nowStamp();
      const entry: AuditLogEntry = {
        id: makeId('log'),
        timestamp: stamp,
        actorRole: state.role,
        action: 'MOQ Buffer Reallocated',
        target: `+${bufferKg} kg Mill C reserve allocated to ${targetPo} (zero deadstock)`,
        entryHash: makeShortHash(`${stamp}|moq|${bufferKg}|${targetPo}`),
      };
      return {
        ...state,
        moqAllocatedToPo412: true,
        pos: state.pos.map((po) =>
          po.poNumber === targetPo
            ? {
                ...po,
                bomReadinessPct: Math.min(100, po.bomReadinessPct + 14),
                risk: 'warning' as const,
                status: 'In Production' as const,
              }
            : po
        ),
        auditLog: [entry, ...state.auditLog],
      };
    }

    case 'UPDATE_APPROVAL_DRAFT': {
      const target = state.approvals.find((d) => d.id === action.payload.id);
      if (!target) return state;
      // Lock approved/rejected drafts against post-signoff tampering
      if (target.status === 'Approved' || target.status === 'Rejected') {
        return state;
      }
      const nextStatus = action.payload.status ?? target.status;
      const lockedAt =
        nextStatus === 'Approved' || nextStatus === 'Rejected' ? nowStamp() : target.lockedAt;

      const nextApprovals = state.approvals.map((draft) =>
        draft.id === action.payload.id
          ? {
              ...draft,
              ...(action.payload.subject !== undefined ? { subject: action.payload.subject } : {}),
              ...(action.payload.body !== undefined ? { body: action.payload.body } : {}),
              status: nextStatus,
              lockedAt,
            }
          : draft
      );

      // If Mill C PO #409-R is Approved by Factory MD, reflect mitigated air-freight risk on PO #409
      const nextPos =
        action.payload.id === 'apr-po' && nextStatus === 'Approved'
          ? state.pos.map((po) =>
              po.poNumber === 'PO #409'
                ? {
                    ...po,
                    risk: 'healthy' as const,
                    status: 'In Production' as const,
                    airFreightRiskUsd: 0,
                  }
                : po
            )
          : state.pos;

      return {
        ...state,
        approvals: nextApprovals,
        pos: nextPos,
      };
    }

    case 'ADD_AUDIT_LOG': {
      const stamp = nowStamp();
      const prevHash = state.auditLog[0]?.entryHash ?? 'genesis';
      const entryHash = makeShortHash(`${prevHash}|${stamp}|${action.payload.actorRole}|${action.payload.action}|${action.payload.target}`);
      return {
        ...state,
        auditLog: [
          {
            id: makeId('log'),
            timestamp: stamp,
            entryHash,
            ...action.payload,
          },
          ...state.auditLog,
        ],
      };
    }

    case 'ADD_LEDGER_ROW': {
      // Idempotency / replay guard: prevent duplicate challanNo commit
      if (state.ledgerRows.some((r) => r.challanNo === action.payload.challanNo)) {
        return state;
      }
      const stamp = nowStamp();
      const newEntry: LedgerEntry = {
        id: makeId('led'),
        verifiedAt: stamp,
        ...action.payload,
      };

      // Closed-loop update to PO #409 BOM, PO readiness, and Switch deficit
      let nextBomByPo = state.bomByPo;
      let nextPos = state.pos;
      let nextSwitch = state.switchInputs;

      if (action.payload.poRef === 'PO #409' && action.payload.unit === 'kg') {
        const curBom = state.bomByPo['PO #409'] ?? PO409_BOM;
        const updatedBom = curBom.map((item) =>
          item.isYarn ? { ...item, onHand: item.onHand + action.payload.qty } : item
        );
        nextBomByPo = { ...state.bomByPo, 'PO #409': updatedBom };
        const w = state.wastagePctByPo['PO #409'] ?? 10;
        const { required, free, def } = computePo409YarnDeficit(updatedBom, w);
        const readinessPct = Math.min(100, Math.round((free / Math.max(1, required)) * 100));
        nextSwitch = { ...state.switchInputs, deficitKg: def };
        nextPos = state.pos.map((po) =>
          po.poNumber === 'PO #409'
            ? {
                ...po,
                bomReadinessPct: readinessPct,
                risk: (def === 0 ? 'healthy' : def <= 400 ? 'warning' : 'critical') as PurchaseOrder['risk'],
                status: (def === 0 ? 'In Production' : po.status) as PurchaseOrder['status'],
              }
            : po
        );
      }

      const prevHash = state.auditLog[0]?.entryHash ?? 'genesis';
      const auditEntry: AuditLogEntry = {
        id: makeId('log'),
        timestamp: stamp,
        actorRole: state.role,
        action: 'Challan Committed',
        target: `${action.payload.challanNo} (+${action.payload.qty.toLocaleString()} ${action.payload.unit} to ${action.payload.poRef})`,
        entryHash: makeShortHash(`${prevHash}|${stamp}|${action.payload.challanNo}|${action.payload.qty}`),
      };

      return {
        ...state,
        bomByPo: nextBomByPo,
        pos: nextPos,
        switchInputs: nextSwitch,
        ledgerRows: [newEntry, ...state.ledgerRows],
        auditLog: [auditEntry, ...state.auditLog],
      };
    }

    case 'ADD_TOAST':
      return {
        ...state,
        toasts: [...state.toasts.slice(-3), action.payload],
      };
    case 'DISMISS_TOAST':
      return {
        ...state,
        toasts: state.toasts.filter((t) => t.id !== action.payload),
      };
    case 'RECORD_LEDGER_ROW': {
      if (state.ledgerRows.some((row) => row.challanNo === action.payload.challanNo)) return state;
      return {
        ...state,
        ledgerRows: [
          { ...action.payload, id: makeId('led'), verifiedAt: nowStamp() },
          ...state.ledgerRows,
        ],
      };
    }
    case 'SET_SAVED_DECISION':
      return { ...state, savedDecisionId: action.payload };
    case 'HYDRATE_LIVE': {
      const snap = action.payload;
      return {
        ...state,
        apiMode: 'live',
        pos: snap.pos,
        bomByPo: { ...state.bomByPo, ...snap.bomByPo },
        approvals: snap.approvals,
        approvalVersions: snap.approvalVersions,
        pendingStockAdjustments: snap.pendingStockAdjustments,
        switchInputs: { ...state.switchInputs, deficitKg: snap.deficitKg },
        liveSuppliers: snap.suppliers,
        liveFeatureImportance: snap.featureImportance,
        modelNote: snap.modelNote,
        syntheticDemoCohort: snap.syntheticDemoCohort,
      };
    }
    case 'RESET_DEMO':
      return buildInitialState({ language: state.language, sidebarCollapsed: state.sidebarCollapsed });
    default:
      return state;
  }
}

interface AppContextValue {
  state: AppState;
  dispatch: React.Dispatch<Action>;
  t: TranslationDict;
  isBuyingHouse: boolean;
  isFactoryMd: boolean;
  pushToast: (toast: Omit<ToastMessage, 'id'>) => void;
  refreshLive: () => Promise<boolean>;
}

const AppContext = createContext<AppContextValue | null>(null);

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [state, dispatch] = useReducer(appReducer, undefined, () => buildInitialState());

  // Sync <html lang="..."> and persist ONLY non-sensitive UI preferences
  useEffect(() => {
    document.documentElement.lang = state.language;
    try {
      window.localStorage.setItem(
        UI_PREFS_KEY,
        JSON.stringify({
          language: state.language,
          sidebarCollapsed: state.sidebarCollapsed,
        })
      );
    } catch {
      // ignore storage quota errors
    }
  }, [state.language, state.sidebarCollapsed]);

  const roleRef = React.useRef(state.role);
  const bomRef = React.useRef(state.bomByPo);
  const selectedPoRef = React.useRef(state.selectedPoNumber);
  roleRef.current = state.role;
  bomRef.current = state.bomByPo;
  selectedPoRef.current = state.selectedPoNumber;

  const refreshLive = useCallback(async () => {
    const login = await demoSwitch(roleRef.current);
    if (!login.ok) {
      dispatch({ type: 'SET_API_MODE', payload: 'offline' });
      return false;
    }
    const snapshot = await loadLiveSnapshot(
      roleRef.current,
      bomRef.current[selectedPoRef.current] ?? bomRef.current['PO #409'] ?? [],
      selectedPoRef.current,
    );
    if (!snapshot) {
      dispatch({ type: 'SET_API_MODE', payload: 'offline' });
      return false;
    }
    dispatch({ type: 'HYDRATE_LIVE', payload: snapshot });
    return true;
  }, []);

  const pushToast = useCallback((toast: Omit<ToastMessage, 'id'>) => {
    const id = makeId('toast');
    dispatch({ type: 'ADD_TOAST', payload: { ...toast, id } });
    window.setTimeout(() => {
      dispatch({ type: 'DISMISS_TOAST', payload: id });
    }, 4200);
  }, []);

  const t = i18n[state.language];
  const isBuyingHouse = state.role === 'Buying House';
  const isFactoryMd = state.role === 'Factory MD';

  return (
    <AppContext.Provider value={{ state, dispatch, t, isBuyingHouse, isFactoryMd, pushToast, refreshLive }}>
      {children}
    </AppContext.Provider>
  );
};

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
