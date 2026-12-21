import React, { useState } from 'react';
import { CheckCircle2, ClipboardList, XCircle } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { Badge, Button, Card } from '../ui';
import { decideStockAdjustment } from '../../api/client';

export const StockAdjustmentsQueue: React.FC = () => {
  const { state, dispatch, isFactoryMd, pushToast, refreshLive } = useApp();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);
  const [busyId, setBusyId] = useState<string | null>(null);

  const pending = state.pendingStockAdjustments;
  if (pending.length === 0) return null;

  const handleDecide = async (eventId: string, decision: 'approve' | 'reject') => {
    setBusyId(eventId);
    try {
      if (state.apiMode === 'live') {
        const res = await decideStockAdjustment(eventId, decision, `${decision}d in MD queue`);
        if (!res.ok) {
          pushToast({
            variant: 'error',
            title: res.offline ? 'API unavailable' : `Decision blocked (${res.status})`,
            description: 'Stock was not modified.',
          });
          return;
        }
        await refreshLive();
        pushToast({
          variant: decision === 'approve' ? 'success' : 'warning',
          title: `Stock adjustment ${decision === 'approve' ? 'approved & posted' : 'rejected'}`,
          description: `Audit hash ${res.body.audit_hash.slice(0, 12)}…`,
        });
      } else {
        dispatch({ type: 'DECIDE_STOCK_ADJUSTMENT_OFFLINE', payload: { eventId, decision } });
        pushToast({
          variant: decision === 'approve' ? 'success' : 'warning',
          title: `Stock adjustment ${decision === 'approve' ? 'approved & posted' : 'rejected'}`,
        });
      }
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Card className="border-amber-300 bg-amber-50/40">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <ClipboardList className="w-4 h-4 text-amber-700" aria-hidden="true" />
          <h3 className="text-sm font-bold text-slate-900">
            {tr(
              'Pending Manual Stock Adjustments (Maker-Checker Queue)',
              'অপেক্ষমাণ ম্যানুয়াল স্টক সমন্বয় (মেকার-চেকার সারি)',
            )}
          </h3>
        </div>
        <Badge variant="amber">{tr(`${pending.length} pending`, `${pending.length}টি অপেক্ষমাণ`)}</Badge>
      </div>

      <div className="divide-y divide-amber-200/70">
        {pending.map((ev) => (
          <div
            key={ev.id}
            className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
          >
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="navy">{ev.po_number}</Badge>
                <Badge variant={ev.delta_qty > 0 ? 'teal' : 'red'}>
                  {ev.delta_qty > 0 ? `+${ev.delta_qty}` : ev.delta_qty} {ev.unit}
                </Badge>
                {ev.reason_code && <Badge variant="neutral">{ev.reason_code}</Badge>}
                <span className="text-slate-600">by {ev.actor_role}</span>
              </div>
              {ev.note && <p className="text-slate-700">&ldquo;{ev.note}&rdquo;</p>}
              {ev.before_qty != null && ev.after_qty != null && (
                <p className="text-[11px] text-slate-600 tabular-nums">
                  Balance change: {ev.before_qty.toLocaleString()} → {ev.after_qty.toLocaleString()} {ev.unit}
                </p>
              )}
            </div>

            {isFactoryMd ? (
              <div className="flex items-center gap-2 shrink-0">
                <Button
                  size="sm"
                  variant="primary"
                  disabled={busyId === ev.id}
                  onClick={() => void handleDecide(ev.id, 'approve')}
                  icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                >
                  {tr('Approve', 'অনুমোদন')}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={busyId === ev.id}
                  onClick={() => void handleDecide(ev.id, 'reject')}
                  icon={<XCircle className="w-3.5 h-3.5" />}
                >
                  {tr('Reject', 'প্রত্যাখ্যান')}
                </Button>
              </div>
            ) : (
              <Badge variant="amber">{tr('Awaiting Factory MD', 'ফ্যাক্টরি এমডি-এর অপেক্ষায়')}</Badge>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
};
