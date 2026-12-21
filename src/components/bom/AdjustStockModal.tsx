import React, { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, ShieldAlert } from 'lucide-react';
import { Modal, Badge, Button } from '../ui';
import { useApp } from '../../context/AppContext';
import { adjustStockItem } from '../../api/client';
import type { StockReasonCode } from '../../api/types';

export interface AdjustableBomItem {
  id: string;
  material: string;
  unit: 'kg' | 'pcs';
  required: number;
  onHand: number;
  allocated: number;
  inventoryRev: number;
  isYarn: boolean;
}

const REASON_OPTIONS: { value: StockReasonCode; label: string }[] = [
  { value: 'PHYSICAL_COUNT', label: 'Physical Count Recount' },
  { value: 'UNLOGGED_CHALLAN', label: 'Unlogged Paper Challan' },
  { value: 'DAMAGE_SHRINKAGE', label: 'Damage / Shrinkage' },
  { value: 'RETURN_TO_SUPPLIER', label: 'Return to Supplier' },
  { value: 'TRANSFER_CORRECTION', label: 'Transfer Correction' },
  { value: 'OPENING_BALANCE', label: 'Opening Balance Correction' },
];

export interface AdjustStockModalProps {
  open: boolean;
  onClose: () => void;
  poNumber: string;
  item: AdjustableBomItem | null;
}

