import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, FileSpreadsheet, Layers, SlidersHorizontal } from 'lucide-react';
import { PO409_BOM } from '../data/bom';
import { bomRequired, deficit } from '../lib/calc';
import { useApp } from '../context/AppContext';
import { Badge, Button, Card, PrivacyValue, RiskChip, Table, type ColumnDef } from '../components/ui';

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
}

export const BomPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse } = useApp();
  const navigate = useNavigate();
  const [showExcelDiff, setShowExcelDiff] = useState(true);

  const wastagePct = state.wastagePctByPo['PO #409'] ?? 10;
  const bomItems = state.bomByPo['PO #409'] ?? PO409_BOM;

  const setWastagePct = (val: number) => {
    dispatch({ type: 'SET_WASTAGE_PCT', payload: { poNumber: 'PO #409', wastagePct: val } });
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
    };
  });

  const yarnRow = rows[0];
  const excelClaimedKg = 2200;
  const unloggedGapKg = Math.max(0, excelClaimedKg - yarnRow.onHand);

  const columns: ColumnDef<ComputedBomRow>[] = [
    {
      key: 'material',
      header: 'Material',
      render: (r) => (
        <div>
          <div className="font-semibold text-slate-900">{r.material}</div>
          <div className="text-xs text-slate-500">{r.spec}</div>
        </div>
      ),
    },
    {
      key: 'required',
      header: 'Required',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums font-semibold">
          {r.required.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'onHand',
      header: 'On-hand',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums">
          {r.onHand.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'allocated',
      header: 'Allocated',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums text-slate-500">
          {r.allocated.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'free',
      header: 'Free',
      align: 'right',
      render: (r) => (
        <span className="tabular-nums font-medium">
          {r.free.toLocaleString()} {r.unit}
        </span>
      ),
    },
    {
      key: 'deficit',
      header: 'Deficit',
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
      header: 'Unit / CM',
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
      header: 'Status',
      render: (r) => (
        <RiskChip
          level={r.deficitVal > 0 ? 'critical' : 'healthy'}
          label={r.deficitVal > 0 ? 'Deficit' : 'Covered'}
        />
      ),
    },
  ];

  return (
    <div className="space-y-5">
      {/* PO Header */}
      <Card>
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="navy">PO #409</Badge>
              <Badge variant="teal">Buyer-EU-07</Badge>
              <RiskChip level={yarnRow.deficitVal > 0 ? 'critical' : 'healthy'} />
            </div>
            <h2 className="text-lg font-bold text-slate-900">
              10,000 T-Shirts · 180 GSM Combed Cotton · Vessel Cut-off in 9 Days
            </h2>
            <p className="text-xs text-slate-600">
              Base yarn consumption 200 g/shirt + {wastagePct}% wastage (~
              {Math.round(200 * (1 + wastagePct / 100))} g/shirt). Required:{' '}
              <strong>{yarnRow.required.toLocaleString()} kg</strong> · Free:{' '}
              <strong>{yarnRow.free.toLocaleString()} kg</strong> · Deficit:{' '}
              <strong className={yarnRow.deficitVal > 0 ? 'text-red-600' : 'text-green-600'}>
                {yarnRow.deficitVal.toLocaleString()} kg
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
              {showExcelDiff ? 'Hide Excel Diff' : 'Compare Factory Excel'}
            </Button>
            <Button
              onClick={() => navigate('/switch')}
              icon={<ArrowRight className="w-4 h-4" />}
            >
              Resolve Deficit in Switch Simulator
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
                Knitting &amp; Cutting Wastage Allowance: {wastagePct}%
              </label>
              <p className="text-xs text-slate-600">
                Adjust slider to recalculate required yarn and sync live deficit to Switch Simulator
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
          </div>
        </div>
      </Card>

      {/* BOM Table */}
      <div className="space-y-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-600">
          <Layers className="w-4 h-4 text-teal-600" />
          <span>PO #409 Bill of Materials</span>
        </div>
        <Table data={rows} columns={columns} keyExtractor={(r) => r.id} />
      </div>
    </div>
  );
};
