import React, { useMemo, useState, useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Filter, RotateCcw, ArrowRight, Plus, FileSpreadsheet } from 'lucide-react';
import { AddPoModal } from '../components/pos/AddPoModal';
import { ImportCsvModal } from '../components/pos/ImportCsvModal';
import { type PurchaseOrder, type POStatus, type RiskLevel } from '../data/pos';
import { PO409_BOM } from '../data/bom';
import { useApp } from '../context/AppContext';
import { bomRequired, deficit, formatCurrency } from '../lib/calc';
import {
  Badge,
  Button,
  Card,
  Drawer,
  EmptyState,
  PrivacyValue,
  RiskChip,
  Table,
  Tabs,
  type ColumnDef,
} from '../components/ui';

type SortKey = 'poNumber' | 'buyerCode' | 'etd' | 'qty' | 'bomReadinessPct' | 'risk';

type RiskFilterValue = 'ALL' | 'high' | 'warning' | 'healthy';

const RISK_ORDER: Record<RiskLevel, number> = { critical: 3, warning: 2, healthy: 1 };

function parseRiskParam(param: string | null): RiskFilterValue {
  if (!param) return 'ALL';
  const norm = param.toLowerCase();
  if (norm === 'high' || norm === 'critical') return 'high';
  if (norm === 'warning' || norm === 'watch') return 'warning';
  if (norm === 'healthy' || norm === 'low') return 'healthy';
  return 'ALL';
}