export const AdjustStockModal: React.FC<AdjustStockModalProps> = ({
  open,
  onClose,
  poNumber,
  item,
}) => {
  const { state, dispatch, isFactoryMd, pushToast, refreshLive } = useApp();
  const [actionMode, setActionMode] = useState<'add' | 'remove' | 'set'>('add');
  const [qtyInput, setQtyInput] = useState('100');
  const [reasonCode, setReasonCode] = useState<StockReasonCode>('PHYSICAL_COUNT');
  const [note, setNote] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const parsedQty = useMemo(() => {
    const n = Number(qtyInput);
    return Number.isFinite(n) && n >= 0 ? Math.round(n) : NaN;
  }, [qtyInput]);

  const preview = useMemo(() => {
    if (!item || !Number.isFinite(parsedQty)) return null;
    const before = item.onHand;
    const delta =
      actionMode === 'add'
        ? parsedQty
        : actionMode === 'remove'
          ? -parsedQty
          : parsedQty - before;
    const after = before + delta;
    const beforeFree = Math.max(0, before - item.allocated);
    const afterFree = Math.max(0, after - item.allocated);
    const beforeDef = Math.max(0, item.required - beforeFree);
    const afterDef = Math.max(0, item.required - afterFree);
    const cap = Math.min(200, Math.ceil(0.05 * Math.max(1, item.required)));
    const needsMd = !isFactoryMd && !(delta > 0 && delta <= cap);
    const belowAllocated = after < item.allocated;
    return {
      before,
      delta,
      after,
      beforeFree,
      afterFree,
      beforeDef,
      afterDef,
      cap,
      needsMd,
      belowAllocated,
    };
  }, [item, parsedQty, actionMode, isFactoryMd]);

  if (!item) return null;

  const noteValid = note.trim().length >= 10;
  const canSubmit =
    Boolean(preview) &&
    preview !== null &&
    preview.delta !== 0 &&
    !preview.belowAllocated &&
    noteValid &&
    !submitting;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!preview || !canSubmit) return;
    setSubmitting(true);

    const apiMode: 'delta' | 'set' = actionMode === 'set' ? 'set' : 'delta';
    const apiQty = actionMode === 'remove' ? -parsedQty : parsedQty;

    try {
      if (state.apiMode === 'live') {
        const idemKey =
          typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
            ? `adj-${crypto.randomUUID()}`
            : `adj-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        const res = await adjustStockItem(
          poNumber,
          item.id,
          {
            mode: apiMode,
            qty: apiQty,
            reason_code: reasonCode,
            note: note.trim(),
            expected_inventory_rev: item.inventoryRev,
          },
          idemKey,
        );
        if (!res.ok) {
          pushToast({
            variant: 'error',
            title:
              res.status === 409
                ? 'Stock changed since you opened this'
                : res.offline
                  ? 'API unavailable'
                  : `Adjustment rejected (${res.status})`,
            description:
              res.status === 409
                ? 'Reloading latest balance before retrying.'
                : 'Please review your inputs and retry.',
          });
          if (res.status === 409) await refreshLive();
          return;
        }
        await refreshLive();
        pushToast({
          variant: res.body.status === 'pending_approval' ? 'warning' : 'success',
          title:
            res.body.status === 'pending_approval'
              ? 'Queued for Factory MD approval'
              : `Stock updated (${preview.delta > 0 ? `+${preview.delta}` : preview.delta} ${item.unit})`,
          description:
            res.body.status === 'pending_approval'
              ? `${item.material} adjustment awaits MD sign-off on Approvals.`
              : `New balance: ${res.body.on_hand?.toLocaleString() ?? preview.after.toLocaleString()} ${item.unit}.`,
        });
      } else {
        dispatch({
          type: 'ADJUST_STOCK_OFFLINE',
          payload: {
            poNumber,
            itemId: item.id,
            mode: apiMode,
            qty: apiQty,
            reasonCode,
            note: note.trim(),
          },
        });
        pushToast({
          variant: preview.needsMd ? 'warning' : 'success',
          title: preview.needsMd
            ? 'Queued for Factory MD approval'
            : `Stock updated (${preview.delta > 0 ? `+${preview.delta}` : preview.delta} ${item.unit})`,
          description: preview.needsMd
            ? 'Large adjustments or reductions require Factory MD sign-off.'
            : `${item.material} updated in local ledger.`,
        });
      }
      setNote('');
      setQtyInput('100');
      setActionMode('add');
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={
        state.language === 'bn'
          ? `স্টক সমন্বয় — ${item.material}`
          : `Adjust Stock — ${item.material}`
      }
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <Badge variant="navy">{poNumber}</Badge>
            <Badge variant="neutral">Rev #{item.inventoryRev}</Badge>
          </div>
          {preview?.needsMd ? (
            <Badge variant="amber" icon={<ShieldAlert className="w-3.5 h-3.5" />}>
              {state.language === 'bn' ? 'এমডি অনুমোদন প্রয়োজন' : 'Needs MD approval'}
            </Badge>
          ) : (
            <Badge variant="green" icon={<CheckCircle2 className="w-3.5 h-3.5" />}>
              {state.language === 'bn' ? 'তাৎক্ষণিকভাবে পোস্ট হবে' : 'Auto-posts immediately'}
            </Badge>
          )}
        </div>

        {/* Mode Toggle */}
        <div className="grid grid-cols-3 gap-1.5 bg-slate-100 p-1 rounded-lg text-xs font-semibold">
          {([
            ['add', state.language === 'bn' ? 'যোগ (+)' : 'Add (+)'],
            ['remove', state.language === 'bn' ? 'বাদ (-)' : 'Remove (-)'],
            ['set', state.language === 'bn' ? 'গণনাকৃত সেট' : 'Set Counted'],
          ] as const).map(([m, label]) => (
            <button
              key={m}
              type="button"
              onClick={() => setActionMode(m)}
              className={`py-1.5 rounded-md transition-colors ${
                actionMode === m
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="adj-qty" className="block text-xs font-semibold text-slate-700 mb-1">
              {actionMode === 'set' ? `Counted On-Hand (${item.unit})` : `Quantity (${item.unit})`}
            </label>
            <input
              id="adj-qty"
              type="number"
              min={0}
              step={1}
              value={qtyInput}
              onChange={(e) => setQtyInput(e.target.value)}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
              required
            />
          </div>

          <div>
            <label htmlFor="adj-reason" className="block text-xs font-semibold text-slate-700 mb-1">
              Reason Code
            </label>
            <select
              id="adj-reason"
              value={reasonCode}
              onChange={(e) => setReasonCode(e.target.value as StockReasonCode)}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 bg-white"
            >
              {REASON_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="adj-note" className="block text-xs font-semibold text-slate-700 mb-1">
            Audit Note (min 10 characters)
          </label>
          <textarea
            id="adj-note"
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="e.g., Recounted Store B shelf after night shift receipt"
            className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300"
            required
          />
          {note.trim().length > 0 && !noteValid && (
            <p className="text-[11px] text-amber-700 mt-1">
              Enter at least 10 characters ({note.trim().length}/10).
            </p>
          )}
        </div>

        {/* Live Preview */}
        {preview && (
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs space-y-2">
            <div className="font-semibold text-slate-700">Live Reconciliation Preview</div>
            <div className="grid grid-cols-3 gap-2 tabular-nums">
              <div>
                <div className="text-slate-500">On-hand</div>
                <div className="font-bold text-slate-900">
                  {preview.before.toLocaleString()} → {preview.after.toLocaleString()}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Free</div>
                <div className="font-bold text-slate-900">
                  {preview.beforeFree.toLocaleString()} → {preview.afterFree.toLocaleString()}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Deficit</div>
                <div className={`font-bold ${preview.afterDef > 0 ? 'text-red-600' : 'text-green-600'}`}>
                  {preview.beforeDef.toLocaleString()} → {preview.afterDef.toLocaleString()}
                </div>
              </div>
            </div>
            {preview.belowAllocated && (
              <div className="flex items-center gap-1.5 text-red-700 font-semibold pt-1">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                <span>Cannot drop below allocated stock ({item.allocated.toLocaleString()} {item.unit}).</span>
              </div>
            )}
            {!preview.belowAllocated && preview.needsMd && (
              <p className="text-amber-800 pt-1">
                Maker-checker rule: Merchandiser auto-posts increases up to {preview.cap.toLocaleString()} {item.unit} (min 200 / 5% required). Larger increases and all reductions require Factory MD approval.
              </p>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            {state.language === 'bn' ? 'বাতিল' : 'Cancel'}
          </Button>
          <Button type="submit" size="sm" disabled={!canSubmit}>
            {submitting
              ? state.language === 'bn' ? 'সংরক্ষণ হচ্ছে…' : 'Saving…'
              : preview?.needsMd
                ? state.language === 'bn' ? 'এমডি অনুমোদনের জন্য জমা দিন' : 'Submit for MD Approval'
                : state.language === 'bn' ? 'স্টক সমন্বয় প্রয়োগ করুন' : 'Apply Stock Adjustment'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
