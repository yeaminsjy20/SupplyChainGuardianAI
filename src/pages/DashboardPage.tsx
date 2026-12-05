import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Clock,
  DollarSign,
  Lock,
  PackageX,
  Ship,
  Sparkles,
  X,
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import { useApp } from '../context/AppContext';
import { ACTIVE_POS, CHATTOGRAM_CUTOFF_14D } from '../data/pos';
import { CRITICAL_ALERTS } from '../data/alerts';
import { OTIF_12W_TREND, SUPPLIER_RISK_DISTRIBUTION } from '../data/suppliers';
import { Badge, Button, Card, KpiCard, LockedPanel, RiskChip } from '../components/ui';
import { formatCurrency, switchNetSavings } from '../lib/calc';

const AIR_FREIGHT_BY_PO = ACTIVE_POS.filter((po) => po.airFreightRiskUsd > 0).map((po) => ({
  po: po.poNumber,
  riskUsd: po.airFreightRiskUsd,
}));

export const DashboardPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse } = useApp();
  const navigate = useNavigate();

  const inp = state.switchInputs;
  const effectiveAirFreight = inp.partialAirFreight
    ? Math.round(inp.airFreightUsd * 0.5)
    : inp.airFreightUsd;
  const liveSavings = switchNetSavings(effectiveAirFreight, inp.millPremiumUsd, inp.udFeeUsd);

  return (
    <div className="space-y-6">
      {/* Recommended Next Action Banner (hidden for Buying House or when dismissed for session) */}
      {!isBuyingHouse && !state.recommendedBannerDismissed && (
        <div
          role="region"
          aria-label="Recommended next action"
          className="rounded-xl bg-[#0B1530] text-white border border-teal-500/40 p-4 sm:p-5 shadow-md flex flex-col lg:flex-row lg:items-center justify-between gap-4"
        >
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-teal-500/20 border border-teal-400/40 text-teal-300 flex items-center justify-center shrink-0 mt-0.5">
              <Sparkles className="w-4 h-4" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="teal">Recommended Next Action</Badge>
                <Badge variant="red" icon={<AlertOctagon className="w-3 h-3" aria-hidden="true" />}>
                  PO #409 · Risk 0.84
                </Badge>
              </div>
              <p className="text-sm font-medium text-slate-100 leading-relaxed">
                Recommended next action: Supplier B delay risk 0.84 on PO #409. Switching to
                Buyer-Approved Mill C saves{' '}
                <span className="text-teal-300 font-bold tabular-nums">
                  ~{formatCurrency(liveSavings)}
                </span>{' '}
                (computed live from <code>calc.ts</code>).
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              variant="primary"
              size="sm"
              onClick={() => navigate('/switch')}
              icon={<ArrowRight className="w-3.5 h-3.5" />}
            >
              {t.buttons.openSwitchSimulator}
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => dispatch({ type: 'DISMISS_RECOMMENDED_BANNER' })}
              icon={<X className="w-3.5 h-3.5" />}
              className="bg-white/10 text-white border-white/25 hover:bg-white/20"
            >
              {t.buttons.dismiss}
            </Button>
          </div>
        </div>
      )}

      {/* Role Context Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white rounded-xl border border-slate-200 px-4 py-3 shadow-sm">
        <div className="flex items-center gap-2 text-xs text-slate-600">
          <Badge variant="navy">{t.roles[state.role]}</Badge>
          <span>
            {state.role === 'Buying House'
              ? 'Buyer-safe view active: factory unit prices and CM costs are masked.'
              : state.role === 'Factory MD'
              ? 'Executive financial & approval view active across 24 POs.'
              : 'Operational merchandising view active: PO #409 flagged for immediate Switch review.'}
          </span>
        </div>
      </div>

      {/* 5 KPI Cards with CTA Buttons */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          label={t.kpis.activePos}
          value="24"
          subtext="5 watchlist / at risk"
          tone="teal"
          icon={<Activity className="w-4 h-4 text-teal-600" aria-hidden="true" />}
          badge={<Badge variant="teal">24 Active</Badge>}
          cta={{
            label: t.buttons.viewAllPos,
            ariaLabel: `${t.buttons.viewAllPos} — Active POs (24)`,
            onClick: () => navigate('/pos'),
          }}
        />
        <KpiCard
          label={t.kpis.airFreightRisk}
          value="$84,000"
          subtext="Across 5 exposed POs"
          tone="red"
          locked={isBuyingHouse}
          lockedText={t.hiddenPrivacy}
          icon={<DollarSign className="w-4 h-4 text-red-600" aria-hidden="true" />}
          badge={
            <Badge variant="red" icon={<AlertOctagon className="w-3 h-3" aria-hidden="true" />}>
              High Exposure
            </Badge>
          }
          cta={{
            label: t.buttons.openSwitchSimulator,
            ariaLabel: `${t.buttons.openSwitchSimulator} — Air-Freight $ at Risk`,
            onClick: () => navigate('/switch'),
          }}
        />
        <KpiCard
          label={t.kpis.otif}
          value="86%"
          subtext={`${t.common.target}: 95%`}
          tone="amber"
          icon={<AlertTriangle className="w-4 h-4 text-amber-600" aria-hidden="true" />}
          badge={
            <Badge variant="amber" icon={<AlertTriangle className="w-3 h-3" aria-hidden="true" />}>
              -9 pts vs target
            </Badge>
          }
          cta={{
            label: t.buttons.reviewAtRiskPos,
            ariaLabel: `${t.buttons.reviewAtRiskPos} — filter High risk POs`,
            onClick: () => navigate('/pos?risk=high'),
          }}
        />
        <KpiCard
          label={t.kpis.yarnDeficit}
          value="1,400 kg"
          subtext="Cut-off in 9 days"
          tone="red"
          icon={<PackageX className="w-4 h-4 text-red-600" aria-hidden="true" />}
          badge={
            <Badge variant="red" icon={<AlertOctagon className="w-3 h-3" aria-hidden="true" />}>
              Critical Deficit
            </Badge>
          }
          cta={{
            label: t.buttons.viewBomMrp,
            ariaLabel: `${t.buttons.viewBomMrp} — PO #409 Yarn Deficit`,
            onClick: () => navigate('/bom'),
          }}
        />
        <KpiCard
          label={t.kpis.latency}
          value="3.2 days"
          subtext={`${t.common.target}: <2 hrs`}
          tone="amber"
          icon={<Clock className="w-4 h-4 text-amber-600" aria-hidden="true" />}
          badge={
            <Badge variant="amber" icon={<AlertTriangle className="w-3 h-3" aria-hidden="true" />}>
              Action Needed
            </Badge>
          }
          cta={{
            label: t.buttons.generateApprovalDrafts,
            ariaLabel: `${t.buttons.generateApprovalDrafts} — Risk-to-Decision Latency`,
            onClick: () => navigate('/approvals'),
          }}
        />
      </div>

      {/* Role-specific Buying House Privacy Notice */}
      {isBuyingHouse && (
        <LockedPanel
          title="Unit Prices & Cut-and-Make (CM) Margins Masked"
          reason="Buying House role hides factory unit prices, CM costs, recommended cost-savings banners, and factory air-freight cost breakdowns. Switch to Merchandiser or Factory MD to view internal unit economics."
          badgeText="RBAC Policy"
        />
      )}

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* OTIF 12-week Line */}
        <Card className="lg:col-span-1">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">OTIF 12-Week Trend</h2>
              <p className="text-xs text-slate-500">Latest 86% vs 95% target</p>
            </div>
            <Badge variant="amber">86%</Badge>
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={OTIF_12W_TREND} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="week" tick={{ fontSize: 11, fill: '#64748B' }} />
                <YAxis domain={[70, 100]} tick={{ fontSize: 11, fill: '#64748B' }} />
                <Tooltip />
                <Line
                  type="monotone"
                  dataKey="target"
                  name="Target %"
                  stroke="#94A3B8"
                  strokeDasharray="4 4"
                  dot={false}
                />
                <Line
                  type="monotone"
                  dataKey="otif"
                  name="OTIF %"
                  stroke="#14B8A6"
                  strokeWidth={2.5}
                  dot={{ r: 3 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        {/* Air-Freight $ at Risk by PO Bar */}
        <Card className="lg:col-span-1">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">Air-Freight Exposure by PO</h2>
              <p className="text-xs text-slate-500">Top 5 at-risk shipments ($84,000 total)</p>
            </div>
            <Badge variant="red">PO #409 Peak</Badge>
          </div>
          {isBuyingHouse ? (
            <div className="h-56 flex flex-col items-center justify-center text-center px-4 bg-slate-50 rounded-lg border border-dashed border-slate-200">
              <Lock className="w-6 h-6 text-slate-400 mb-2" />
              <p className="text-xs font-semibold text-slate-700">{t.hiddenPrivacy}</p>
              <p className="text-[11px] text-slate-500 mt-1">
                Factory internal air-freight cost exposure is concealed for Buying House accounts.
              </p>
            </div>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={AIR_FREIGHT_BY_PO}
                  margin={{ top: 8, right: 8, left: -10, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="po" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip formatter={(v: number) => formatCurrency(v)} />
                  <Bar dataKey="riskUsd" name="Exposure ($)" fill="#EF4444" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        {/* Supplier Risk Distribution Donut */}
        <Card className="lg:col-span-1">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">PO Supplier Risk Mix</h2>
              <p className="text-xs text-slate-500">24 active POs by supplier reliability</p>
            </div>
            <Badge variant="neutral">n = 24</Badge>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={SUPPLIER_RISK_DISTRIBUTION}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={45}
                  outerRadius={70}
                  paddingAngle={3}
                >
                  {SUPPLIER_RISK_DISTRIBUTION.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="flex flex-wrap justify-center gap-3 pt-1">
            {SUPPLIER_RISK_DISTRIBUTION.map((item) => (
              <div key={item.name} className="flex items-center gap-1.5 text-xs text-slate-700">
                <span
                  className="w-2.5 h-2.5 rounded-full"
                  style={{ backgroundColor: item.color }}
                />
                <span>
                  {item.name}: <strong>{item.value}</strong>
                </span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Bottom Split: Critical Alerts + 14-day Chattogram Vessel Cut-off Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Critical Alerts */}
        <Card>
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <AlertOctagon className="w-4 h-4 text-red-600" aria-hidden="true" />
              <h2 className="text-sm font-bold text-slate-900">Critical & Watch Alerts</h2>
            </div>
            <Badge variant="red">{CRITICAL_ALERTS.length} active</Badge>
          </div>
          <div className="space-y-3">
            {CRITICAL_ALERTS.map((alert) => (
              <div
                key={alert.id}
                className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <RiskChip level={alert.severity} />
                    <span className="text-xs font-bold text-slate-900">{alert.poNumber}</span>
                    <span className="text-xs text-slate-500">{alert.buyerCode}</span>
                  </div>
                  <p className="text-sm font-semibold text-slate-900">{alert.title}</p>
                  <p className="text-xs text-slate-600">{alert.cause}</p>
                </div>
                <Button
                  size="sm"
                  variant={alert.severity === 'critical' ? 'primary' : 'outline'}
                  onClick={() => navigate(alert.targetRoute)}
                  className="shrink-0"
                >
                  {t.buttons.review}
                </Button>
              </div>
            ))}
          </div>
        </Card>

        {/* 14-Day Chattogram Cut-Off Timeline */}
        <Card>
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Ship className="w-4 h-4 text-teal-600" aria-hidden="true" />
              <h2 className="text-sm font-bold text-slate-900">
                14-Day Chattogram Vessel Cut-Off Timeline
              </h2>
            </div>
            <Badge variant="teal">{CHATTOGRAM_CUTOFF_14D.length} POs</Badge>
          </div>
          <div className="space-y-2.5">
            {CHATTOGRAM_CUTOFF_14D.map((po) => (
              <div
                key={po.id}
                onClick={() => navigate(po.poNumber === 'PO #409' ? '/switch' : '/pos')}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    navigate(po.poNumber === 'PO #409' ? '/switch' : '/pos');
                  }
                }}
                className="p-3 rounded-xl border border-slate-200 hover:border-teal-400 bg-white flex flex-wrap items-center justify-between gap-2 cursor-pointer transition-colors"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold text-slate-900">{po.poNumber}</span>
                    <span className="text-xs text-slate-500">{po.buyerCode}</span>
                    <RiskChip level={po.risk} />
                  </div>
                  <p className="text-xs text-slate-600 truncate mt-0.5">
                    {po.vesselName} · ETD {po.etd}
                  </p>
                </div>
                <Badge
                  variant={
                    po.daysToCutoff <= 9 && po.risk === 'critical'
                      ? 'red'
                      : po.daysToCutoff <= 12
                      ? 'amber'
                      : 'green'
                  }
                >
                  {po.daysToCutoff} {t.common.daysLeft}
                </Badge>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
};
