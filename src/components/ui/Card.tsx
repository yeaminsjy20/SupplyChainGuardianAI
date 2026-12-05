import React from 'react';
import { ArrowRight, Lock } from 'lucide-react';

export interface CardProps {
  children: React.ReactNode;
  className?: string;
  padding?: 'none' | 'sm' | 'md' | 'lg';
}

export const Card: React.FC<CardProps> = ({ children, className = '', padding = 'md' }) => {
  const padClass =
    padding === 'none' ? '' : padding === 'sm' ? 'p-4' : padding === 'lg' ? 'p-6' : 'p-5';
  return (
    <div
      className={`bg-white rounded-xl border border-slate-200/90 shadow-sm ${padClass} ${className}`}
    >
      {children}
    </div>
  );
};

export interface KpiCardCta {
  label: string;
  ariaLabel: string;
  onClick: () => void;
}

export interface KpiCardProps {
  label: string;
  value: string;
  subtext?: string;
  icon?: React.ReactNode;
  tone?: 'default' | 'teal' | 'amber' | 'red' | 'green';
  badge?: React.ReactNode;
  locked?: boolean;
  lockedText?: string;
  cta?: KpiCardCta;
}

export const KpiCard: React.FC<KpiCardProps> = ({
  label,
  value,
  subtext,
  icon,
  tone = 'default',
  badge,
  locked = false,
  lockedText = 'Hidden by factory privacy policy',
  cta,
}) => {
  const topBorderMap = {
    default: 'border-t-slate-400',
    teal: 'border-t-teal-500',
    amber: 'border-t-amber-500',
    red: 'border-t-red-500',
    green: 'border-t-green-500',
  };

  return (
    <Card
      className={`border-t-4 ${topBorderMap[tone]} flex flex-col justify-between gap-3 transition-all hover:shadow-md hover:border-slate-300`}
    >
      <div className="space-y-2">
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {label}
          </span>
          {icon && <span className="shrink-0">{icon}</span>}
        </div>
        {locked ? (
          <div className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 bg-slate-100 border border-slate-200 rounded-lg px-2.5 py-2">
            <Lock className="w-3.5 h-3.5 text-slate-500 shrink-0" aria-hidden="true" />
            <span>{lockedText}</span>
          </div>
        ) : (
          <div className="text-2xl font-bold text-slate-900 tabular-nums tracking-tight">
            {value}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-1.5 min-h-[20px]">
          {subtext && <span className="text-xs text-slate-500">{subtext}</span>}
          {badge}
        </div>
      </div>

      {cta && (
        <button
          type="button"
          onClick={cta.onClick}
          aria-label={cta.ariaLabel}
          className="w-full inline-flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs font-semibold bg-teal-600 hover:bg-teal-700 active:bg-teal-800 active:scale-[0.99] text-white transition-all shadow-sm"
        >
          <span>{cta.label}</span>
          <ArrowRight className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
        </button>
      )}
    </Card>
  );
};