export const PosPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse } = useApp();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [addPoOpen, setAddPoOpen] = useState(false);
  const [importCsvOpen, setImportCsvOpen] = useState(false);

  const [statusFilter, setStatusFilter] = useState<'ALL' | POStatus>('ALL');
  const [riskFilter, setRiskFilter] = useState<RiskFilterValue>(() =>
    parseRiskParam(searchParams.get('risk'))
  );
  const [buyerFilter, setBuyerFilter] = useState<string>('ALL');
  const [query, setQuery] = useState(() => searchParams.get('q') ?? '');

  useEffect(() => {
    setRiskFilter(parseRiskParam(searchParams.get('risk')));
    const qParam = searchParams.get('q');
    if (qParam !== null) setQuery(qParam);
  }, [searchParams]);

  const scopedPos = useMemo(
    () =>
      isBuyingHouse
        ? state.pos.filter((p) => p.buyerCode === state.buyerScope)
        : state.pos,
    [isBuyingHouse, state.pos, state.buyerScope]
  );

  const [sortKey, setSortKey] = useState<SortKey>('risk');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [selectedPo, setSelectedPo] = useState<PurchaseOrder | null>(null);
  const [drawerTab, setDrawerTab] = useState<'summary' | 'bom'>('summary');

  const buyers = useMemo(
    () => Array.from(new Set(scopedPos.map((p) => p.buyerCode))).sort(),
    [scopedPos]
  );
  const statuses: POStatus[] = [
    'At Risk',
    'Cut-Off Watch',
    'Yarn Pending',
    'In Production',
    'Ready to Ship',
  ];

  const filtered = useMemo(() => {
    return scopedPos.filter((po) => {
      if (statusFilter !== 'ALL' && po.status !== statusFilter) return false;
      if (riskFilter === 'high' && po.risk !== 'critical') return false;
      if (riskFilter !== 'ALL' && riskFilter !== 'high' && po.risk !== riskFilter) return false;
      if (buyerFilter !== 'ALL' && po.buyerCode !== buyerFilter) return false;
      if (query.trim()) {
        const q = query.toLowerCase();
        const match =
          po.poNumber.toLowerCase().includes(q) ||
          po.buyerCode.toLowerCase().includes(q) ||
          po.style.toLowerCase().includes(q) ||
          po.supplierName.toLowerCase().includes(q);
        if (!match) return false;
      }
      return true;
    }).sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'qty' || sortKey === 'bomReadinessPct') {
        cmp = a[sortKey] - b[sortKey];
      } else if (sortKey === 'risk') {
        cmp = RISK_ORDER[a.risk] - RISK_ORDER[b.risk];
      } else {
        cmp = String(a[sortKey]).localeCompare(String(b[sortKey]));
      }
      return sortDir === 'asc' ? cmp : -cmp;
    });
  }, [scopedPos, statusFilter, riskFilter, buyerFilter, query, sortKey, sortDir]);

  const handleSort = (key: string) => {
    const k = key as SortKey;
    if (sortKey === k) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(k);
      setSortDir(k === 'etd' || k === 'poNumber' ? 'asc' : 'desc');
    }
  };

  const resetFilters = () => {
    setStatusFilter('ALL');
    setRiskFilter('ALL');
    setBuyerFilter('ALL');
    setQuery('');
    if (searchParams.has('risk')) {
      setSearchParams({});
    }
  };

  const columns: ColumnDef<PurchaseOrder>[] = [
    {
      key: 'poNumber',
      header: tr('PO #', 'পিও #'),
      sortable: true,
      render: (po) => (
        <div>
          <div className="font-bold text-slate-900">{po.poNumber}</div>
          <div className="text-xs text-slate-500">{po.style}</div>
        </div>
      ),
    },
    {
      key: 'buyerCode',
      header: tr('Buyer', 'বায়ার'),
      sortable: true,
      render: (po) => <Badge variant="navy">{po.buyerCode}</Badge>,
    },
    {
      key: 'status',
      header: tr('Status', 'অবস্থা'),
      render: (po) => <Badge variant="neutral">{po.status}</Badge>,
    },
    {
      key: 'etd',
      header: tr('ETD / Cut-Off', 'ইটিডি / কাট-অফ'),
      sortable: true,
      render: (po) => (
        <div>
          <div className="font-medium tabular-nums">{po.etd}</div>
          <div className="text-xs text-slate-500">{tr(`${po.daysToCutoff}d to cut-off`, `কাট-অফ ${po.daysToCutoff} দিন`)}</div>
        </div>
      ),
    },
    {
      key: 'qty',
      header: tr('Qty', 'পরিমাণ'),
      sortable: true,
      align: 'right',
      render: (po) => <span className="tabular-nums font-medium">{po.qty.toLocaleString()}</span>,
    },
    {
      key: 'bomReadinessPct',
      header: tr('BOM Ready', 'বিওএম প্রস্তুত'),
      sortable: true,
      align: 'right',
      render: (po) => (
        <div className="inline-flex items-center gap-2">
          <div className="w-16 h-2 rounded-full bg-slate-200 overflow-hidden hidden sm:block">
            <div
              className={`h-full rounded-full ${
                po.bomReadinessPct < 70
                  ? 'bg-red-500'
                  : po.bomReadinessPct < 85
                  ? 'bg-amber-500'
                  : 'bg-green-500'
              }`}
              style={{ width: `${po.bomReadinessPct}%` }}
            />
          </div>
          <span className="tabular-nums font-semibold">{po.bomReadinessPct}%</span>
        </div>
      ),
    },
    {
      key: 'unitPrice',
      header: tr('FOB / CM', 'এফওবি / সিএম'),
      align: 'right',
      render: (po) => (
        <PrivacyValue
          hidden={isBuyingHouse}
          hiddenLabel={t.hiddenPrivacy}
          value={`$${po.unitPriceUsd.toFixed(2)} / $${po.cmCostUsd.toFixed(2)}`}
        />
      ),
    },
    {
      key: 'risk',
      header: tr('Risk', 'ঝুঁকি'),
      sortable: true,
      render: (po) => <RiskChip level={po.risk} />,
    },
  ];

  return (
    <div className="space-y-4">
      {/* Filter Bar */}
      <Card padding="sm">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
            <Filter className="w-4 h-4 text-teal-600" />
            <span>{tr('Filters:', 'ফিল্টার:')}</span>
          </div>

          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={tr('Search PO #, buyer, style...', 'পিও #, বায়ার, স্টাইল খুঁজুন...')}
            aria-label="Search purchase orders"
            className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 bg-white w-full sm:w-52"
          />

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'ALL' | POStatus)}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 bg-white"
          >
            <option value="ALL">{tr('All Statuses', 'সব অবস্থা')}</option>
            {statuses.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by buyer code"
            value={buyerFilter}
            onChange={(e) => setBuyerFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 bg-white"
          >
            <option value="ALL">{tr('All Buyers', 'সব বায়ার')}</option>
            {buyers.map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by risk level"
            value={riskFilter}
            onChange={(e) => {
              const val = e.target.value as RiskFilterValue;
              setRiskFilter(val);
              if (val === 'ALL') {
                searchParams.delete('risk');
                setSearchParams(searchParams);
              } else {
                setSearchParams({ risk: val });
              }
            }}
            className="px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 bg-white"
          >
            <option value="ALL">{tr('All Risks', 'সব ঝুঁকি')}</option>
            <option value="high">{tr('High (Critical)', 'উচ্চ (সংকটজনক)')}</option>
            <option value="warning">{tr('Watch', 'পর্যবেক্ষণ')}</option>
            <option value="healthy">{tr('On Track', 'স্বাভাবিক')}</option>
          </select>

          <Button size="sm" variant="ghost" onClick={resetFilters} icon={<RotateCcw className="w-3.5 h-3.5" />}>
            {t.resetShort}
          </Button>

          {!isBuyingHouse && (
            <div className="flex items-center gap-2 ml-auto">
              <Button
                size="sm"
                variant="outline"
                onClick={() => setImportCsvOpen(true)}
                icon={<FileSpreadsheet className="w-3.5 h-3.5" />}
              >
                {tr('Import CSV', 'সিএসভি আমদানি')}
              </Button>
              <Button
                size="sm"
                variant="primary"
                onClick={() => setAddPoOpen(true)}
                icon={<Plus className="w-3.5 h-3.5" />}
              >
                {tr('Add PO', 'নতুন পিও')}
              </Button>
            </div>
          )}

          <span className={`${isBuyingHouse ? 'ml-auto' : ''} text-xs font-medium text-slate-500`}>
            {tr(
              `Showing ${filtered.length} of ${scopedPos.length} POs`,
              `${scopedPos.length}টির মধ্যে ${filtered.length}টি পিও দেখানো হচ্ছে`,
            )}
          </span>
        </div>
      </Card>

      {/* Table + Stacked Cards */}
      <Table
        data={filtered}
        columns={columns}
        keyExtractor={(po) => po.id}
        sortKey={sortKey}
        sortDir={sortDir}
        onSort={handleSort}
        onRowClick={(po) => {
          setSelectedPo(po);
          setDrawerTab('summary');
        }}
        emptyState={
          <EmptyState
            title="No matching Purchase Orders"
            description="Adjust your status, buyer code, or risk filters to see active POs."
            action={<Button onClick={resetFilters}>Clear filters</Button>}
          />
        }
      />

      {/* PO Detail Drawer */}
      <Drawer
        open={Boolean(selectedPo)}
        onClose={() => setSelectedPo(null)}
        title={selectedPo ? `${selectedPo.poNumber} — ${selectedPo.buyerCode}` : ''}
        subtitle={selectedPo?.style}
      >
        {selectedPo && (
          <div className="space-y-4">
            <Tabs
              activeId={drawerTab}
              onChange={(id) => setDrawerTab(id as 'summary' | 'bom')}
              items={[
                { id: 'summary', label: tr('PO Summary', 'পিও সারসংক্ষেপ') },
                { id: 'bom', label: tr('BOM Readiness', 'বিওএম প্রস্তুতি') },
              ]}
            />

            {drawerTab === 'summary' ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <RiskChip level={selectedPo.risk} />
                  <Badge variant="neutral">{selectedPo.status}</Badge>
                  <Badge variant="teal">{tr(`${selectedPo.daysToCutoff} days to cut-off`, `কাট-অফ ${selectedPo.daysToCutoff} দিন বাকি`)}</Badge>
                </div>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                    <div className="text-slate-500">{tr('Order Quantity', 'অর্ডার পরিমাণ')}</div>
                    <div className="font-bold text-slate-900 text-sm mt-0.5 tabular-nums">
                      {selectedPo.qty.toLocaleString()} {tr('pcs', 'পিস')}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                    <div className="text-slate-500">{tr('Vessel & ETD', 'জাহাজ ও ইটিডি')}</div>
                    <div className="font-bold text-slate-900 text-sm mt-0.5">{selectedPo.etd}</div>
                    <div className="text-[11px] text-slate-500 truncate">
                      {selectedPo.vesselName}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                    <div className="text-slate-500">{tr('Primary Mill / Vendor', 'মূল মিল / সরবরাহকারী')}</div>
                    <div className="font-bold text-slate-900 text-sm mt-0.5">
                      {selectedPo.supplierName}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                    <div className="text-slate-500">{tr('Unit FOB / CM Cost', 'ইউনিট এফওবি / সিএম খরচ')}</div>
                    <div className="font-bold text-slate-900 text-sm mt-0.5">
                      <PrivacyValue
                        hidden={isBuyingHouse}
                        hiddenLabel={t.hiddenPrivacy}
                        value={`$${selectedPo.unitPriceUsd.toFixed(2)} / $${selectedPo.cmCostUsd.toFixed(2)}`}
                      />
                    </div>
                  </div>
                </div>

                <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700 space-y-1">
                  <div className="font-semibold text-slate-900">Control Tower Signal</div>
                  <p>{selectedPo.notes}</p>
                  {!isBuyingHouse && selectedPo.airFreightRiskUsd > 0 && (
                    <p className="font-semibold text-red-700 pt-1">
                      Air-freight exposure: {formatCurrency(selectedPo.airFreightRiskUsd)}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap gap-2 pt-2">
                  {(selectedPo.poNumber === 'PO #409' || selectedPo.risk !== 'healthy') && (
                    <Button
                      onClick={() => {
                        const target = selectedPo.poNumber;
                        dispatch({ type: 'SET_SELECTED_PO', payload: target });
                        setSelectedPo(null);
                        navigate(`/switch?po=${encodeURIComponent(target)}`);
                      }}
                      icon={<ArrowRight className="w-4 h-4" />}
                    >
                      Simulate Mill C Switch
                    </Button>
                  )}
                  {(state.role === 'Merchandiser' || state.role === 'Factory MD') && (
                    <Button
                      variant="outline"
                      onClick={() => {
                        const target = selectedPo.poNumber;
                        dispatch({ type: 'SET_SELECTED_PO', payload: target });
                        setSelectedPo(null);
                        navigate(`/bom?po=${encodeURIComponent(target)}`);
                      }}
                    >
                      Open {selectedPo.poNumber} BOM
                    </Button>
                  )}
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <p className="text-xs text-slate-600">
                  {selectedPo.poNumber === 'PO #409'
                    ? 'Live BOM allocation for PO #409 (10,000 T-shirts, 180 GSM).'
                    : `Illustrative BOM summary scaled from PO readiness (${selectedPo.bomReadinessPct}%).`}
                </p>
                <div className="divide-y divide-slate-200 border border-slate-200 rounded-xl overflow-hidden">
                  {PO409_BOM.map((item) => {
                    const req =
                      item.isYarn && item.gramsPerUnit
                        ? bomRequired(selectedPo.qty, item.gramsPerUnit, item.defaultWastagePct)
                        : Math.round((selectedPo.qty / 10000) * (item.fixedRequired ?? 10200));
                    const free =
                      selectedPo.poNumber === 'PO #409'
                        ? Math.max(0, item.onHand - item.allocated)
                        : Math.round((req * selectedPo.bomReadinessPct) / 100);
                    const def = deficit(req, free);
                    return (
                      <div key={item.id} className="p-3 bg-white flex items-center justify-between gap-2 text-xs">
                        <div>
                          <div className="font-semibold text-slate-900">{item.material}</div>
                          <div className="text-slate-500">
                            Req: {req.toLocaleString()} {item.unit} · Free: {free.toLocaleString()}{' '}
                            {item.unit}
                          </div>
                        </div>
                        <Badge variant={def > 0 ? 'red' : 'green'}>
                          {def > 0 ? `-${def.toLocaleString()} ${item.unit}` : 'Ready'}
                        </Badge>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </Drawer>

      <AddPoModal open={addPoOpen} onClose={() => setAddPoOpen(false)} />
      <ImportCsvModal open={importCsvOpen} onClose={() => setImportCsvOpen(false)} />
    </div>
  );
};
