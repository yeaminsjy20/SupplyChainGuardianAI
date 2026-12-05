import React from 'react';
import { Lock, Inbox } from 'lucide-react';
import { Card } from './Card';

export interface EmptyStateProps {
  title: string;
  description: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}

export const EmptyState: React.FC<EmptyStateProps> = ({ title, description, action, icon }) => (
  <Card className="text-center py-10 px-6">
    <div className="mx-auto w-11 h-11 rounded-full bg-slate-100 text-slate-500 flex items-center justify-center mb-3">
      {icon ?? <Inbox className="w-5 h-5" />}
    </div>
    <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
    <p className="text-xs text-slate-500 max-w-sm mx-auto mt-1">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </Card>
);

export interface LockedPanelProps {
  title: string;
  reason: string;
  badgeText?: string;
}

export const LockedPanel: React.FC<LockedPanelProps> = ({
  title,
  reason,
  badgeText = 'Privacy Guard',
}) => (
  <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/90 p-5 flex items-start gap-3.5">
    <div className="w-9 h-9 rounded-lg bg-slate-200/80 text-slate-700 flex items-center justify-center shrink-0">
      <Lock className="w-4 h-4" aria-hidden="true" />
    </div>
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-200 text-slate-700">
          {badgeText}
        </span>
      </div>
      <p className="text-xs text-slate-600">{reason}</p>
    </div>
  </div>
);

export interface SkeletonProps {
  className?: string;
}

export const Skeleton: React.FC<SkeletonProps> = ({ className = 'h-4 w-full' }) => (
  <div className={`animate-pulse rounded-md bg-slate-200 ${className}`} aria-hidden="true" />
);

export interface PrivacyValueProps {
  hidden: boolean;
  value: string;
  hiddenLabel?: string;
}

export const PrivacyValue: React.FC<PrivacyValueProps> = ({
  hidden,
  value,
  hiddenLabel = 'Hidden by factory privacy policy',
}) => {
  if (!hidden) {
    return <span className="tabular-nums">{value}</span>;
  }
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 bg-slate-100 border border-slate-200 rounded-md px-2 py-0.5">
      <Lock className="w-3 h-3 text-slate-500 shrink-0" aria-hidden="true" />
      <span>{hiddenLabel}</span>
    </span>
  );
};
