import React, { useState } from 'react';
import { Modal, Button } from '../ui';
import { useApp } from '../../context/AppContext';
import { createPo } from '../../api/client';

export interface AddPoModalProps {
  open: boolean;
  onClose: () => void;
}

export const AddPoModal: React.FC<AddPoModalProps> = ({ open, onClose }) => {
  const { state, pushToast, refreshLive } = useApp();
  const [poNumber, setPoNumber] = useState('');
  const [buyerCode, setBuyerCode] = useState('Buyer-EU-07');
  const [supplierName, setSupplierName] = useState('Mill C (Savartex Reserve)');
  const [style, setStyle] = useState('');
  const [qty, setQty] = useState('5000');
  const [gramsPerUnit, setGramsPerUnit] = useState('200');
  const [onHandKg, setOnHandKg] = useState('400');
  const [daysToCutoff, setDaysToCutoff] = useState('14');
  const [airFreightRiskUsd, setAirFreightRiskUsd] = useState('15000');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (state.apiMode !== 'live') {
      pushToast({
        variant: 'warning',
        title: 'Backend required to add PO',
        description: 'Start the FastAPI backend to persist new purchase orders.',
      });
      return;
    }
    setSubmitting(true);
    try {
      const res = await createPo({
        po_number: poNumber.trim(),
        buyer_code: buyerCode.trim(),
        supplier_name: supplierName.trim(),
        style: style.trim(),
        qty: Number(qty),
        grams_per_unit: Number(gramsPerUnit),
        on_hand_kg: Number(onHandKg),
        days_to_cutoff: Number(daysToCutoff),
        air_freight_risk_usd: Number(airFreightRiskUsd),
      });
      if (!res.ok) {
        pushToast({
          variant: 'error',
          title: res.status === 409 ? 'PO already exists' : `Could not create PO (${res.status})`,
          description: 'Check field values and retry.',
        });
        return;
      }
      await refreshLive();
      pushToast({
        variant: 'success',
        title: `Created ${res.body.po_number}`,
        description: `Required yarn: ${res.body.required_yarn_kg.toLocaleString()} kg · Readiness: ${res.body.bom_readiness_pct}%`,
      });
      setPoNumber('');
      setStyle('');
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Add Purchase Order">
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 text-xs">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="po-num" className="block font-semibold text-slate-700 mb-1">
              PO Number
            </label>
            <input
              id="po-num"
              required
              placeholder="PO #520"
              value={poNumber}
              onChange={(e) => setPoNumber(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>
          <div>
            <label htmlFor="po-buyer" className="block font-semibold text-slate-700 mb-1">
              Buyer Code
            </label>
            <input
              id="po-buyer"
              required
              value={buyerCode}
              onChange={(e) => setBuyerCode(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>
        </div>

        <div>
          <label htmlFor="po-style" className="block font-semibold text-slate-700 mb-1">
            Style Description
          </label>
          <input
            id="po-style"
            required
            placeholder="5,000 Organic Cotton Tees · 180 GSM"
            value={style}
            onChange={(e) => setStyle(e.target.value)}
            className="w-full px-3 py-2 rounded-lg border border-slate-300"
          />
        </div>

        <div>
          <label htmlFor="po-supplier" className="block font-semibold text-slate-700 mb-1">
            Primary Supplier / Mill
          </label>
          <input
            id="po-supplier"
            required
            value={supplierName}
            onChange={(e) => setSupplierName(e.target.value)}
            className="w-full px-3 py-2 rounded-lg border border-slate-300"
          />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
          <div>
            <label htmlFor="po-qty" className="block font-semibold text-slate-700 mb-1">
              Order Qty (pcs)
            </label>
            <input
              id="po-qty"
              type="number"
              min={1}
              required
              value={qty}
              onChange={(e) => setQty(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 tabular-nums"
            />
          </div>
          <div>
            <label htmlFor="po-grams" className="block font-semibold text-slate-700 mb-1">
              Grams / Unit
            </label>
            <input
              id="po-grams"
              type="number"
              min={50}
              max={2000}
              required
              value={gramsPerUnit}
              onChange={(e) => setGramsPerUnit(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 tabular-nums"
            />
          </div>
          <div>
            <label htmlFor="po-onhand" className="block font-semibold text-slate-700 mb-1">
              Initial Yarn (kg)
            </label>
            <input
              id="po-onhand"
              type="number"
              min={0}
              required
              value={onHandKg}
              onChange={(e) => setOnHandKg(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 tabular-nums"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="po-cutoff" className="block font-semibold text-slate-700 mb-1">
              Days to Cut-Off
            </label>
            <input
              id="po-cutoff"
              type="number"
              min={0}
              max={180}
              required
              value={daysToCutoff}
              onChange={(e) => setDaysToCutoff(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 tabular-nums"
            />
          </div>
          <div>
            <label htmlFor="po-air" className="block font-semibold text-slate-700 mb-1">
              Air-Freight Risk ($)
            </label>
            <input
              id="po-air"
              type="number"
              min={0}
              required
              value={airFreightRiskUsd}
              onChange={(e) => setAirFreightRiskUsd(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 tabular-nums"
            />
          </div>
        </div>

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={submitting}>
            {submitting ? 'Creating…' : 'Create PO'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
