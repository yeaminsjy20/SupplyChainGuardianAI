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
import { CRITICAL_ALERTS } from '../data/alerts';
import { OTIF_12W_TREND } from '../data/suppliers';
import { Badge, Button, Card, KpiCard, LockedPanel, RiskChip } from '../components/ui';
import { bomRequired, deficit, formatCurrency, switchNetSavings } from '../lib/calc';
import { PO409_BOM } from '../data/bom';

export const DashboardPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse } = useApp();
  const navigate = useNavigate();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);

  // Enforce strict buyer-level scoping for Buying House role
  const visiblePos = isBuyingHouse
    ? state.pos.filter((po) => po.buyerCode === state.buyerScope)
    : state.pos;

  const visibleAlerts = isBuyingHouse
    ? CRITICAL_ALERTS.filter((a) => a.buyerCode === state.buyerScope)
    : CRITICAL_ALERTS;

  const atRiskPos = visiblePos.filter((po) => po.risk !== 'healthy');
  const totalAirFreightRisk = visiblePos.reduce((acc, po) => acc + po.airFreightRiskUsd, 0);
  const exposedCount = visiblePos.filter((po) => po.airFreightRiskUsd > 0).length;

  const po409Bom = state.bomByPo['PO #409'] ?? PO409_BOM;
  const yarnItem = po409Bom.find((b) => b.isYarn);
  const wastagePct = state.wastagePctByPo['PO #409'] ?? 10;
  const po409Req = yarnItem?.gramsPerUnit
    ? bomRequired(yarnItem.poQty, yarnItem.gramsPerUnit, wastagePct)
    : 2200;
  const po409Free = yarnItem ? Math.max(0, yarnItem.onHand - yarnItem.allocated) : 800;
  const po409DeficitKg = deficit(po409Req, po409Free);
  const supplierB = state.liveSuppliers?.find((s) => s.id === 'supplier-b');
  const supplierBRisk = supplierB ? supplierB.riskScore.toFixed(2) : '0.84';

  const allApproved = state.approvals.every((d) => d.status === 'Approved');
  const decisionLatency = allApproved ? '14 mins' : '3.2 days';

  const inp = state.switchInputs;
  const effectiveAirFreight = inp.partialAirFreight
    ? Math.round(inp.airFreightUsd * 0.5)
    : inp.airFreightUsd;
  const liveSavings = switchNetSavings(effectiveAirFreight, inp.millPremiumUsd, inp.udFeeUsd);

  const airFreightByPo = visiblePos
    .filter((po) => po.airFreightRiskUsd > 0)
    .map((po) => ({ po: po.poNumber, riskUsd: po.airFreightRiskUsd }));

  const riskMixData = [
    {
      name: tr('Low Risk', 'কম ঝুঁকি'),
      value: visiblePos.filter((p) => p.risk === 'healthy').length,
      color: '#22C55E',
    },
    {
      name: tr('Watchlist', 'পর্যবেক্ষণ'),
      value: visiblePos.filter((p) => p.risk === 'warning').length,
      color: '#F59E0B',
    },
    {
      name: tr('Critical', 'সংকটজনক'),
      value: visiblePos.filter((p) => p.risk === 'critical').length,
      color: '#EF4444',
    },
  ];

  const vesselTimeline = visiblePos
    .filter((po) => po.daysToCutoff <= 14)
    .sort((a, b) => a.daysToCutoff - b.daysToCutoff);

  const isMerchandiser = state.role === 'Merchandiser';

  return (
    <div className="space-y-6">
      {/* Recommended Next Action Banner (hidden for Buying House or when dismissed) */}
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
                <Badge variant="teal">{tr('Recommended Next Action', 'প্রস্তাবিত পরবর্তী পদক্ষেপ')}</Badge>
                <Badge variant="red" icon={<AlertOctagon className="w-3 h-3" aria-hidden="true" />}>
                  {tr(`PO #409 · Risk ${supplierBRisk}`, `পিও #৪০৯ · ঝুঁকি ${supplierBRisk}`)}
                </Badge>
              </div>
              <p className="text-sm font-medium text-slate-100 leading-relaxed">
                {bn ? (
                  <>
                    সাপ্লায়ার বি-এর বিলম্ব ঝুঁকি {supplierBRisk} (পিও #৪০৯-এ {po409DeficitKg.toLocaleString()} কেজি ঘাটতি)।
                    বায়ার-অনুমোদিত মিল সি-তে সুইচ করলে সাশ্রয়{' '}
                    <span className="text-teal-300 font-bold tabular-nums">
                      ~{formatCurrency(liveSavings)}
                    </span>{' '}
                    (লাইভ বিওএম ও ফ্রেইট মডেল)।
                  </>
                ) : (
                  <>
                    Recommended next action: Supplier B delay risk {supplierBRisk} on PO #409 ({po409DeficitKg.toLocaleString()} kg deficit).
                    Switching to Buyer-Approved Mill C saves{' '}
                    <span className="text-teal-300 font-bold tabular-nums">
                      ~{formatCurrency(liveSavings)}
                    </span>{' '}
                    (live BOM &amp; freight model).
                  </>
                )}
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
              variant="ghost"
              size="sm"
              onClick={() => dispatch({ type: 'DISMISS_RECOMMENDED_BANNER' })}
              icon={<X className="w-3.5 h-3.5" />}
              className="bg-white/10 text-white border border-white/25 hover:bg-white/20"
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
            {isBuyingHouse
              ? tr(
                  `Buyer-safe view active (${state.buyerScope} only): factory unit prices, CM costs, and other buyers' POs are masked.`,
                  `বায়ার-নিরাপদ ভিউ সক্রিয় (শুধু ${state.buyerScope}): ফ্যাক্টরির মূল্য, সিএম খরচ ও অন্য বায়ারদের পিও গোপন রাখা হয়েছে।`,
                )
              : state.role === 'Factory MD'
              ? tr(
                  `Executive financial & approval view active across ${visiblePos.length} POs.`,
                  `${visiblePos.length}টি পিও জুড়ে নির্বাহী আর্থিক ও অনুমোদন ভিউ সক্রিয়।`,
                )
              : tr(
                  'Operational merchandising view active: PO #409 flagged for immediate Switch review.',
                  'অপারেশনাল মার্চেন্ডাইজিং ভিউ সক্রিয়: তাৎক্ষণিক সুইচ পর্যালোচনার জন্য পিও #৪০৯ চিহ্নিত।',
                )}
          </span>
        </div>
      </div>

      {/* 5 Live KPI Cards with Role-Safe CTAs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          label={t.kpis.activePos}
          value={String(visiblePos.length)}
          subtext={tr(`${atRiskPos.length} watchlist / at risk`, `${atRiskPos.length}টি পর্যবেক্ষণ / ঝুঁকিপূর্ণ`)}
          tone="teal"
          icon={<Activity className="w-4 h-4 text-teal-600" />}
          badge={<Badge variant="teal">{tr(`${visiblePos.length} Active`, `${visiblePos.length} সক্রিয়`)}</Badge>}
          cta={{ label: t.buttons.viewAllPos, ariaLabel: t.buttons.viewAllPos, onClick: () => navigate('/pos') }}
        />

        <KpiCard
          label={t.kpis.airFreightRisk}
          value={formatCurrency(totalAirFreightRisk)}
          subtext={isBuyingHouse ? t.hiddenPrivacy : tr(`Across ${exposedCount} exposed POs`, `${exposedCount}টি ঝুঁকিপূর্ণ পিও-তে`)}
          tone={isBuyingHouse ? 'default' : totalAirFreightRisk > 0 ? 'red' : 'green'}
          locked={isBuyingHouse}
          lockedText={t.hiddenPrivacy}
          icon={
            isBuyingHouse ? (
              <Lock className="w-4 h-4 text-slate-500" />
            ) : (
              <DollarSign className="w-4 h-4 text-red-600" />
            )
          }
          badge={
            isBuyingHouse ? (
              <Badge variant="neutral" icon={<Lock className="w-3 h-3" />}>
                {tr('Privacy Guard', 'গোপনীয়তা সুরক্ষা')}
              </Badge>
            ) : (
              <RiskChip
                level={totalAirFreightRisk > 0 ? 'critical' : 'healthy'}
                label={totalAirFreightRisk > 0 ? tr('High Exposure', 'উচ্চ ঝুঁকি') : tr('Mitigated', 'নিয়ন্ত্রিত')}
              />
            )
          }
          cta={{ label: t.buttons.openSwitchSimulator, ariaLabel: t.buttons.openSwitchSimulator, onClick: () => navigate('/switch') }}
        />

        <KpiCard
          label={t.kpis.otif}
          value="86%"
          subtext={`${t.common.target}: 95%`}
          tone="amber"
          icon={<AlertTriangle className="w-4 h-4 text-amber-600" />}
          badge={<RiskChip level="warning" label={tr('-9 pts vs target', 'লক্ষ্যের চেয়ে -৯')} />}
          cta={{ label: t.buttons.reviewAtRiskPos, ariaLabel: t.buttons.reviewAtRiskPos, onClick: () => navigate('/pos?risk=high') }}
        />

        <KpiCard
          label={t.kpis.yarnDeficit}
          value={`${po409DeficitKg.toLocaleString()} kg`}
          subtext={tr('Cut-off in 9 days', 'কাট-অফ ৯ দিন বাকি')}
          tone={po409DeficitKg > 0 ? 'red' : 'green'}
          icon={<PackageX className="w-4 h-4 text-red-600" />}
          badge={
            <RiskChip
              level={po409DeficitKg > 0 ? 'critical' : 'healthy'}
              label={po409DeficitKg > 0 ? tr('Critical Deficit', 'গুরুতর ঘাটতি') : tr('Covered', 'পূর্ণ')}
            />
          }
          cta={{
            label: isMerchandiser ? t.buttons.viewBomMrp : t.buttons.viewAllPos,
            ariaLabel: isMerchandiser ? t.buttons.viewBomMrp : t.buttons.viewAllPos,
            onClick: () => navigate(isMerchandiser ? '/bom' : '/pos'),
          }}
        />

        <KpiCard
          label={t.kpis.latency}
          value={bn ? (allApproved ? '১৪ মিনিট' : '৩.২ দিন') : decisionLatency}
          subtext={`${t.common.target}: ${tr('<2 hrs', '<২ ঘণ্টা')}`}
          tone={allApproved ? 'green' : 'amber'}
          icon={<Clock className="w-4 h-4 text-amber-600" />}
          badge={
            <RiskChip
              level={allApproved ? 'healthy' : 'warning'}
              label={allApproved ? tr('Target Met', 'লক্ষ্য অর্জিত') : tr('Action Needed', 'পদক্ষেপ প্রয়োজন')}
            />
          }
          cta={{
            label: isBuyingHouse ? t.buttons.openSwitchSimulator : t.buttons.generateApprovalDrafts,
            ariaLabel: isBuyingHouse ? t.buttons.openSwitchSimulator : t.buttons.generateApprovalDrafts,
            onClick: () => navigate(isBuyingHouse ? '/switch' : '/approvals'),
          }}
        />
      </div>

      {/* 3 Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card>
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">{tr('OTIF 12-Week Trend', 'ওটিআইএফ ১২ সপ্তাহের ধারা')}</h2>
              <p className="text-xs text-slate-500">{tr('Latest 86% vs 95% target', 'সর্বশেষ ৮৬% বনাম ৯৫% লক্ষ্য')}</p>
            </div>
            <Badge variant="amber">86%</Badge>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={OTIF_12W_TREND} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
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

        <Card>
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">{tr('Air-Freight Exposure by PO', 'পিও অনুযায়ী এয়ার-ফ্রেইট ঝুঁকি')}</h2>
              <p className="text-xs text-slate-500">
                {isBuyingHouse
                  ? t.hiddenPrivacy
                  : tr(`At-risk shipments (${formatCurrency(totalAirFreightRisk)} total)`, `ঝুঁকিপূর্ণ শিপমেন্ট (মোট ${formatCurrency(totalAirFreightRisk)})`)}
              </p>
            </div>
            {!isBuyingHouse && <Badge variant="red">{tr('PO #409 Peak', 'পিও #৪০৯ সর্বোচ্চ')}</Badge>}
          </div>
          {isBuyingHouse ? (
            <LockedPanel
              title={tr('Air-Freight Cost Breakdown Masked', 'এয়ার-ফ্রেইট খরচের বিবরণ গোপনকৃত')}
              reason={tr(
                'Buying House role views ETD & vessel cut-off status without factory freight or CM cost exposure.',
                'বায়িং হাউস ভূমিকা ফ্যাক্টরির ফ্রেইট বা সিএম খরচ ছাড়াই ইটিডি ও জাহাজ কাট-অফ দেখে।',
              )}
              badgeText={tr('Privacy Guard', 'গোপনীয়তা সুরক্ষা')}
            />
          ) : (
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={airFreightByPo} margin={{ top: 8, right: 12, left: -6, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="po" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip formatter={(val: number) => formatCurrency(val)} />
                  <Bar dataKey="riskUsd" name="Exposure ($)" fill="#EF4444" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">{tr('PO Supplier Risk Mix', 'পিও সরবরাহকারী ঝুঁকির অনুপাত')}</h2>
              <p className="text-xs text-slate-500">
                {tr(`${visiblePos.length} active POs by live risk status`, `লাইভ ঝুঁকি অনুযায়ী ${visiblePos.length}টি সক্রিয় পিও`)}
              </p>
            </div>
            <Badge variant="neutral">n = {visiblePos.length}</Badge>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={riskMixData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={42}
                  outerRadius={68}
                  paddingAngle={3}
                >
                  {riskMixData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="flex items-center justify-center gap-4 text-xs mt-1">
            {riskMixData.map((item) => (
              <div key={item.name} className="flex items-center gap-1.5">
                <span
                  className="w-2.5 h-2.5 rounded-full inline-block"
                  style={{ backgroundColor: item.color }}
                />
                <span className="text-slate-600">
                  {item.name}: <strong className="text-slate-900">{item.value}</strong>
                </span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Bottom Grid: Alerts + 14-Day Chattogram Vessel Cut-Off Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <AlertOctagon className="w-4 h-4 text-red-600" aria-hidden="true" />
              <h2 className="text-sm font-bold text-slate-900">{tr('Critical & Watch Alerts', 'সংকটজনক ও পর্যবেক্ষণ সতর্কতা')}</h2>
            </div>
            <Badge variant="red">{tr(`${visibleAlerts.length} active`, `${visibleAlerts.length}টি সক্রিয়`)}</Badge>
          </div>
          <div className="space-y-3">
            {visibleAlerts.map((alert) => {
              const safeRoute =
                isBuyingHouse && (alert.targetRoute === '/bom' || alert.targetRoute === '/approvals')
                  ? '/pos'
                  : alert.targetRoute;
              return (
                <div
                  key={alert.id}
                  className="p-3.5 rounded-xl border border-slate-200 hover:border-slate-300 bg-slate-50/70 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <RiskChip level={alert.severity} />
                      <span className="text-xs font-bold text-slate-900">{alert.poNumber}</span>
                      <span className="text-xs text-slate-500">{alert.buyerCode}</span>
                    </div>
                    <p className="text-xs font-semibold text-slate-800">
                      {alert.poNumber === 'PO #409'
                        ? `${po409DeficitKg.toLocaleString()} kg Combed Yarn Deficit · Cut-off in 9d`
                        : alert.title}
                    </p>
                    <p className="text-xs text-slate-600">
                      {isBuyingHouse ? alert.buyingHouseCause : alert.cause}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant={alert.severity === 'critical' ? 'primary' : 'outline'}
                    onClick={() => navigate(safeRoute)}
                    className="shrink-0"
                  >
                    {t.buttons.review}
                  </Button>
                </div>
              );
            })}
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Ship className="w-4 h-4 text-teal-600" aria-hidden="true" />
              <h2 className="text-sm font-bold text-slate-900">
                {tr('14-Day Chattogram Vessel Cut-Off Timeline', '১৪ দিনের চট্টগ্রাম জাহাজ কাট-অফ সময়সূচি')}
              </h2>
            </div>
            <Badge variant="teal">{tr(`${vesselTimeline.length} POs`, `${vesselTimeline.length}টি পিও`)}</Badge>
          </div>
          <div className="space-y-2.5 max-h-[380px] overflow-y-auto pr-1">
            {vesselTimeline.map((po) => (
              <div
                key={po.id}
                onClick={() => navigate(po.poNumber === 'PO #409' ? '/switch' : '/pos')}
                className="p-3 rounded-xl border border-slate-200 hover:border-teal-400 cursor-pointer transition-colors flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold text-slate-900">{po.poNumber}</span>
                    <span className="text-xs text-slate-500">{po.buyerCode}</span>
                    <RiskChip level={po.risk} />
                  </div>
                  <div className="text-xs text-slate-600 truncate mt-0.5">
                    {po.vesselName} · ETD {po.etd}
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <Badge
                    variant={
                      po.risk === 'critical' ? 'red' : po.daysToCutoff <= 7 ? 'amber' : 'neutral'
                    }
                  >
                    {po.daysToCutoff} {t.common.daysLeft}
                  </Badge>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
};
