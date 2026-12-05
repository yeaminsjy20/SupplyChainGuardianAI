import React from 'react';
import {
  CheckCircle2,
  ClipboardCheck,
  MessageSquareWarning,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import type { ApprovalStatus } from '../data/approvals';
import { Badge, Button, Card, LockedPanel } from '../components/ui';

const STATUS_BADGE: Record<ApprovalStatus, 'amber' | 'green' | 'red' | 'neutral'> = {
  Pending: 'amber',
  Approved: 'green',
  Rejected: 'red',
  'Changes Requested': 'neutral',
};

export const ApprovalsPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse, pushToast } = useApp();

  const handleAction = (id: string, title: string, status: ApprovalStatus) => {
    dispatch({ type: 'UPDATE_APPROVAL_DRAFT', payload: { id, status } });
    dispatch({
      type: 'ADD_AUDIT_LOG',
      payload: {
        actorRole: state.role,
        action: status,
        target: title,
      },
    });
    pushToast({
      variant: status === 'Approved' ? 'success' : status === 'Rejected' ? 'error' : 'warning',
      title: `${title}: ${status}`,
      description: `Recorded in audit trail by ${state.role}.`,
    });
  };

  return (
    <div className="space-y-5">
      {/* Human-in-the-loop Banner */}
      <div
        role="note"
        className="rounded-xl bg-[#0B1530] text-white p-4 flex flex-wrap items-center justify-between gap-3 shadow-sm"
      >
        <div className="flex items-center gap-3">
          <ShieldAlert className="w-5 h-5 text-teal-400 shrink-0" aria-hidden="true" />
          <div>
            <p className="text-sm font-bold">
              AI never executes POs or payments. Manager sign-off required.
            </p>
            <p className="text-xs text-slate-300">
              Review and edit generated drafts below before recording an approval decision.
            </p>
          </div>
        </div>
        <Badge variant="teal">3 PO #409 Switch Drafts</Badge>
      </div>

      {isBuyingHouse && (
        <LockedPanel
          title="Internal Commercial & Factory Cost Drafts Masked"
          reason="Buying House role can review Buyer Mill-Waiver wording, while UD fee and Mill C pricing drafts are hidden by factory privacy policy."
        />
      )}

      {/* 3 Editable Draft Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {state.approvals.map((draft) => {
          const hideDraftFinancials = isBuyingHouse && draft.requiresPriceMasking;
          return (
            <Card key={draft.id} className="flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <Badge variant="navy">{draft.category}</Badge>
                    <h2 className="text-base font-bold text-slate-900 mt-1.5">{draft.title}</h2>
                    <p className="text-xs text-slate-500">To: {draft.recipient}</p>
                  </div>
                  <Badge variant={STATUS_BADGE[draft.status]}>{draft.status}</Badge>
                </div>

                {hideDraftFinancials ? (
                  <LockedPanel
                    title="Confidential Factory Draft"
                    reason={t.hiddenPrivacy}
                    badgeText="Masked"
                  />
                ) : (
                  <>
                    <div>
                      <label
                        htmlFor={`subj-${draft.id}`}
                        className="block text-[11px] font-semibold text-slate-600 mb-1"
                      >
                        Subject
                      </label>
                      <input
                        id={`subj-${draft.id}`}
                        type="text"
                        value={draft.subject}
                        onChange={(e) =>
                          dispatch({
                            type: 'UPDATE_APPROVAL_DRAFT',
                            payload: { id: draft.id, subject: e.target.value },
                          })
                        }
                        className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 font-medium"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor={`body-${draft.id}`}
                        className="block text-[11px] font-semibold text-slate-600 mb-1"
                      >
                        Editable Draft Body
                      </label>
                      <textarea
                        id={`body-${draft.id}`}
                        rows={7}
                        value={draft.body}
                        onChange={(e) =>
                          dispatch({
                            type: 'UPDATE_APPROVAL_DRAFT',
                            payload: { id: draft.id, body: e.target.value },
                          })
                        }
                        className="w-full px-2.5 py-2 text-xs rounded-lg border border-slate-300 font-sans leading-relaxed"
                      />
                    </div>

                    <div className="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-[11px] text-slate-700 font-medium">
                      {draft.financialSummary}
                    </div>
                  </>
                )}
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
                <Button
                  size="sm"
                  variant="primary"
                  disabled={hideDraftFinancials}
                  onClick={() => handleAction(draft.id, draft.title, 'Approved')}
                  icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                >
                  {t.buttons.approve}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={hideDraftFinancials}
                  onClick={() => handleAction(draft.id, draft.title, 'Changes Requested')}
                  icon={<MessageSquareWarning className="w-3.5 h-3.5" />}
                >
                  {t.buttons.requestChanges}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={hideDraftFinancials}
                  onClick={() => handleAction(draft.id, draft.title, 'Rejected')}
                  icon={<XCircle className="w-3.5 h-3.5" />}
                >
                  {t.buttons.reject}
                </Button>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Audit Log Panel */}
      <Card>
        <div className="flex items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2">
            <ClipboardCheck className="w-4 h-4 text-teal-600" aria-hidden="true" />
            <h3 className="text-sm font-bold text-slate-900">Approval Audit Log</h3>
          </div>
          <Badge variant="neutral">{state.auditLog.length} events</Badge>
        </div>

        <div className="divide-y divide-slate-100">
          {state.auditLog.map((entry) => (
            <div
              key={entry.id}
              className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-slate-400">{entry.timestamp}</span>
                <Badge variant="navy">{entry.actorRole}</Badge>
                <span className="font-bold text-slate-900">{entry.action}</span>
                <span className="text-slate-600">— {entry.target}</span>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
};
