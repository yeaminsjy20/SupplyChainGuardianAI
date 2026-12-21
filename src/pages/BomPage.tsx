import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  FileSpreadsheet,
  History,
  Layers,
  SlidersHorizontal,
  Wrench,
} from 'lucide-react';
import { PO409_BOM } from '../data/bom';
import { bomRequired, deficit } from '../lib/calc';
import { useApp } from '../context/AppContext';
import { Badge, Button, Card, Drawer, PrivacyValue, RiskChip, Table, type ColumnDef } from '../components/ui';
import { AdjustStockModal, type AdjustableBomItem } from '../components/bom/AdjustStockModal';
import { getBom, getBomLedger, patchBomItem } from '../api/client';
import { mergeBom } from '../api/liveSync';
import type { StockLedgerEventApi } from '../api/types';

interface ComputedBomRow {
  id: string;
  material: string;
  spec: string;
  unit: 'kg' | 'pcs';
  required: number;
  onHand: number;
  allocated: number;
  free: number;
  deficitVal: number;
  unitPriceUsd: number;
  cmImpactUsd: number;
  isYarn: boolean;
  inventoryRev: number;
  pendingAdjustments: number;
}

export const BomPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse, pushToast, refreshLive } = useApp();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [showExcelDiff, setShowExcelDiff] = useState(true);
  const [adjustTarget, setAdjustTarget] = useState<AdjustableBomItem | null>(null);
  const [historyTarget, setHistoryTarget] = useState<ComputedBomRow | null>(null);
  const [historyEvents, setHistoryEvents] = useState<StockLedgerEventApi[]>([]);
  const [liveItems, setLiveItems] = useState<typeof PO409_BOM | null>(null);

  const poParam = searchParams.get('po');
  const activePoNumber = poParam || state.selectedPoNumber || 'PO #409';
  const activePo = state.pos.find((p) => p.poNumber === activePoNumber) ?? state.pos[0];

  useEffect(() => {
    if (poParam && poParam !== state.selectedPoNumber) {
      dispatch({ type: 'SET_SELECTED_PO', payload: poParam });
    }
  }, [poParam, state.selectedPoNumber, dispatch]);

  useEffect(() => {
    let cancelled = false;
    if (state.apiMode !== 'live') {
      setLiveItems(null);
      return;
    }
    void getBom(activePoNumber).then((res) => {
      if (cancelled || !res.ok || res.body.items.length === 0) return;
      const merged = mergeBom(
        activePoNumber,
        res.body,
        state.bomByPo[activePoNumber] ?? (activePoNumber === 'PO #409' ? PO409_BOM : []),
      );
      setLiveItems(merged);
    });
    return () => {
      cancelled = true;
    };
  }, [activePoNumber, state.apiMode, state.bomByPo]);

  const wastagePct = state.wastagePctByPo[activePoNumber] ?? 10;
  const bomItems =
    (state.apiMode === 'live' && liveItems) ||
    state.bomByPo[activePoNumber] ||
    (activePoNumber === 'PO #409' ? PO409_BOM : []);

  const setWastagePct = (val: number) => {
    dispatch({ type: 'SET_WASTAGE_PCT', payload: { poNumber: activePoNumber, wastagePct: val } });
  };

  const persistWastage = async () => {
    const yarn = bomItems.find((b) => b.isYarn);
    if (!yarn || state.apiMode !== 'live') return;
    const res = await patchBomItem(activePoNumber, yarn.id, wastagePct);
    if (!res.ok) {
      pushToast({
        variant: 'error',
        title: `Could not save wastage (${res.status})`,
      });
      return;
    }
    await refreshLive();
    pushToast({
      variant: 'success',
      title: `Saved wastage ${res.body.wastage_pct}%`,
      description: `${activePoNumber} deficit updated to ${res.body.deficit.toLocaleString()} kg.`,
    });
  };

  const openHistory = async (row: ComputedBomRow) => {
    setHistoryTarget(row);
    if (state.apiMode === 'live') {
      const res = await getBomLedger(activePoNumber, row.id);
      if (res.ok) {
        setHistoryEvents(res.body.events);
        return;
      }
    }
    setHistoryEvents(
      state.localStockLedger.filter(
        (ev) => ev.po_number === activePoNumber && (!ev.bom_item_id || ev.bom_item_id === row.id),
      ),
    );
  };

  const rows: ComputedBomRow[] = bomItems.map((item) => {
    const required =
      item.isYarn && item.gramsPerUnit
        ? bomRequired(item.poQty, item.gramsPerUnit, wastagePct)
        : item.fixedRequired ?? Math.round(item.poQty * (1 + item.defaultWastagePct / 100));
    const free = Math.max(0, item.onHand - item.allocated);
    const deficitVal = deficit(required, free);
    return {
      id: item.id,
      material: item.material,
      spec: item.spec,
      unit: item.unit,
      required,
      onHand: item.onHand,
      allocated: item.allocated,
      free,
      deficitVal,
      unitPriceUsd: item.unitPriceUsd,
      cmImpactUsd: item.cmImpactUsd,
      isYarn: item.isYarn,
      inventoryRev: item.inventoryRev ?? 0,
      pendingAdjustments: item.pendingAdjustments ?? 0,
    };
  });

  const yarnRow = rows.find((r) => r.isYarn) ?? rows[0] ?? {
    id: 'none',
    material: 'No BOM items loaded',
    spec: '',
    unit: 'kg' as const,
    required: 0,
    onHand: 0,
    allocated: 0,
    free: 0,
    deficitVal: 0,
    unitPriceUsd: 0,
    cmImpactUsd: 0,
    isYarn: true,
    inventoryRev: 0,
    pendingAdjustments: 0,
  };
  const excelClaimedKg = activePoNumber === 'PO #409' ? 2200 : yarnRow.required;
  const unloggedGapKg = Math.max(0, excelClaimedKg - yarnRow.onHand);

  const columns: ColumnDef<ComputedBomRow>[] = [
    {
      key: 'material',
      header: state.language === 'bn' ? 'কাঁচামাল' : 'Material',
      render: (r) => (
        <div>
          <div className="font-semibold text-slate-900">{r.material}</div>
          <div className="text-xs text-slate-500">{r.spec}</div>
        </div>
      ),
    },
    {
      key: 'required',
      header: state.language === 'bn' ? 'প্রয়োজন' : 'Required',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums font-semibold">
          {r.required.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'onHand',
      header: state.language === 'bn' ? 'মজুদ (অন-হ্যান্ড)' : 'On-hand',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums">
          {r.onHand.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'allocated',
      header: state.language === 'bn' ? 'বরাদ্দকৃত' : 'Allocated',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums text-slate-500">
          {r.allocated.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'free',
      header: state.language === 'bn' ? 'মুক্ত স্টক' : 'Free',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums font-medium">
          {r.free.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'deficit',
      header: state.language === 'bn' ? 'ঘাটতি' : 'Deficit',
      align: 'right',
      render: (r) => (
        <span
          className={`tabular-nums font-bold ${
            r.deficitVal > 0 ? 'text-red-600' : 'text-green-600'
          }`}
        >
          {r.deficitVal > 0 ? `${r.deficitVal.toLocaleString()} ${r.unit}` : '0'}
        </span>
      ),
    },
    {
      key: 'unitPrice',
      header: state.language === 'bn' ? 'দর / সিএম' : 'Unit / CM',
      align: 'right',
      render: (r) => (
        <PrivacyValue
          hidden={isBuyingHouse}
          hiddenLabel={t.hiddenPrivacy}
          value={`$${r.unitPriceUsd.toFixed(2)} · CM $${r.cmImpactUsd.toFixed(2)}`}
        />
      ),
    },
    {
      key: 'status',
      header: state.language === 'bn' ? 'অবস্থা' : 'Status',
      render: (r) => (
        <div className="flex flex-col items-start gap-1">
          <RiskChip
            level={r.deficitVal > 0 ? 'critical' : 'healthy'}
            label={
              r.deficitVal > 0
                ? state.language === 'bn' ? 'ঘাটতি' : 'Deficit'
                : state.language === 'bn' ? 'পূর্ণ' : 'Covered'
            }
          />
          {r.pendingAdjustments > 0 && (
            <Badge variant="amber">
              {state.language === 'bn'
                ? `${r.pendingAdjustments}টি অপেক্ষমাণ`
                : `${r.pendingAdjustments} pending`}
            </Badge>
          )}
        </div>
      ),
    },
    ...(isBuyingHouse
      ? []
      : [
          {
            key: 'actions',
            header: state.language === 'bn' ? 'কার্যক্রম' : 'Actions',
            align: 'right' as const,
            render: (r: ComputedBomRow) => (
              <div className="inline-flex items-center gap-1.5">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    setAdjustTarget({
                      id: r.id,
                      material: r.material,
                      unit: r.unit,
                      required: r.required,
                      onHand: r.onHand,
                      allocated: r.allocated,
                      inventoryRev: r.inventoryRev,
                      isYarn: r.isYarn,
                    })
                  }
                  icon={<Wrench className="w-3.5 h-3.5" />}
                >
                  {state.language === 'bn' ? 'সমন্বয়' : 'Adjust'}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => void openHistory(r)}
                  icon={<History className="w-3.5 h-3.5" />}
                >
                  {state.language === 'bn' ? 'ইতিহাস' : 'History'}
                </Button>
              </div>
            ),
          },
        ]),
  ];

  return (
    <div className="space-y-5">
      {/* PO Header */}
      <Card>
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Select Purchase Order for BOM"
                value={activePoNumber}
                onChange={(e) => {
                  const val = e.target.value;
                  dispatch({ type: 'SET_SELECTED_PO', payload: val });
                  setSearchParams({ po: val });
                }}
                className="px-2.5 py-1 text-xs font-bold rounded-lg border border-slate-300 bg-[#0B1530] text-white"
              >
                {state.pos.map((p) => (
                  <option key={p.poNumber} value={p.poNumber}>
                    {p.poNumber} ({p.buyerCode})
                  </option>
                ))}
              </select>
              <Badge variant="teal">{activePo?.buyerCode ?? 'Buyer-EU-07'}</Badge>
              <RiskChip level={yarnRow.deficitVal > 0 ? 'critical' : 'healthy'} />
            </div>
            <h2 className="text-lg font-bold text-slate-900">
              {activePo?.style ?? '10,000 T-Shirts · 180 GSM Combed Cotton'} · Vessel Cut-off in{' '}
              {activePo?.daysToCutoff ?? 9} Days
            </h2>
            <p className="text-xs text-slate-600">
              Wastage {wastagePct}%. Required:{' '}
              <strong>{yarnRow.required.toLocaleString()} {yarnRow.unit}</strong> · Free:{' '}
              <strong>{yarnRow.free.toLocaleString()} {yarnRow.unit}</strong> · Deficit:{' '}
              <strong className={yarnRow.deficitVal > 0 ? 'text-red-600' : 'text-green-600'}>
                {yarnRow.deficitVal.toLocaleString()} {yarnRow.unit}
              </strong>
              .
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowExcelDiff((v) => !v)}
              icon={<FileSpreadsheet className="w-4 h-4" />}
            >
              {state.language === 'bn'
                ? showExcelDiff ? 'এক্সেল পার্থক্য লুকান' : 'ফ্যাক্টরি এক্সেল তুলনা করুন'
                : showExcelDiff ? 'Hide Excel Diff' : 'Compare Factory Excel'}
            </Button>
            <Button
              onClick={() => navigate(`/switch?po=${encodeURIComponent(activePoNumber)}`)}
              icon={<ArrowRight className="w-4 h-4" />}
            >
              {state.language === 'bn'
                ? 'সুইচ সিমুলেটরে ঘাটতি সমাধান করুন'
                : 'Resolve Deficit in Switch Simulator'}
            </Button>
          </div>
        </div>
      </Card>

      {/* Excel vs Floor Reality Reconciliation Diff */}
      {showExcelDiff && (
        <div
          role="note"
          className="rounded-xl border border-amber-300 bg-amber-50 p-4 space-y-3 text-amber-950"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-1">
              <p className="text-sm font-bold">
                Excel vs. Floor Reality: Unlogged paper challans hid the true free balance.
              </p>
              <p className="text-xs text-amber-900">
                Stale Excel showed {excelClaimedKg.toLocaleString()} kg covered, while verified
                floor challans show {yarnRow.onHand.toLocaleString()} kg physical on-hand minus{' '}
                {yarnRow.allocated.toLocaleString()} kg committed to PO #403 ={' '}
                <strong>{yarnRow.free.toLocaleString()} kg free</strong>.
              </p>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            <div className="rounded-lg bg-white/90 border border-amber-200 p-3">
              <div className="text-slate-600 font-medium">Factory Excel Claimed</div>
              <div className="text-base font-bold text-slate-900 tabular-nums mt-0.5">
                {excelClaimedKg.toLocaleString()} kg
              </div>
              <div className="text-[11px] text-slate-500">0 kg deficit (stale sheet)</div>
            </div>
            <div className="rounded-lg bg-white/90 border border-amber-200 p-3">
              <div className="text-slate-600 font-medium">Verified Floor Challans</div>
              <div className="text-base font-bold text-amber-800 tabular-nums mt-0.5">
                {yarnRow.onHand.toLocaleString()} kg
              </div>
              <div className="text-[11px] text-amber-800">
                {unloggedGapKg > 0 ? `-${unloggedGapKg.toLocaleString()} kg unlogged gap` : 'Synced with challan OCR'}
              </div>
            </div>
            <div className="rounded-lg bg-white/90 border border-red-200 p-3">
              <div className="text-slate-600 font-medium">True Free vs. Required</div>
              <div className="text-base font-bold text-red-700 tabular-nums mt-0.5">
                {yarnRow.free.toLocaleString()} kg / {yarnRow.required.toLocaleString()} kg
              </div>
              <div className="text-[11px] text-red-700 font-semibold">
                Live Deficit: {yarnRow.deficitVal.toLocaleString()} kg
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Live Wastage % Slider (synced with Switch Optimizer) */}
      <Card>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-lg bg-teal-50 text-teal-700 border border-teal-200 flex items-center justify-center">
              <SlidersHorizontal className="w-4 h-4" />
            </div>
            <div>
              <label htmlFor="wastage-slider" className="text-sm font-bold text-slate-900 block">
                {state.language === 'bn'
                  ? `নিটিং ও কাটিং ওয়েস্টেজ ভাতা: ${wastagePct}%`
                  : `Knitting & Cutting Wastage Allowance: ${wastagePct}%`}
              </label>
              <p className="text-xs text-slate-600">
                {state.language === 'bn'
                  ? 'প্রয়োজনীয় সুতা পুনঃগণনা ও সুইচ সিমুলেটরে লাইভ সিঙ্ক করতে স্লাইডার সরান'
                  : 'Adjust slider to recalculate required yarn and sync live deficit to Switch Simulator'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-3 w-full sm:w-72">
            <span className="text-xs text-slate-600 tabular-nums">5%</span>
            <input
              id="wastage-slider"
              type="range"
              min={5}
              max={20}
              step={1}
              value={wastagePct}
              onChange={(e) => setWastagePct(Number(e.target.value))}
              className="flex-1 accent-teal-600 cursor-pointer"
            />
            <span className="text-xs text-slate-600 tabular-nums">20%</span>
            <Button size="sm" variant="ghost" onClick={() => setWastagePct(10)}>
              10%
            </Button>
            {state.apiMode === 'live' && (
              <Button size="sm" variant="outline" onClick={() => void persistWastage()}>
                {state.language === 'bn' ? 'সংরক্ষণ' : 'Save'}
              </Button>
            )}
          </div>
        </div>
      </Card>

      {/* BOM Table */}
      <div className="space-y-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-600">
          <Layers className="w-4 h-4 text-teal-600" />
          <span>{activePoNumber} Bill of Materials</span>
        </div>
        <Table data={rows} columns={columns} keyExtractor={(r) => r.id} />
      </div>

      {/* Manual Stock Adjustment Modal */}
      <AdjustStockModal
        open={Boolean(adjustTarget)}
        onClose={() => setAdjustTarget(null)}
        poNumber={activePoNumber}
        item={adjustTarget}
      />

      {/* Ledger History Drawer */}
      <Drawer
        open={Boolean(historyTarget)}
        onClose={() => setHistoryTarget(null)}
        title={historyTarget ? `Stock Ledger — ${historyTarget.material}` : 'Stock Ledger'}
        subtitle={activePoNumber}
      >
        {historyEvents.length === 0 ? (
          <p className="text-xs text-slate-500">No ledger events recorded for this item yet.</p>
        ) : (
          <div className="divide-y divide-slate-200 text-xs">
            {historyEvents.map((ev) => (
              <div key={ev.id} className="py-3 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={ev.delta_qty >= 0 ? 'teal' : 'red'}>
                      {ev.delta_qty >= 0 ? `+${ev.delta_qty}` : ev.delta_qty} {ev.unit}
                    </Badge>
                    <Badge
                      variant={
                        ev.status === 'posted'
                          ? 'green'
                          : ev.status === 'pending_approval'
                            ? 'amber'
                            : 'red'
                      }
                    >
                      {ev.status}
                    </Badge>
                    {ev.reason_code && <Badge variant="neutral">{ev.reason_code}</Badge>}
                  </div>
                  <span className="text-[11px] text-slate-500 tabular-nums">
                    {ev.created_at ? ev.created_at.slice(0, 16).replace('T', ' ') : ''}
                  </span>
                </div>
                <div className="text-slate-700">
                  <strong>{ev.actor_role}</strong>
                  {ev.approved_by ? ` · approved by ${ev.approved_by}` : ''}
                </div>
                {ev.before_qty != null && ev.after_qty != null && (
                  <div className="text-[11px] text-slate-600 tabular-nums">
                    {ev.before_qty.toLocaleString()} → {ev.after_qty.toLocaleString()} {ev.unit}
                  </div>
                )}
                {ev.note && <p className="text-slate-600 italic">&ldquo;{ev.note}&rdquo;</p>}
              </div>
            ))}
          </div>
        )}
      </Drawer>
    </div>
  );
};
