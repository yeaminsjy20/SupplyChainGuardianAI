import React from 'react';
import { AlertOctagon, AlertTriangle, CheckCircle2 } from 'lucide-react';
import type { RiskLevel } from '../../data/pos';

export type BadgeVariant = 'neutral' | 'navy' | 'teal' | 'amber' | 'red' | 'green' | 'glass';

export interface BadgeProps {
  children: React.ReactNode;
  variant?: BadgeVariant;
  icon?: React.ReactNode;
  className?: string;
}

const BADGE_CLASSES: Record<BadgeVariant, string> = {
  neutral: 'bg-slate-100 text-slate-700 border-slate-200',
  navy: 'bg-[#0B1530] text-white border-[#0B1530]',
  teal: 'bg-teal-50 text-teal-800 border-teal-200',
  amber: 'bg-amber-50 text-amber-800 border-amber-200',
  red: 'bg-red-50 text-red-800 border-red-200',
  green: 'bg-green-50 text-green-800 border-green-200',
  glass: 'bg-white/15 text-white border-white/25',
};

export const Badge: React.FC<BadgeProps> = ({
  children,
  variant = 'neutral',
  icon,
  className = '',
}) => (
  <span
    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-normal sm:whitespace-nowrap max-w-full ${BADGE_CLASSES[variant]} ${className}`}
  >
    {icon}
    <span>{children}</span>
  </span>
);

export interface RiskChipProps {
  level: RiskLevel;
  label?: string;
}

export const RiskChip: React.FC<RiskChipProps> = ({ level, label }) => {
  if (level === 'critical') {
    return (
      <Badge variant="red" icon={<AlertOctagon className="w-3.5 h-3.5" aria-hidden="true" />}>
        {label ?? 'Critical'}
      </Badge>
    );
  }
  if (level === 'warning') {
    return (
      <Badge variant="amber" icon={<AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />}>
        {label ?? 'Watch'}
      </Badge>
    );
  }
  return (
    <Badge variant="green" icon={<CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />}>
      {label ?? 'On Track'}
    </Badge>
  );
};
