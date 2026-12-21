import React from 'react';
import {
  CheckCircle2,
  ClipboardCheck,
  Copy,
  FileDown,
  Lock,
  MessageSquareWarning,
  Send,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import type { ApprovalStatus } from '../data/approvals';
import { Badge, Button, Card, LockedPanel } from '../components/ui';
import { decideApproval, downloadApprovalPdf, patchApproval, verifyAuditChain } from '../api/client';
import { StockAdjustmentsQueue } from '../components/bom/StockAdjustmentsQueue';

const STATUS_BADGE: Record<ApprovalStatus, 'amber' | 'green' | 'red' | 'neutral' | 'teal'> = {
  Pending: 'amber',
  'Submitted for MD': 'teal',
  Approved: 'green',
  Rejected: 'red',
  'Changes Requested': 'neutral',
};

export const ApprovalsPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse, isFactoryMd, pushToast, refreshLive } = useApp();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);

  const handleAction = (id: string, title: string, status: ApprovalStatus) => {
    if (state.apiMode === 'live') {
      void (async () => {
        const draft = state.approvals.find((row) => row.id === id);
        let latestVersion = state.approvalVersions[id] ?? 1;
        if (draft) {
          const patched = await patchApproval(id, {
            subject: draft.subject,
            body: draft.body,
            version: latestVersion,
          });
          if (!patched.ok && patched.status !== 409) {
            pushToast({
              variant: 'error',
              title: patched.offline ? 'API unavailable' : `Draft was not saved (${patched.status})`,
              description: 'The decision was not recorded.',
            });
            return;
          }
          if (patched.ok) latestVersion = patched.body.version;
        }
        const decided = await decideApproval(id, status, latestVersion);
        if (!decided.ok) {
          pushToast({
            variant: 'error',
            title: decided.offline ? 'API unavailable' : `Decision blocked (${decided.status})`,
            description: 'The draft status was not changed.',
          });
          return;
        }
        await refreshLive();
        pushToast({
          variant: status === 'Approved' ? 'success' : 'info',
          title: `${title}: ${status}`,
          description: `Audit hash ${decided.body.audit_hash.slice(0, 12)}…`,
        });
      })();
      return;
    }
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
      variant:
        status === 'Approved'
          ? 'success'
          : status === 'Rejected'
          ? 'error'
          : status === 'Submitted for MD'
          ? 'info'
          : 'warning',
      title: `${title}: ${status}`,
      description: `Recorded in tamper-evident audit trail by ${state.role}.`,
    });
  };

  const handleCopy = async (subject: string, body: string) => {
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
      pushToast({ variant: 'info', title: 'Draft copied to clipboard' });
    } catch {
      pushToast({ variant: 'warning', title: 'Clipboard unavailable in this browser' });
    }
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
              {tr(
                'AI never executes POs or payments. Manager sign-off required.',
                'এআই কখনো নিজে পিও বা পেমেন্ট করে না। ম্যানেজারের অনুমোদন আবশ্যক।',
              )}
            </p>
            <p className="text-xs text-slate-300">
              {tr(
                'Merchandisers draft & submit high-value switches; Factory MD holds final approval authority. Approved drafts lock permanently.',
                'মার্চেন্ডাইজার খসড়া তৈরি ও জমা দেন; ফ্যাক্টরি এমডি চূড়ান্ত অনুমোদন দেন। অনুমোদিত খসড়া স্থায়ীভাবে লক হয়ে যায়।',
              )}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {state.apiMode === 'live' && (
            <button
              type="button"
              onClick={() => {
                const waiver = state.approvals.find((draft) => draft.category === 'Buyer Mill-Waiver') ?? state.approvals[0];
                if (!waiver) return;
                void downloadApprovalPdf(waiver.id).then((result) => {
                  if (!result.ok) {
                    pushToast({
                      variant: 'error',
                      title: result.offline ? 'API unavailable' : `PDF failed (${result.status})`,
                      description: 'The waiver PDF was not downloaded.',
                    });
                    return;
                  }
                  const url = URL.createObjectURL(result.body);
                  window.open(url, '_blank', 'noopener,noreferrer');
                });
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-500 text-xs font-semibold text-white"
            >
              <FileDown className="w-3.5 h-3.5" />
              {tr('Waiver & Carbon PDF', 'ওয়েভার ও কার্বন পিডিএফ')}
            </button>
          )}
          <Badge variant="teal">{tr('3 PO #409 Switch Drafts', 'পিও #৪০৯-এর ৩টি খসড়া')}</Badge>
        </div>
      </div>

      {isBuyingHouse && (
        <LockedPanel
          title="Internal Commercial & Factory Cost Drafts Masked"
          reason="Buying House role can review Buyer Mill-Waiver wording, while UD fee and Mill C pricing drafts are hidden by factory privacy policy."
        />
      )}

      {/* Pending Manual Stock Adjustments (Maker-Checker Queue) */}
      {!isBuyingHouse && <StockAdjustmentsQueue />}

      {/* 3 Editable Draft Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {state.approvals.map((draft) => {
          const hideDraftFinancials = isBuyingHouse && draft.requiresPriceMasking;
          const isLocked = draft.status === 'Approved' || draft.status === 'Rejected';
          const needsMdOnly = draft.requiresMdApproval && !isFactoryMd;

          return (
            <Card key={draft.id} className="flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <Badge variant="navy">{draft.category}</Badge>
                    <h2 className="text-base font-bold text-slate-900 mt-1.5">{draft.title}</h2>
                    <p className="text-xs text-slate-600">To: {draft.recipient}</p>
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
                    {isLocked && (
                      <div className="rounded-lg bg-slate-100 border border-slate-300 px-3 py-1.5 flex items-center gap-2 text-[11px] font-semibold text-slate-700">
                        <Lock className="w-3.5 h-3.5 text-slate-600" aria-hidden="true" />
                        <span>Locked after sign-off ({draft.lockedAt ?? 'recorded'})</span>
                      </div>
                    )}

                    <div>
                      <label
                        htmlFor={`subj-${draft.id}`}
                        className="block text-[11px] font-semibold text-slate-700 mb-1"
                      >
                        {tr('Subject', 'বিষয়')}
                      </label>
                      <input
                        id={`subj-${draft.id}`}
                        type="text"
                        disabled={isLocked}
                        value={draft.subject}
                        onChange={(e) =>
                          dispatch({
                            type: 'UPDATE_APPROVAL_DRAFT',
                            payload: { id: draft.id, subject: e.target.value },
                          })
                        }
                        className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 font-medium disabled:bg-slate-100 disabled:text-slate-600"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor={`body-${draft.id}`}
                        className="block text-[11px] font-semibold text-slate-700 mb-1"
                      >
                        {isLocked
                          ? tr('Signed Draft Body (Read-Only)', 'স্বাক্ষরিত খসড়া (শুধু পড়ার জন্য)')
                          : tr('Editable Draft Body', 'সম্পাদনাযোগ্য খসড়ার বিবরণ')}
                      </label>
                      <textarea
                        id={`body-${draft.id}`}
                        rows={7}
                        disabled={isLocked}
                        value={draft.body}
                        onChange={(e) =>
                          dispatch({
                            type: 'UPDATE_APPROVAL_DRAFT',
                            payload: { id: draft.id, body: e.target.value },
                          })
                        }
                        className="w-full px-2.5 py-2 text-xs rounded-lg border border-slate-300 font-sans leading-relaxed disabled:bg-slate-100 disabled:text-slate-600"
                      />
                    </div>

                    <div className="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-[11px] text-slate-700 font-medium">
                      {isBuyingHouse ? draft.buyingHouseSummary : draft.financialSummary}
                    </div>
                  </>
                )}
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
                {needsMdOnly && !hideDraftFinancials ? (
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={isLocked || draft.status === 'Submitted for MD'}
                    onClick={() => handleAction(draft.id, draft.title, 'Submitted for MD')}
                    icon={<Send className="w-3.5 h-3.5" />}
                  >
                    {draft.status === 'Submitted for MD'
                      ? tr('Queued for Factory MD', 'ফ্যাক্টরি এমডি-এর অপেক্ষায়')
                      : tr('Submit for MD Sign-Off', 'এমডি অনুমোদনের জন্য জমা দিন')}
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={hideDraftFinancials || isLocked}
                    onClick={() => handleAction(draft.id, draft.title, 'Approved')}
                    icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                  >
                    {t.buttons.approve}
                  </Button>
                )}

                <Button
                  size="sm"
                  variant="outline"
                  disabled={hideDraftFinancials || isLocked}
                  onClick={() => handleAction(draft.id, draft.title, 'Changes Requested')}
                  icon={<MessageSquareWarning className="w-3.5 h-3.5" />}
                >
                  {t.buttons.requestChanges}
                </Button>

                {(!needsMdOnly || isFactoryMd) && (
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={hideDraftFinancials || isLocked}
                    onClick={() => handleAction(draft.id, draft.title, 'Rejected')}
                    icon={<XCircle className="w-3.5 h-3.5" />}
                  >
                    {t.buttons.reject}
                  </Button>
                )}

                {!hideDraftFinancials && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void handleCopy(draft.subject, draft.body)}
                    icon={<Copy className="w-3.5 h-3.5" />}
                  >
                    {tr('Copy', 'কপি')}
                  </Button>
                )}
              </div>
            </Card>
          );
        })}
      </div>

      {/* Immutable Audit Log */}
      <Card>
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <ClipboardCheck className="w-4 h-4 text-teal-600" aria-hidden="true" />
            <h3 className="text-sm font-bold text-slate-900">
              {tr('Approval & Ledger Audit Log', 'অনুমোদন ও লেজার অডিট লগ')}
            </h3>
          </div>
          <div className="flex items-center gap-2">
            {state.apiMode === 'live' && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  void verifyAuditChain().then((res) => {
                    if (!res.ok) {
                      pushToast({ variant: 'error', title: 'Audit verification failed' });
                      return;
                    }
                    pushToast({
                      variant: res.body.ok ? 'success' : 'error',
                      title: res.body.ok
                        ? `Audit chain verified (${res.body.checked} entries)`
                        : `Audit chain broken at seq #${res.body.broken_seq}`,
                      description: res.body.reason ?? 'All SHA-256 links intact.',
                    });
                  });
                }}
              >
                {tr('Verify Chain', 'চেইন যাচাই করুন')}
              </Button>
            )}
            <Badge variant="neutral">
              {tr(
                `${state.auditLog.length} entries · SHA-256 chained`,
                `${state.auditLog.length}টি এন্ট্রি · SHA-256 চেইন`,
              )}
            </Badge>
          </div>
        </div>
        <div className="divide-y divide-slate-100">
          {state.auditLog.map((entry) => (
            <div
              key={entry.id}
              className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
            >
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="navy">{entry.actorRole}</Badge>
                <span className="font-semibold text-slate-900">{entry.action}</span>
                <span className="text-slate-600">· {entry.target}</span>
              </div>
              <div className="flex items-center gap-2">
                {entry.entryHash && (
                  <span className="font-mono text-[10px] text-slate-500 bg-slate-100 px-1.5 py-0.5 rounded">
                    #{entry.entryHash}
                  </span>
                )}
                <span className="text-slate-600 tabular-nums">{entry.timestamp}</span>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
};
