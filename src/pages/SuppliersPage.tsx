import React from 'react';
import { CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts';
import { SUPPLIERS, FEATURE_IMPORTANCE_DATA } from '../data/suppliers';
import { useApp } from '../context/AppContext';
import { Badge, Card, LockedPanel, RiskChip } from '../components/ui';

export const SuppliersPage: React.FC = () => {
  const { state } = useApp();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);
  const suppliers = state.apiMode === 'live' && state.liveSuppliers ? state.liveSuppliers : SUPPLIERS;
  const importance =
    state.apiMode === 'live' && state.liveFeatureImportance
      ? state.liveFeatureImportance
      : FEATURE_IMPORTANCE_DATA;
  return (
    <div className="space-y-6">
      {state.syntheticDemoCohort && (
        <div
          role="note"
          className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-950"
        >
          <div className="flex items-center gap-2 font-semibold">
            <ShieldAlert className="w-4 h-4 text-amber-700 shrink-0" aria-hidden="true" />
            <span>
              {tr(
                'Trained on synthetic demo cohort (387 calibrated RMG rows — sufficient: false for production).',
                'সিন্থেটিক ডেমো ডেটাসেটে প্রশিক্ষিত (৩৮৭টি আরএমজি সারি — প্রোডাকশনের জন্য sufficient: false)।',
              )}
            </span>
          </div>
          <Badge variant="amber">{tr('Synthetic Demo Model', 'সিন্থেটিক ডেমো মডেল')}</Badge>
        </div>
      )}

      {/* Supplier Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {suppliers.map((sup) => (
          <Card key={sup.id} className="flex flex-col justify-between gap-4">
            <div className="space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="text-base font-bold text-slate-900">{sup.name}</h2>
                  <p className="text-xs text-slate-500">
                    {sup.location} · {sup.specialty}
                  </p>
                </div>
                <RiskChip
                  level={sup.riskLevel}
                  label={tr(`Risk ${sup.riskScore.toFixed(2)}`, `ঝুঁকি ${sup.riskScore.toFixed(2)}`)}
                />
              </div>

              {sup.ruleBasedFallback && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 flex items-center gap-2 text-xs font-semibold text-amber-900">
                  <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0" aria-hidden="true" />
                  <span>{sup.fallbackReason}</span>
                </div>
              )}

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">{tr('On-Time Rate', 'সময়মতো ডেলিভারি')}</div>
                  <div className="text-sm font-bold text-slate-900 tabular-nums mt-0.5">
                    {sup.onTimePct}%
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">{tr('Proj. Slippage', 'সম্ভাব্য বিলম্ব')}</div>
                  <div
                    className={`text-sm font-bold tabular-nums mt-0.5 ${
                      sup.projectedSlippageDays > 0 ? 'text-red-600' : 'text-green-600'
                    }`}
                  >
                    {sup.projectedSlippageDays > 0
                      ? tr(`+${sup.projectedSlippageDays} days`, `+${sup.projectedSlippageDays} দিন`)
                      : tr('0 days', '০ দিন')}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">{tr('UD/LC Lead Time', 'ইউডি/এলসি সময়')}</div>
                  <div className="text-sm font-bold text-slate-900 tabular-nums mt-0.5">
                    {tr(`${sup.udLeadTimeDays} days`, `${sup.udLeadTimeDays} দিন`)}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">{tr('MOQ', 'ন্যূনতম অর্ডার (MOQ)')}</div>
                  <div className="text-sm font-bold text-slate-900 tabular-nums mt-0.5">
                    {sup.moqKg.toLocaleString()} {tr('kg', 'কেজি')}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-slate-600">{sup.lateDeliveriesNote}</span>
                {sup.buyerApproved ? (
                  <Badge variant="teal" icon={<CheckCircle2 className="w-3.5 h-3.5" />}>
                    {tr('Buyer-Approved', 'বায়ার-অনুমোদিত')}
                  </Badge>
                ) : (
                  <Badge variant="amber" icon={<Info className="w-3.5 h-3.5" />}>
                    {tr('Requires Buyer Waiver', 'বায়ার ওয়েভার প্রয়োজন')}
                  </Badge>
                )}
              </div>
            </div>

            {/* On-time sparkline */}
            <div className="pt-2 border-t border-slate-100">
              <div className="text-[11px] font-medium text-slate-500 mb-1">
                {tr('6-Lot On-Time Delivery Sparkline (%)', '৬-লট সময়মতো ডেলিভারি গ্রাফ (%)')}
              </div>
              <div className="h-16 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={sup.sparkline}>
                    <YAxis domain={[0, 100]} hide />
                    <XAxis dataKey="wk" hide />
                    <Tooltip formatter={(v: number) => `${v}%`} />
                    <Line
                      type="monotone"
                      dataKey="onTime"
                      stroke={
                        sup.riskLevel === 'critical'
                          ? '#EF4444'
                          : sup.riskLevel === 'warning'
                          ? '#F59E0B'
                          : '#14B8A6'
                      }
                      strokeWidth={2}
                      dot={{ r: 2.5 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </Card>
        ))}
      </div>

      {/* Feature Importance Bar Chart + Locked Cross-Factory Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                {state.apiMode === 'live'
                  ? tr('Delay Risk Model Feature Importance', 'বিলম্ব ঝুঁকি মডেলের প্রধান কারণসমূহ')
                  : tr('Delay Risk Model Feature Importance (Simulated)', 'বিলম্ব ঝুঁকি মডেলের প্রধান কারণ (সিমুলেটেড)')}
              </h2>
              <p className="text-xs text-slate-500">
                {tr(
                  "Drivers explaining Supplier B's 0.84 risk score",
                  'সাপ্লায়ার বি-এর উচ্চ ঝুঁকি স্কোরের মূল কারণ',
                )}
              </p>
            </div>
            <Badge variant="neutral">{tr('Explainable Score', 'ব্যাখ্যাযোগ্য স্কোর')}</Badge>
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={importance}
                layout="vertical"
                margin={{ top: 4, right: 20, left: 20, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11, fill: '#64748B' }} />
                <YAxis
                  dataKey="feature"
                  type="category"
                  width={135}
                  tick={{ fontSize: 11, fill: '#334155' }}
                />
                <Tooltip formatter={(v: number) => `${v}%`} />
                <Bar dataKey="weightPct" name="Importance %" fill="#0B1530" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <div className="flex flex-col justify-between gap-4">
          <LockedPanel
            title={tr('Cross-Factory SLA Benchmarks', 'ক্রস-ফ্যাক্টরি এসএলএ বেঞ্চমার্ক')}
            reason={tr(
              'Cross-factory SLA benchmarks unlock when 5+ factories join (k-anonymity k >= 5).',
              '৫ বা ততোধিক ফ্যাক্টরি যুক্ত হলে ক্রস-ফ্যাক্টরি বেঞ্চমার্ক চালু হবে (k-anonymity k >= 5)।',
            )}
            badgeText={tr('k-Anonymity Locked', 'কে-অ্যানোনিমিটি লক')}
          />
          <Card className="bg-[#0B1530] text-white border-slate-800">
            <h3 className="text-sm font-bold text-teal-300">
              {tr('Cold-Start Safety for New Vendors', 'নতুন সরবরাহকারীর জন্য কোল্ড-স্টার্ট সুরক্ষা')}
            </h3>
            <p className="text-xs text-slate-300 mt-1.5 leading-relaxed">
              {tr(
                'When a supplier like Dyeing House D has fewer than 60 days of verified challan logs, Guardian AI disables ML risk weights and activates deterministic SLA priors so buyers and merchandisers never mistake missing history for reliability.',
                'ডাইং হাউস ডি-এর মতো কোনো নতুন সরবরাহকারীর ৬০ দিনের কম যাচাইকৃত চালান লগ থাকলে গার্ডিয়ান এআই এমএল স্কোর বন্ধ রেখে নিরাপদ নিয়ম-ভিত্তিক সতর্কতা চালু করে।',
              )}
            </p>
          </Card>
        </div>
      </div>
    </div>
  );
};
