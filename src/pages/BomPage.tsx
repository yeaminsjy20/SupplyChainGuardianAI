import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, Layers, SlidersHorizontal } from 'lucide-react';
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
  const { t, isBuyingHouse } = useApp();
  const navigate = useNavigate();
  const [wastagePct, setWastagePct] = useState<number>(10);

  const rows: ComputedBomRow[] = PO409_BOM.map((item) => {
    const required =
      item.isYarn && item.gramsPerUnit
        ? bomRequired(item.poQty, item.gramsPerUnit, wastagePct)
        : Math.round(item.poQty * (1 + Math.max(0, wastagePct - 8) / 100));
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
            <p className="text-xs text-slate-500">
              Base yarn consumption 200 g/shirt + {wastagePct}% wastage (~
              {Math.round(200 * (1 + wastagePct / 100))} g/shirt). Required:{' '}
              <strong>{yarnRow.required.toLocaleString()} kg</strong> · Free:{' '}
              <strong>{yarnRow.free.toLocaleString()} kg</strong> · Deficit:{' '}
              <strong className="text-red-600">{yarnRow.deficitVal.toLocaleString()} kg</strong>.
            </p>
          </div>
          <Button
            onClick={() => navigate('/switch')}
            icon={<ArrowRight className="w-4 h-4" />}
            className="shrink-0"
          >
            Resolve Deficit in Switch Simulator
          </Button>
        </div>
      </Card>

      {/* Required Callout */}
      <div
        role="note"
        className="rounded-xl border border-amber-300 bg-amber-50 p-4 flex items-start gap-3 text-amber-950"
      >
        <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
        <div className="space-y-1">
          <p className="text-sm font-bold">
            Excel stock looked fine. Unlogged paper challans hid an 800 kg true balance.
          </p>
          <p className="text-xs text-amber-900">
            Floor ledger reconciliation showed 1,400 kg physical on-hand with 600 kg already
            allocated to PO #403—leaving only 800 kg free for PO #409.
          </p>
        </div>
      </div>

      {/* Live Wastage % Slider */}
      <Card>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-lg bg-teal-50 text-teal-700 border border-teal-200 flex items-center justify-center">
              <SlidersHorizontal className="w-4 h-4" />
            </div>
            <div>
              <label htmlFor="wastage-slider" className="text-sm font-bold text-slate-900 block">
                Knitting & Cutting Wastage Allowance: {wastagePct}%
              </label>
              <p className="text-xs text-slate-500">
                Adjust slider to recalculate required yarn and live deficit via{' '}
                <code>bomRequired()</code>
              </p>
            </div>
          </div>
          <div className="flex items-center gap-3 w-full sm:w-72">
            <span className="text-xs text-slate-500 tabular-nums">5%</span>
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
            <span className="text-xs text-slate-500 tabular-nums">20%</span>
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
