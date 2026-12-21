import React, { useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Leaf,
  Plane,
  RotateCcw,
  Ship,
  CalendarClock,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import {
  co2eAvoided,
  feasibility,
  formatCurrency,
  safeNumber,
  switchNetSavings,
} from '../lib/calc';
import { Badge, Button, Card, LockedPanel, PrivacyValue } from '../components/ui';
import { generateDecisionDrafts, reallocateMoq, saveSwitchDecision } from '../api/client';

export const SwitchPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse, pushToast, refreshLive } = useApp();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const inp = state.switchInputs;

  const poParam = searchParams.get('po');
  const activePoNumber = poParam || state.selectedPoNumber || 'PO #409';

  useEffect(() => {
    if (poParam && poParam !== state.selectedPoNumber) {
      dispatch({ type: 'SET_SELECTED_PO', payload: poParam });
    }
  }, [poParam, state.selectedPoNumber, dispatch]);

  const effectiveAirFreight = inp.partialAirFreight
    ? Math.round(inp.airFreightUsd * 0.5)
    : inp.airFreightUsd;

  const netSavings = switchNetSavings(effectiveAirFreight, inp.millPremiumUsd, inp.udFeeUsd);
  const feas = feasibility(inp.udDays, inp.daysToCutoff, inp.deficitKg, inp.moqKg);
  const co2Saved = co2eAvoided(inp.tonnes, inp.km);

  const recommendedSwitch = feas.feasible && netSavings > 0;
  const millDeliveryDay = feas.millDeliveryDay;

  const updateInput = (patch: Partial<typeof inp>) => {
    const sanitized: Partial<typeof inp> = {};
    for (const [k, v] of Object.entries(patch)) {
      if (typeof v === 'number') {
        (sanitized as Record<string, unknown>)[k] = safeNumber(v, 0);
      } else {
        (sanitized as Record<string, unknown>)[k] = v;
      }
    }
    dispatch({ type: 'UPDATE_SWITCH_INPUTS', payload: sanitized });
  };

  const handleGenerateApprovals = () => {
    if (feas.missesCutoff) {
      pushToast({
        variant: 'error',
        title: 'Gate Blocked: Switch Infeasible',
        description: `Mill C delivers Day ${millDeliveryDay}, exceeding Day ${inp.daysToCutoff} Chattogram cut-off.`,
      });
      return;
    }
    if (state.apiMode === 'live') {
      void (async () => {
        const saved = await saveSwitchDecision({
          po_number: activePoNumber,
          deficit_kg: inp.deficitKg,
          moq_kg: inp.moqKg,
          ud_days: inp.udDays,
          days_to_cutoff: inp.daysToCutoff,
          air_freight_usd: inp.airFreightUsd,
          mill_premium_usd: inp.millPremiumUsd,
          ud_fee_usd: inp.udFeeUsd,
          partial_air_freight: inp.partialAirFreight,
          tonnes: inp.tonnes,
          km: inp.km,
        });
        if (!saved.ok) {
          pushToast({
            variant: 'error',
            title: saved.offline ? 'API unavailable' : `Decision not saved (${saved.status})`,
            description: 'No approval draft was created.',
          });
          return;
        }
        dispatch({ type: 'SET_SAVED_DECISION', payload: saved.body.id });
        const drafts = await generateDecisionDrafts(saved.body.id);
        if (!drafts.ok) {
          pushToast({
            variant: 'error',
            title: drafts.offline ? 'API unavailable' : `Drafts not created (${drafts.status})`,
            description: 'The switch decision was saved, but drafts were not generated.',
          });
          return;
        }
        await refreshLive();
        pushToast({
          variant: 'success',
          title: 'Approval drafts synced from Switch Simulator',
          description: 'Buyer Mill-Waiver, UD Amendment, and Mill C PO drafts are saved on the server.',
        });
        navigate('/approvals');
      })();
      return;
    }
    dispatch({ type: 'GENERATE_APPROVALS_FROM_SWITCH' });
    pushToast({
      variant: 'success',
      title: 'Approval drafts synced from Switch Simulator',
      description: 'Buyer Mill-Waiver, UD Amendment, and Mill C PO #409-R updated for sign-off.',
    });
    navigate('/approvals');
  };

  return (
    <div className="space-y-6">
      {/* Top Result Banner */}
      <div
        className={`rounded-2xl p-5 border-2 shadow-sm flex flex-col lg:flex-row lg:items-center justify-between gap-4 ${
          feas.missesCutoff
            ? 'bg-red-50 border-red-400 text-red-950'
            : recommendedSwitch
            ? 'bg-[#0B1530] border-teal-500 text-white'
            : 'bg-amber-50 border-amber-400 text-amber-950'
        }`}
      >
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={feas.missesCutoff ? 'red' : recommendedSwitch ? 'teal' : 'amber'}>
              {feas.missesCutoff
                ? 'Gate Blocked: Infeasible'
                : recommendedSwitch
                ? 'Recommended: Switch to Buyer-Approved Mill C'
                : 'Review Required'}
            </Badge>
            <Badge variant={feas.missesCutoff ? 'red' : 'green'}>
              Confidence: {feas.confidencePct}%
            </Badge>
            <select
              aria-label="Select PO for Switch Simulator"
              value={activePoNumber}
              onChange={(e) => {
                const val = e.target.value;
                dispatch({ type: 'SET_SELECTED_PO', payload: val });
                setSearchParams({ po: val });
              }}
              className="px-2.5 py-0.5 text-xs font-semibold rounded-full bg-white/90 text-slate-800 border border-slate-300"
            >
              {state.pos.map((p) => (
                <option key={p.poNumber} value={p.poNumber}>
                  {p.poNumber} · {p.buyerCode}
                </option>
              ))}
            </select>
          </div>

          <h2 className="text-xl sm:text-2xl font-bold">
            {feas.missesCutoff ? (
              'Switch infeasible: Mill C delivery misses Chattogram vessel cut-off.'
            ) : isBuyingHouse ? (
              'Mill C Reserve Switch Feasible — Protects Chattogram Vessel Cut-Off'
            ) : (
              <>
                Projected Net Savings:{' '}
                <span
                  className={
                    recommendedSwitch
                      ? 'text-teal-300 tabular-nums'
                      : netSavings >= 0
                      ? 'text-teal-800 tabular-nums'
                      : 'text-red-700 tabular-nums'
                  }
                >
                  {formatCurrency(netSavings)}
                </span>
              </>
            )}
          </h2>

          <p className={`text-xs ${feas.missesCutoff ? 'text-red-800' : recommendedSwitch ? 'text-slate-300' : 'text-amber-800'}`}>
            {feas.missesCutoff
              ? `UD (${inp.udDays}d) + Mill delivery (2d) = Day ${millDeliveryDay}, exceeding Day ${inp.daysToCutoff} Chattogram cut-off. Verdict: ${feas.verdict} (${feas.directive}).`
              : `UD completes Day ${inp.udDays}, Mill C delivers Day ${millDeliveryDay} vs Day ${inp.daysToCutoff} cut-off window. Verdict: ${feas.verdict}.`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            onClick={() => dispatch({ type: 'RESET_SWITCH_INPUTS' })}
            icon={<RotateCcw className="w-3.5 h-3.5" />}
            className="bg-white text-slate-800"
          >
            {t.buttons.reset}
          </Button>
          {!isBuyingHouse && (
            <Button
              variant="primary"
              onClick={handleGenerateApprovals}
              disabled={feas.missesCutoff}
              icon={<ArrowRight className="w-4 h-4" />}
            >
              {t.buttons.generateApprovals}
            </Button>
          )}
        </div>
      </div>

      {/* Feasibility & MOQ Gate Banners */}
      {feas.missesCutoff && (
        <div
          role="alert"
          className="rounded-xl border border-red-400 bg-red-50 p-4 flex items-start gap-3 text-red-900"
        >
          <AlertOctagon className="w-5 h-5 text-red-600 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <p className="text-sm font-bold">
              Switch infeasible: UD amendment misses vessel cut-off.
            </p>
            <p className="text-xs mt-0.5">
              Reduce UD amendment window to &le; {inp.daysToCutoff} days or negotiate a vessel
              rollover before issuing Mill C PO #409-R.
            </p>
          </div>
        </div>
      )}

      {feas.belowMoq && (
        <div
          role="status"
          className="rounded-xl border border-amber-300 bg-amber-50 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-amber-950"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <p className="text-sm font-bold">
                Deadstock-Waste Warning: Deficit ({inp.deficitKg.toLocaleString()} kg) is below Mill C
                MOQ ({inp.moqKg.toLocaleString()} kg)
              </p>
              <p className="text-xs mt-0.5">
                Ordering at Mill C&apos;s {inp.moqKg.toLocaleString()} kg MOQ creates{' '}
                <strong>{feas.deadstockKg.toLocaleString()} kg</strong> residual yarn buffer unless
                reallocated to PO #412.
              </p>
            </div>
          </div>
          {!isBuyingHouse && (
            <Button
              size="sm"
              variant={state.moqAllocatedToPo412 ? 'outline' : 'primary'}
              disabled={state.moqAllocatedToPo412}
              onClick={() => {
                if (state.apiMode === 'live') {
                  void (async () => {
                    if (!state.savedDecisionId) {
                      pushToast({
                        variant: 'warning',
                        title: 'Save the switch decision first',
                        description: 'Generate approval drafts before reserving the MOQ buffer.',
                      });
                      return;
                    }
                    const result = await reallocateMoq({
                      decision_id: state.savedDecisionId,
                      target_po_number: 'PO #412',
                      kg: feas.deadstockKg,
                    });
                    if (!result.ok) {
                      pushToast({
                        variant: 'error',
                        title: result.offline ? 'API unavailable' : `Reallocation blocked (${result.status})`,
                        description: 'PO #412 stock was not changed.',
                      });
                      return;
                    }
                    dispatch({ type: 'MOQ_REALLOCATE', payload: { bufferKg: result.body.reallocated_kg, targetPo: 'PO #412' } });
                    await refreshLive();
                    pushToast({
                      variant: 'success',
                      title: `Allocated ${result.body.reallocated_kg} kg buffer to PO #412`,
                      description: `Remaining surplus ${result.body.remaining_surplus_kg} kg.`,
                    });
                  })();
                  return;
                }
                dispatch({
                  type: 'MOQ_REALLOCATE',
                  payload: { bufferKg: feas.deadstockKg, targetPo: 'PO #412' },
                });
                pushToast({
                  variant: 'success',
                  title: `Allocated ${feas.deadstockKg} kg buffer to PO #412`,
                  description: 'Zero deadstock waste — PO #412 BOM readiness boosted and logged.',
                });
              }}
              className="shrink-0"
            >
              {state.moqAllocatedToPo412
                ? tr('Allocated to PO #412', 'পিও #৪১২-এ বরাদ্দকৃত')
                : tr(`Allocate ${feas.deadstockKg} kg to PO #412`, `পিও #৪১২-এ ${feas.deadstockKg} কেজি বরাদ্দ করুন`)}
            </Button>
          )}
        </div>
      )}

      {/* Side-by-Side Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Option A: Wait + Air Freight */}
        <Card className="border-t-4 border-t-red-500">
          <div className="flex items-start justify-between gap-2 mb-4">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-lg bg-red-50 text-red-600 flex items-center justify-center">
                <Plane className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-slate-900">{tr('Option A: Wait + Air Freight', 'বিকল্প ক: অপেক্ষা + এয়ার ফ্রেইট')}</h3>
                <p className="text-xs text-slate-500">{tr('Stay with Supplier B (+5d projected slip)', 'সাপ্লায়ার বি-তে থাকুন (+৫ দিন সম্ভাব্য বিলম্ব)')}</p>
              </div>
            </div>
            <Badge variant="red">{tr('High Cost & Carbon', 'বেশি খরচ ও কার্বন')}</Badge>
          </div>

          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between py-2 border-b border-slate-100">
              <span className="text-slate-600">
                {inp.partialAirFreight
                  ? tr('Partial Air-Freight Cost (50%)', 'আংশিক এয়ার-ফ্রেইট খরচ (৫০%)')
                  : tr('Air-Freight Total', 'মোট এয়ার-ফ্রেইট খরচ')}
              </span>
              <span className="font-bold text-red-600 tabular-nums">
                <PrivacyValue
                  hidden={isBuyingHouse}
                  hiddenLabel={t.hiddenPrivacy}
                  value={formatCurrency(effectiveAirFreight)}
                />
              </span>
            </div>
            <div className="flex items-center justify-between py-2 border-b border-slate-100">
              <span className="text-slate-600">{tr('§7.2 Penalty Risk (if air skipped)', '§৭.২ জরিমানার ঝুঁকি (এয়ার বাদ দিলে)')}</span>
              <span className="font-semibold text-slate-900">{tr('2% / day after 48h grace', '৪৮ ঘণ্টা পর প্রতিদিন ২%')}</span>
            </div>
            <div className="flex items-center justify-between py-2">
              <span className="text-slate-600">{tr('Transport Carbon Footprint', 'পরিবহন কার্বন ফুটপ্রিন্ট')}</span>
              <span className="font-semibold text-red-700">{tr('High (602 g CO₂e/t·km)', 'উচ্চ (৬০২ g CO₂e/t·km)')}</span>
            </div>
          </div>
        </Card>

        {/* Option B: Switch to Mill C */}
        <Card className="border-t-4 border-t-teal-500">
          <div className="flex items-start justify-between gap-2 mb-4">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-lg bg-teal-50 text-teal-700 flex items-center justify-center">
                <Ship className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  {tr('Option B: Switch to Buyer-Approved Mill C', 'বিকল্প খ: বায়ার-অনুমোদিত মিল সি-তে সুইচ')}
                </h3>
                <p className="text-xs text-slate-500">{tr('Savar EPZ reserve lot · Ocean cut-off met', 'সাভার ইপিজেড রিজার্ভ লট · সমুদ্র কাট-অফ রক্ষিত')}</p>
              </div>
            </div>
            <Badge variant={feas.missesCutoff ? 'red' : 'green'}>
              {feas.missesCutoff ? tr('Cut-off Missed', 'কাট-অফ মিস') : tr('On-Time Ocean', 'সময়মতো সমুদ্রপথ')}
            </Badge>
          </div>

          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between py-2 border-b border-slate-100">
              <span className="text-slate-600">{tr('Mill C Yarn Premium', 'মিল সি সুতার প্রিমিয়াম')}</span>
              <span className="font-semibold text-slate-900 tabular-nums">
                <PrivacyValue
                  hidden={isBuyingHouse}
                  hiddenLabel={t.hiddenPrivacy}
                  value={`+${formatCurrency(inp.millPremiumUsd)}`}
                />
              </span>
            </div>
            <div className="flex items-center justify-between py-2 border-b border-slate-100">
              <span className="text-slate-600">{tr('BGMEA UD Amendment Fee', 'বিজিএমইএ ইউডি সংশোধন ফি')}</span>
              <span className="font-semibold text-slate-900 tabular-nums">
                <PrivacyValue
                  hidden={isBuyingHouse}
                  hiddenLabel={t.hiddenPrivacy}
                  value={`+${formatCurrency(inp.udFeeUsd)}`}
                />
              </span>
            </div>
            <div className="flex items-center justify-between py-2">
              <span className="text-slate-700 font-semibold">{tr('Net Savings vs Air Freight', 'এয়ার ফ্রেইটের তুলনায় নিট সাশ্রয়')}</span>
              <span className="text-lg font-bold text-teal-700 tabular-nums">
                <PrivacyValue
                  hidden={isBuyingHouse}
                  hiddenLabel={t.hiddenPrivacy}
                  value={formatCurrency(netSavings)}
                />
              </span>
            </div>
          </div>
        </Card>
      </div>

      {/* Editable Simulation Controls */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div>
            <h3 className="text-sm font-bold text-slate-900">
              {tr(
                'Interactive Switch Parameters (Live Feasibility & Cost Simulator)',
                'ইন্টারেক্টিভ সুইচ প্যারামিটার (লাইভ সম্ভাব্যতা ও খরচ সিমুলেটর)',
              )}
            </h3>
            <p className="text-xs text-slate-500">
              {tr(
                'Adjust any parameter to test UD cut-off gates, MOQ deadstock warnings, and net savings',
                'ইউডি কাট-অফ গেট, এমওকিউ সতর্কতা ও নিট সাশ্রয় পরীক্ষা করতে মান পরিবর্তন করুন',
              )}
            </p>
          </div>
          <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700 cursor-pointer bg-slate-100 px-3 py-1.5 rounded-lg border border-slate-200">
            <input
              type="checkbox"
              checked={inp.partialAirFreight}
              onChange={(e) => updateInput({ partialAirFreight: e.target.checked })}
              className="accent-teal-600 rounded"
            />
            <span>{tr('Partial Air-Freight Mode (50% split)', 'আংশিক এয়ার-ফ্রেইট মোড (৫০% ভাগ)')}</span>
          </label>
        </div>

        {isBuyingHouse && (
          <div className="mb-4">
            <LockedPanel
              title="Factory Unit Cost & Freight Inputs Masked"
              reason="Air-freight cost, Mill C price premium, and UD fee inputs are hidden in Buying House mode."
            />
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <label htmlFor="inp-deficit" className="block text-xs font-semibold text-slate-700 mb-1">
              {tr('Yarn Deficit (kg)', 'সুতার ঘাটতি (কেজি)')}
            </label>
            <input
              id="inp-deficit"
              type="number"
              min={0}
              step={50}
              value={inp.deficitKg}
              onChange={(e) => updateInput({ deficitKg: Math.max(0, Number(e.target.value)) })}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="inp-moq" className="block text-xs font-semibold text-slate-700 mb-1">
              {tr('Mill C MOQ (kg)', 'মিল সি এমওকিউ (কেজি)')}
            </label>
            <input
              id="inp-moq"
              type="number"
              min={0}
              step={100}
              value={inp.moqKg}
              onChange={(e) => updateInput({ moqKg: Math.max(0, Number(e.target.value)) })}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="inp-ud-days" className="block text-xs font-semibold text-slate-700 mb-1">
              UD Amendment Window (days): <strong>{inp.udDays}d</strong>
            </label>
            <input
              id="inp-ud-days"
              type="range"
              min={2}
              max={12}
              step={1}
              value={inp.udDays}
              onChange={(e) => updateInput({ udDays: Number(e.target.value) })}
              className="w-full accent-teal-600 mt-2 cursor-pointer"
            />
            <div className="flex justify-between text-[11px] text-slate-400">
              <span>2d (typical)</span>
              <span>5d</span>
              <span>12d (test gate)</span>
            </div>
          </div>

          <div>
            <label htmlFor="inp-cutoff" className="block text-xs font-semibold text-slate-700 mb-1">
              Days to Vessel Cut-Off
            </label>
            <input
              id="inp-cutoff"
              type="number"
              min={1}
              max={30}
              value={inp.daysToCutoff}
              onChange={(e) => updateInput({ daysToCutoff: Math.max(1, Number(e.target.value)) })}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
            />
          </div>

          {!isBuyingHouse && (
            <>
              <div>
                <label htmlFor="inp-air" className="block text-xs font-semibold text-slate-700 mb-1">
                  Air-Freight Total ($)
                </label>
                <input
                  id="inp-air"
                  type="number"
                  min={0}
                  step={500}
                  value={inp.airFreightUsd}
                  onChange={(e) =>
                    updateInput({ airFreightUsd: Math.max(0, Number(e.target.value)) })
                  }
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
                />
              </div>

              <div>
                <label
                  htmlFor="inp-premium"
                  className="block text-xs font-semibold text-slate-700 mb-1"
                >
                  Mill C Yarn Premium ($)
                </label>
                <input
                  id="inp-premium"
                  type="number"
                  min={0}
                  step={50}
                  value={inp.millPremiumUsd}
                  onChange={(e) =>
                    updateInput({ millPremiumUsd: Math.max(0, Number(e.target.value)) })
                  }
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
                />
              </div>

              <div>
                <label htmlFor="inp-ud-fee" className="block text-xs font-semibold text-slate-700 mb-1">
                  UD Amendment Fee ($)
                </label>
                <input
                  id="inp-ud-fee"
                  type="number"
                  min={0}
                  step={25}
                  value={inp.udFeeUsd}
                  onChange={(e) => updateInput({ udFeeUsd: Math.max(0, Number(e.target.value)) })}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
                />
              </div>
            </>
          )}
        </div>
      </Card>

      {/* Timeline Graphic + CO2e Avoided */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <div className="flex items-center gap-2 mb-4">
            <CalendarClock className="w-4 h-4 text-teal-600" />
            <h3 className="text-sm font-bold text-slate-900">
              Execution Timeline: PO #409 Switch to Vessel Cut-Off
            </h3>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            {[
              { step: 'Day 0 (Today)', title: 'PO & Waiver Issued', status: 'done' },
              {
                step: `Day ${inp.udDays}`,
                title: 'UD Amendment Cleared',
                status: feas.missesCutoff ? 'error' : 'done',
              },
              {
                step: `Day ${millDeliveryDay}`,
                title: 'Mill C Yarn Delivery',
                status: millDeliveryDay > inp.daysToCutoff ? 'warn' : 'done',
              },
              {
                step: `Day ${inp.daysToCutoff}`,
                title: 'Chattogram Cut-Off',
                status: feas.missesCutoff ? 'error' : 'done',
              },
            ].map((node) => (
              <div
                key={node.title}
                className={`p-3 rounded-xl border text-xs space-y-1 ${
                  node.status === 'error'
                    ? 'bg-red-50 border-red-300 text-red-900'
                    : node.status === 'warn'
                    ? 'bg-amber-50 border-amber-300 text-amber-900'
                    : 'bg-teal-50/70 border-teal-200 text-slate-900'
                }`}
              >
                <div className="font-bold uppercase tracking-wide text-[11px]">{node.step}</div>
                <div className="font-semibold flex items-center gap-1.5">
                  {node.status === 'error' ? (
                    <AlertOctagon className="w-3.5 h-3.5 text-red-600 shrink-0" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5 text-teal-600 shrink-0" />
                  )}
                  <span>{node.title}</span>
                </div>
              </div>
            ))}
          </div>
        </Card>

        {/* CO2e Avoided */}
        <Card className="border-t-4 border-t-green-500">
          <div className="flex items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-2">
              <Leaf className="w-4 h-4 text-green-600" />
              <h3 className="text-sm font-bold text-slate-900">CO₂e Avoided</h3>
            </div>
            <Badge variant="green">{co2Saved.toFixed(2)} tCO₂e</Badge>
          </div>
          <div className="grid grid-cols-2 gap-2.5 mb-3">
            <div>
              <label htmlFor="inp-tonnes" className="block text-[11px] font-medium text-slate-600 mb-1">
                Cargo (tonnes)
              </label>
              <input
                id="inp-tonnes"
                type="number"
                min={0.1}
                step={0.1}
                value={inp.tonnes}
                onChange={(e) => updateInput({ tonnes: Math.max(0, Number(e.target.value)) })}
                className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="inp-km" className="block text-[11px] font-medium text-slate-600 mb-1">
                Distance (km)
              </label>
              <input
                id="inp-km"
                type="number"
                min={100}
                step={100}
                value={inp.km}
                onChange={(e) => updateInput({ km: Math.max(0, Number(e.target.value)) })}
                className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 tabular-nums"
              />
            </div>
          </div>
          <p className="text-[11px] text-slate-500">
            Formula: tonnes × km × (602 − 14) / 1,000,000. Illustrative; GLEC v3.2 / DEFRA emission
            factors.
          </p>
        </Card>
      </div>
    </div>
  );
};
