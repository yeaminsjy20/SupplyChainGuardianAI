import React from 'react';
import { CheckCircle2, AlertOctagon } from 'lucide-react';

export interface TabItem {
  id: string;
  label: string;
  count?: number;
}

export interface TabsProps {
  items: TabItem[];
  activeId: string;
  onChange: (id: string) => void;
}

export const Tabs: React.FC<TabsProps> = ({ items, activeId, onChange }) => (
  <div className="flex flex-wrap gap-1 border-b border-slate-200" role="tablist">
    {items.map((item) => {
      const active = item.id === activeId;
      return (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={active}
          onClick={() => onChange(item.id)}
          className={`px-3.5 py-2 text-sm font-medium border-b-2 transition-colors -mb-px ${
            active
              ? 'border-teal-600 text-teal-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          {item.label}
          {item.count !== undefined && (
            <span className="ml-1.5 px-1.5 py-0.5 text-xs rounded-full bg-slate-100 text-slate-600">
              {item.count}
            </span>
          )}
        </button>
      );
    })}
  </div>
);

export interface StepItem {
  id: string;
  label: string;
  status: 'pending' | 'active' | 'done' | 'error';
}

export interface StepperProps {
  steps: StepItem[];
}

export const Stepper: React.FC<StepperProps> = ({ steps }) => (
  <ol className="grid grid-cols-1 sm:grid-cols-3 gap-2">
    {steps.map((step, idx) => {
      const stateStyles =
        step.status === 'done'
          ? 'bg-green-50 border-green-300 text-green-900'
          : step.status === 'error'
          ? 'bg-red-50 border-red-300 text-red-900'
          : step.status === 'active'
          ? 'bg-teal-50 border-teal-400 text-teal-900'
          : 'bg-slate-50 border-slate-200 text-slate-500';
      return (
        <li
          key={step.id}
          className={`flex items-center gap-2.5 px-3 py-2.5 rounded-lg border text-xs font-semibold transition-colors ${stateStyles}`}
        >
          {step.status === 'done' ? (
            <CheckCircle2 className="w-4 h-4 text-green-600 shrink-0" aria-hidden="true" />
          ) : step.status === 'error' ? (
            <AlertOctagon className="w-4 h-4 text-red-600 shrink-0" aria-hidden="true" />
          ) : (
            <span
              className={`w-5 h-5 rounded-full flex items-center justify-center text-[11px] font-bold shrink-0 ${
                step.status === 'active'
                  ? 'bg-teal-600 text-white animate-pulse'
                  : 'bg-slate-200 text-slate-600'
              }`}
            >
              {idx + 1}
            </span>
          )}
          <span className="truncate">{step.label}</span>
        </li>
      );
    })}
  </ol>
);
