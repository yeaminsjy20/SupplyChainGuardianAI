import React, { useState, useEffect } from 'react';
import {
  AlertOctagon,
  CheckCircle2,
  FileUp,
  Languages,
  Lock,
  ScanText,
  Sparkles,
} from 'lucide-react';
import { CHALLAN_SAMPLES, type ChallanSample } from '../data/ocr';
import { useApp } from '../context/AppContext';
import { commitChallan, extractChallan, reviewChallan, uploadChallan } from '../api/client';
import { formatCurrency, normalizeBanglaNumerals } from '../lib/calc';
import { Badge, Button, Card, LockedPanel, Skeleton, Stepper, type StepItem } from '../components/ui';

export const OcrPage: React.FC = () => {
  const { state, dispatch, t, isBuyingHouse, pushToast, refreshLive } = useApp();
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [uploadNote, setUploadNote] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [needsReview, setNeedsReview] = useState(false);
  const [fieldBoxes, setFieldBoxes] = useState<Array<{ name: string; box: [number, number, number, number] }>>([]);
  const [previewSize, setPreviewSize] = useState({ width: 1, height: 1 });
  const [uploadedMeta, setUploadedMeta] = useState<{
    filename: string;
    challanNo: string;
    dateText: string;
    poNumber: string;
    supplierName: string;
    material: string;
    unit: string;
    qtyDisplay: string;
    priceDisplay: string;
    totalDisplay: string;
    rawText: string;
    engine: string;
    langs: string[];
    banglaNormalized: { qty: string; unit_price: string; total: string };
    fieldConfidence: Record<string, number>;
  } | null>(null);
  const [showRawText, setShowRawText] = useState(false);
  const [selectedSample, setSelectedSample] = useState<ChallanSample>(CHALLAN_SAMPLES[0]);
  const [stage, setStage] = useState<1 | 2 | 3>(3);
  const [animating, setAnimating] = useState(false);

  const [poRef, setPoRef] = useState(CHALLAN_SAMPLES[0].poRef);
  const [qty, setQty] = useState(CHALLAN_SAMPLES[0].normalizedQty);
  const [unitPrice, setUnitPrice] = useState(CHALLAN_SAMPLES[0].unitPriceUsd);
  const [totalUsd, setTotalUsd] = useState(CHALLAN_SAMPLES[0].extractedTotalUsd);

  const loadSample = (sample: ChallanSample) => {
    setSelectedSample(sample);
    setPendingId(null);
    setUploadNote(null);
    setNeedsReview(false);
    setFieldBoxes([]);
    setUploadedMeta(null);
    if (previewUrl && previewUrl.startsWith('blob:')) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setPoRef(sample.poRef);
    setQty(sample.normalizedQty);
    setUnitPrice(sample.unitPriceUsd);
    setTotalUsd(sample.extractedTotalUsd);
    setStage(1);
    setAnimating(true);
  };

  useEffect(() => {
    if (!animating) return;
    const t1 = window.setTimeout(() => setStage(2), 450);
    const t2 = window.setTimeout(() => {
      setStage(3);
      setAnimating(false);
    }, 950);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [animating]);

  const expectedTotal = Math.round(qty * unitPrice * 100) / 100;
  const mathPasses = Math.abs(expectedTotal - totalUsd) < 0.01;

  const steps: StepItem[] = [
    {
      id: 's1',
      label: 'Stage 1: Deskew + contrast',
      status: stage > 1 ? 'done' : 'active',
    },
    {
      id: 's2',
      label: 'Stage 2: Structured extraction',
      status: stage > 2 ? 'done' : stage === 2 ? 'active' : 'pending',
    },
    {
      id: 's3',
      label: 'Stage 3: Math gate (qty × price == total)',
      status: stage < 3 ? 'pending' : mathPasses ? 'done' : 'error',
    },
  ];

  const handleVerifyCommit = () => {
    if (state.apiMode === 'live') {
      void commitLive();
      return;
    }
    if (state.ledgerRows.some((r) => r.challanNo === selectedSample.challanNo)) {
      pushToast({
        variant: 'warning',
        title: 'Challan already committed',
        description: `${selectedSample.challanNo} is already recorded in the verified stock ledger (duplicate blocked).`,
      });
      return;
    }
    if (!mathPasses) {
      pushToast({
        variant: 'error',
        title: 'Math gate blocked commit (422)',
        description: isBuyingHouse
          ? 'Quantity × unit price does not match extracted total. Fix the mismatching field first.'
          : `Expected ${formatCurrency(expectedTotal)} (${qty} × $${unitPrice}), got $${totalUsd}. Fix the mismatching field first.`,
      });
      return;
    }
    dispatch({
      type: 'ADD_LEDGER_ROW',
      payload: {
        challanNo: selectedSample.challanNo,
        supplier: selectedSample.supplierEnglish,
        poRef,
        material: selectedSample.materialEnglish,
        qty,
        unit: selectedSample.unit,
        totalUsd,
      },
    });
    pushToast({
      variant: 'success',
      title: 'Stock ledger & PO BOM updated',
      description: `${selectedSample.challanNo} (+${qty.toLocaleString()} ${selectedSample.unit} to ${poRef}) committed and logged in audit trail.`,
    });
  };

  const commitLive = async () => {
    if (!mathPasses || needsReview) {
      pushToast({
        variant: 'error',
        title: needsReview ? 'Review required before commit' : 'Math gate blocked commit (422)',
        description: needsReview
          ? 'Correct the extracted fields, then commit. The upload is still waiting for review.'
          : `Expected ${formatCurrency(expectedTotal)} (${qty} × $${unitPrice}), got $${totalUsd}. Fix the mismatching field first.`,
      });
      return;
    }
    let challanId = pendingId;
    if (!challanId) {
      const extracted = await extractChallan({
        challan_no: selectedSample.challanNo,
        po_number: poRef,
        supplier_name: selectedSample.supplierEnglish,
        material: selectedSample.materialEnglish,
        raw_qty: selectedSample.banglaQtyRaw,
        raw_unit_price: selectedSample.banglaUnitPriceRaw,
        raw_total: selectedSample.banglaTotalRaw,
        unit: selectedSample.unit,
      });
      if (!extracted.ok) {
        pushToast({
          variant: 'error',
          title: extracted.offline ? 'API unavailable' : `Extract failed (${extracted.status})`,
          description: 'The challan was not saved. Nothing was added to stock.',
        });
        return;
      }
      challanId = extracted.body.id;
      setPendingId(challanId);
    }
    const reviewed = await reviewChallan(challanId, {
      qty,
      unit_price_usd: unitPrice,
      total_usd: totalUsd,
    });
    if (!reviewed.ok) {
      pushToast({
        variant: 'error',
        title: reviewed.offline ? 'API unavailable' : `Review failed (${reviewed.status})`,
        description: 'Correct the quantity, price, and total before commit.',
      });
      return;
    }
    const committed = await commitChallan(challanId, {
      qty,
      unit_price_usd: unitPrice,
      total_usd: totalUsd,
    });
    if (!committed.ok) {
      pushToast({
        variant: committed.status === 409 ? 'warning' : 'error',
        title: committed.offline ? 'API unavailable' : `Commit blocked (${committed.status})`,
        description:
          committed.status === 409
            ? 'This challan is already committed.'
            : 'Stock was not changed.',
      });
      if (committed.status === 409) await refreshLive();
      return;
    }
    dispatch({
      type: 'RECORD_LEDGER_ROW',
      payload: {
        challanNo: committed.body.challan_no,
        supplier: uploadedMeta?.supplierName || selectedSample.supplierEnglish,
        poRef: committed.body.po_number,
        material: uploadedMeta?.material || selectedSample.materialEnglish,
        qty,
        unit: committed.body.unit,
        totalUsd,
      },
    });
    await refreshLive();
    pushToast({
      variant: 'success',
      title: 'Stock ledger & PO BOM updated',
      description: `${committed.body.challan_no} committed. Deficit is now ${committed.body.new_deficit_kg ?? 'unchanged'} kg.`,
    });
  };

  const handleFile = async (file: File | undefined) => {
    if (!file || state.apiMode !== 'live') return;
    const uploaded = await uploadChallan(file, poRef);
    if (!uploaded.ok) {
      pushToast({
        variant: 'error',
        title: uploaded.offline ? 'API unavailable' : `Upload failed (${uploaded.status})`,
        description:
          uploaded.status === 415
            ? 'Upload a PNG, JPEG, or PDF challan.'
            : 'The file was not read.',
      });
      return;
    }
    setPendingId(uploaded.body.id);
    setQty(uploaded.body.extracted_qty);
    setUnitPrice(uploaded.body.extracted_unit_price_usd);
    setTotalUsd(uploaded.body.extracted_total_usd);
    setNeedsReview(Boolean(uploaded.body.needs_review));
    setFieldBoxes(
      (uploaded.body.fields ?? []).flatMap((field) => {
        const box = field.box;
        if (!Array.isArray(box) || box.length !== 4 || box.some((n) => typeof n !== 'number')) return [];
        return [{ name: field.name, box: box as [number, number, number, number] }];
      }),
    );
    if (previewUrl && previewUrl.startsWith('blob:')) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(uploaded.body.preview_data_url || URL.createObjectURL(file));
    const langs = uploaded.body.tesseract_languages ?? [];
    const engine = uploaded.body.engine ?? 'ocr';
    const detectedPo = uploaded.body.detected_po_number || uploaded.body.po_number;
    if (detectedPo) {
      setPoRef(detectedPo);
    }
    const confMap: Record<string, number> = {};
    for (const f of uploaded.body.fields ?? []) {
      if (typeof f.confidence === 'number') confMap[f.name] = f.confidence;
    }
    setUploadedMeta({
      filename: file.name,
      challanNo: uploaded.body.detected_challan_no || uploaded.body.challan_no,
      dateText: uploaded.body.detected_date_text || '—',
      poNumber: detectedPo,
      supplierName: uploaded.body.detected_supplier_name || uploaded.body.supplier_name,
      material: uploaded.body.detected_material || uploaded.body.material,
      unit: uploaded.body.detected_unit || uploaded.body.unit || 'kg',
      qtyDisplay: uploaded.body.detected_qty_display || String(uploaded.body.extracted_qty),
      priceDisplay: uploaded.body.detected_price_display || `$${uploaded.body.extracted_unit_price_usd.toFixed(2)}`,
      totalDisplay: uploaded.body.detected_total_display || `$${uploaded.body.extracted_total_usd.toFixed(2)}`,
      rawText: uploaded.body.raw_text || '',
      engine,
      langs,
      banglaNormalized: uploaded.body.bangla_normalized,
      fieldConfidence: confMap,
    });
    setShowRawText(false);
    const langInfo = langs.length ? ` (${langs.join('+')})` : '';
    setUploadNote(
      `${uploaded.body.id} · ${engine}${langInfo} · needs review: ${uploaded.body.needs_review ? 'yes' : 'no'}`,
    );
    setStage(3);
  };

  return (
    <div className="space-y-5">
      {/* Header Label + Dropzone + Sample Buttons */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-2">
            <ScanText className="w-5 h-5 text-teal-600" />
            <h2 className="text-base font-bold text-slate-900">
              Bangla/English Paper Challan Intake
            </h2>
            <Badge variant="amber">{state.apiMode === 'live' ? 'Live API intake' : 'Simulated OCR output'}</Badge>
          </div>
          <Badge variant="teal" icon={<Languages className="w-3.5 h-3.5" />}>
            Bangla Numeral Normalization Active (১২০০ → 1200)
          </Badge>
        </div>

        {/* Interactive Challan Dropzone */}
        <div className="rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-5 text-center space-y-2 mb-4">
          <FileUp className="w-7 h-7 text-slate-400 mx-auto" aria-hidden="true" />
          <p className="text-sm font-semibold text-slate-700">
            Upload Bangla / English Challan Photo or PDF
          </p>
          <p className="text-xs text-slate-600">
            Select a sample challan below (or connect backend for live OpenCV + Vision OCR) to run
            deskew, extraction, and strict math-gate verification.
          </p>
          {state.apiMode === 'live' && (
            <label className="inline-flex items-center justify-center gap-2 pt-2 text-xs font-semibold text-slate-700">
              <input
                type="file"
                accept="image/png,image/jpeg,application/pdf,.pdf"
                className="text-xs"
                onChange={(event) => void handleFile(event.target.files?.[0])}
              />
            </label>
          )}
          {uploadNote && <p className="text-xs text-slate-600">{uploadNote}</p>}
          <div className="flex flex-wrap justify-center gap-2 pt-2">
            {CHALLAN_SAMPLES.map((sample) => (
              <Button
                key={sample.id}
                size="sm"
                variant={selectedSample.id === sample.id ? 'secondary' : 'outline'}
                onClick={() => loadSample(sample)}
              >
                Load {sample.label}
              </Button>
            ))}
          </div>
        </div>

        <Stepper steps={steps} />
      </Card>

      {/* Split View: Dynamic OCR-Extracted Challan + Editable Extracted Fields */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {uploadedMeta && previewUrl ? (
          <Card className="bg-[#FFFDF7] border-amber-200">
            <div className="flex flex-wrap items-center justify-between border-b border-amber-200 pb-3 mb-3 gap-2">
              <div className="min-w-0">
                <span className="text-[11px] font-bold uppercase tracking-wider text-teal-700">
                  {state.language === 'bn'
                    ? 'ওসিআর থেকে পঠিত চালান'
                    : 'OCR-Extracted Paper Challan'}
                </span>
                <h3 className="text-base font-bold text-slate-900 mt-0.5 truncate" title={uploadedMeta.supplierName}>
                  {uploadedMeta.supplierName}
                </h3>
              </div>
              <Badge variant="neutral">{uploadedMeta.challanNo}</Badge>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 mb-3">
              {[
                { label: 'Supplier', ok: Boolean(uploadedMeta.supplierName) },
                { label: 'Challan No', ok: Boolean(uploadedMeta.challanNo) },
                { label: 'Date', ok: uploadedMeta.dateText !== '—' },
                { label: 'PO Ref', ok: Boolean(uploadedMeta.poNumber) },
                { label: 'Item', ok: Boolean(uploadedMeta.material) },
                {
                  label:
                    uploadedMeta.fieldConfidence.qty !== undefined
                      ? `Qty ${Math.round(uploadedMeta.fieldConfidence.qty * 100)}%`
                      : 'Qty',
                  ok: uploadedMeta.fieldConfidence.qty !== undefined,
                },
                {
                  label:
                    uploadedMeta.fieldConfidence.unit_price !== undefined
                      ? `Price ${Math.round(uploadedMeta.fieldConfidence.unit_price * 100)}%`
                      : 'Price',
                  ok: uploadedMeta.fieldConfidence.unit_price !== undefined,
                },
                {
                  label:
                    uploadedMeta.fieldConfidence.total !== undefined
                      ? `Total ${Math.round(uploadedMeta.fieldConfidence.total * 100)}%`
                      : 'Total',
                  ok: uploadedMeta.fieldConfidence.total !== undefined,
                },
              ].map((item) => (
                <span
                  key={item.label}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                    item.ok
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-slate-100 text-slate-500 border-slate-200'
                  }`}
                >
                  {item.ok ? '✓' : '—'} {item.label}
                </span>
              ))}
              <span className="ml-auto font-mono text-[11px] text-slate-600 bg-white px-2 py-0.5 rounded border border-slate-200">
                {uploadedMeta.engine}
                {uploadedMeta.langs.length ? ` · ${uploadedMeta.langs.join('+')}` : ''}
              </span>
            </div>

            <div className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-2 text-xs bg-white/80 p-3 rounded-lg border border-amber-200/80">
                <div>
                  <span className="text-slate-500 block">তারিখ (Date)</span>
                  <span className="font-semibold text-slate-900">{uploadedMeta.dateText}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">রেফারেন্স (PO Ref)</span>
                  <span className="font-semibold text-slate-900">{uploadedMeta.poNumber}</span>
                </div>
              </div>

              <div className="bg-white/90 rounded-lg border border-amber-200 p-4 space-y-2.5">
                <div className="flex justify-between gap-2 text-xs border-b border-slate-100 pb-2">
                  <span className="text-slate-500 shrink-0">মালামালের বিবরণ (Item)</span>
                  <span className="font-semibold text-slate-900 text-right">{uploadedMeta.material}</span>
                </div>
                <div className="flex justify-between text-xs border-b border-slate-100 pb-2">
                  <span className="text-slate-500">পরিমাণ (Quantity)</span>
                  <span className="font-bold text-teal-800 bg-teal-50 px-2 py-0.5 rounded">
                    {uploadedMeta.qtyDisplay}
                  </span>
                </div>
                <div className="flex justify-between text-xs border-b border-slate-100 pb-2">
                  <span className="text-slate-500">একক দর (Unit Price)</span>
                  <span className="font-semibold text-slate-900">
                    {isBuyingHouse ? t.hiddenPrivacy : uploadedMeta.priceDisplay}
                  </span>
                </div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-500">মোট মূল্য (Extracted Total)</span>
                  <span
                    className={`font-bold px-2 py-0.5 rounded ${
                      mathPasses ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-800'
                    }`}
                  >
                    {isBuyingHouse ? t.hiddenPrivacy : uploadedMeta.totalDisplay}
                  </span>
                </div>
              </div>

              <div className="rounded-lg bg-teal-50 border border-teal-200 p-3 space-y-1.5 text-xs">
                <div className="flex items-center gap-2 text-teal-900 font-medium">
                  <Sparkles className="w-4 h-4 text-teal-600 shrink-0" />
                  <span>
                    {state.language === 'bn'
                      ? 'বাংলা সংখ্যার রূপান্তর (লাইভ ওসিআর):'
                      : 'Bangla Numeral Normalization (Live OCR):'}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2 font-mono text-[11px] text-teal-900">
                  {uploadedMeta.banglaNormalized.qty && (
                    <span className="bg-white px-2 py-0.5 rounded border border-teal-200">
                      qty: {uploadedMeta.banglaNormalized.qty}
                    </span>
                  )}
                  {uploadedMeta.banglaNormalized.unit_price && (
                    <span className="bg-white px-2 py-0.5 rounded border border-teal-200">
                      price: {uploadedMeta.banglaNormalized.unit_price}
                    </span>
                  )}
                  {uploadedMeta.banglaNormalized.total && (
                    <span className="bg-white px-2 py-0.5 rounded border border-teal-200">
                      total: {uploadedMeta.banglaNormalized.total}
                    </span>
                  )}
                </div>
              </div>

              {/* Always-visible Preview with Bounding Boxes */}
              <div className="relative mx-auto w-full overflow-hidden rounded-lg border border-slate-200 bg-white flex items-center justify-center p-2">
                <div className="relative inline-block max-w-full">
                  <img
                    src={previewUrl}
                    alt="Uploaded challan preview"
                    className="max-h-64 w-auto rounded-lg"
                    onLoad={(event) => {
                      setPreviewSize({
                        width: event.currentTarget.naturalWidth || 1,
                        height: event.currentTarget.naturalHeight || 1,
                      });
                    }}
                  />
                  {fieldBoxes.map((field) => (
                    <span
                      key={field.name}
                      className="pointer-events-none absolute border-2 border-teal-500 bg-teal-400/10"
                      style={{
                        left: `${(field.box[0] / previewSize.width) * 100}%`,
                        top: `${(field.box[1] / previewSize.height) * 100}%`,
                        width: `${(field.box[2] / previewSize.width) * 100}%`,
                        height: `${(field.box[3] / previewSize.height) * 100}%`,
                      }}
                      title={field.name}
                    />
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 pt-1">
                <span className="text-[11px] text-slate-500 truncate" title={uploadedMeta.filename}>
                  Source file: {uploadedMeta.filename}
                </span>
                <button
                  type="button"
                  onClick={() => setShowRawText((v) => !v)}
                  className="text-[11px] font-semibold text-teal-700 hover:text-teal-900 underline shrink-0"
                >
                  {showRawText ? 'Hide Raw OCR Text' : 'Show Raw OCR Text'}
                </button>
              </div>

              {showRawText && (
                <pre className="whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-3 font-mono text-xs text-slate-800 max-h-56 overflow-auto">
                  {uploadedMeta.rawText || '(No text extracted)'}
                </pre>
              )}
            </div>
          </Card>
        ) : (
          state.apiMode !== 'live' && (
            <Card className="bg-[#FFFDF7] border-amber-200">
              <div className="flex items-center justify-between border-b border-amber-200 pb-3 mb-4">
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-wider text-amber-800">
                    {state.language === 'bn' ? 'সিমুলেটেড স্ক্যান করা পেপার চালান' : 'Simulated Scanned Paper Challan'}
                  </span>
                  <h3 className="text-base font-bold text-slate-900 mt-0.5">
                    {selectedSample.supplierBangla}
                  </h3>
                </div>
                <Badge variant="neutral">{selectedSample.challanNo}</Badge>
              </div>

              <div className="space-y-3 text-sm">
                <div className="grid grid-cols-2 gap-2 text-xs bg-white/80 p-3 rounded-lg border border-amber-200/80">
                  <div>
                    <span className="text-slate-500 block">তারিখ (Date)</span>
                    <span className="font-semibold text-slate-900">{selectedSample.dateText}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">রেফারেন্স (PO Ref)</span>
                    <span className="font-semibold text-slate-900">{selectedSample.poRef}</span>
                  </div>
                </div>

                <div className="bg-white/90 rounded-lg border border-amber-200 p-4 space-y-2.5">
                  <div className="flex justify-between text-xs border-b border-slate-100 pb-2">
                    <span className="text-slate-500">মালামালের বিবরণ (Item)</span>
                    <span className="font-semibold text-slate-900">{selectedSample.materialBangla}</span>
                  </div>
                  <div className="flex justify-between text-xs border-b border-slate-100 pb-2">
                    <span className="text-slate-500">পরিমাণ (Quantity)</span>
                    <span className="font-bold text-teal-800 bg-teal-50 px-2 py-0.5 rounded">
                      {selectedSample.banglaQtyRaw}
                    </span>
                  </div>
                  <div className="flex justify-between text-xs border-b border-slate-100 pb-2">
                    <span className="text-slate-500">একক দর (Unit Price)</span>
                    <span className="font-semibold text-slate-900">
                      {isBuyingHouse ? t.hiddenPrivacy : selectedSample.banglaUnitPriceRaw}
                    </span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-500">মোট মূল্য (Handwritten Total)</span>
                    <span
                      className={`font-bold px-2 py-0.5 rounded ${
                        selectedSample.expectedPass
                          ? 'bg-green-50 text-green-800'
                          : 'bg-red-50 text-red-800'
                      }`}
                    >
                      {isBuyingHouse ? t.hiddenPrivacy : selectedSample.banglaTotalRaw}
                    </span>
                  </div>
                </div>

                <div className="rounded-lg bg-teal-50 border border-teal-200 p-3 flex items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 text-teal-900 font-medium">
                    <Sparkles className="w-4 h-4 text-teal-600 shrink-0" />
                    <span>{state.language === 'bn' ? 'বাংলা সংখ্যার রূপান্তর:' : 'Bangla Numeral Normalization:'}</span>
                  </div>
                  <span className="font-mono font-bold text-teal-900 bg-white px-2 py-1 rounded border border-teal-200">
                    {selectedSample.banglaQtyRaw.split(' ')[0]} →{' '}
                    {normalizeBanglaNumerals(selectedSample.banglaQtyRaw.split(' ')[0])}
                  </span>
                </div>
              </div>
            </Card>
          )
        )}

        {/* Right: Editable Extracted Fields + Math Gate */}
        <Card className={!(uploadedMeta && previewUrl) && state.apiMode === 'live' ? 'lg:col-span-2' : ''}>
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-bold text-slate-900">
              {state.language === 'bn'
                ? 'সংগ্রহীত তথ্য (সম্পাদনাযোগ্য)'
                : 'Extracted Structured Fields (Editable)'}
            </h3>
            {stage < 3 ? (
              <Badge variant="teal">{state.language === 'bn' ? 'তথ্য সংগ্রহ হচ্ছে...' : 'Extracting...'}</Badge>
            ) : mathPasses ? (
              <Badge variant="green" icon={<CheckCircle2 className="w-3.5 h-3.5" />}>
                {state.language === 'bn' ? 'গণিত যাচাই উত্তীর্ণ' : 'Math Gate Passed'}
              </Badge>
            ) : (
              <Badge variant="red" icon={<AlertOctagon className="w-3.5 h-3.5" />}>
                {state.language === 'bn' ? 'হিসাবে গরমিল পাওয়া গেছে' : 'Math Mismatch Detected'}
              </Badge>
            )}
          </div>

          {isBuyingHouse && (
            <div className="mb-3">
              <LockedPanel
                title="Supplier Unit Price & Challan Value Masked"
                reason="Buying House role masks unit price and total invoice values. Quantity reconciliation remains visible."
              />
            </div>
          )}

          <div className="space-y-3">
            {stage < 3 ? (
              <div className="space-y-3 py-4" aria-label="Extracting challan fields">
                <Skeleton className="h-9 w-full" />
                <div className="grid grid-cols-3 gap-3">
                  <Skeleton className="h-9 w-full" />
                  <Skeleton className="h-9 w-full" />
                  <Skeleton className="h-9 w-full" />
                </div>
                <Skeleton className="h-12 w-full" />
              </div>
            ) : (
              <>
            <div>
              <label htmlFor="ocr-po" className="block text-xs font-semibold text-slate-700 mb-1">
                {state.language === 'bn' ? 'পিও রেফারেন্স' : 'PO Reference'}
              </label>
              <input
                id="ocr-po"
                type="text"
                value={poRef}
                onChange={(e) => setPoRef(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label htmlFor="ocr-qty" className="block text-xs font-semibold text-slate-700 mb-1">
                  {state.language === 'bn'
                    ? `পরিমাণ (${uploadedMeta?.unit || selectedSample.unit})`
                    : `Qty (${uploadedMeta?.unit || selectedSample.unit})`}
                </label>
                <input
                  id="ocr-qty"
                  type="number"
                  value={qty}
                  onChange={(e) => {
                    setQty(Math.max(0, Number(e.target.value)));
                    setNeedsReview(false);
                  }}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
                />
              </div>

              <div>
                <label htmlFor="ocr-price" className="block text-xs font-semibold text-slate-700 mb-1">
                  Unit Price ($)
                </label>
                {isBuyingHouse ? (
                  <div className="px-3 py-2 text-xs rounded-lg border border-slate-200 bg-slate-100 text-slate-600 flex items-center gap-1.5">
                    <Lock className="w-3.5 h-3.5" />
                    <span>Hidden</span>
                  </div>
                ) : (
                  <input
                    id="ocr-price"
                    type="number"
                    step={0.01}
                    value={unitPrice}
                    onChange={(e) => {
                      setUnitPrice(Math.max(0, Number(e.target.value)));
                      setNeedsReview(false);
                    }}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 tabular-nums"
                  />
                )}
              </div>

              <div>
                <label htmlFor="ocr-total" className="block text-xs font-semibold text-slate-700 mb-1">
                  Extracted Total ($)
                </label>
                {isBuyingHouse ? (
                  <div className="px-3 py-2 text-xs rounded-lg border border-slate-200 bg-slate-100 text-slate-600 flex items-center gap-1.5">
                    <Lock className="w-3.5 h-3.5" />
                    <span>Hidden</span>
                  </div>
                ) : (
                  <input
                    id="ocr-total"
                    type="number"
                    step={0.01}
                    value={totalUsd}
                    onChange={(e) => {
                      setTotalUsd(Math.max(0, Number(e.target.value)));
                      setNeedsReview(false);
                    }}
                    className={`w-full px-3 py-2 text-sm rounded-lg border-2 tabular-nums ${
                      mathPasses
                        ? 'border-green-400 bg-green-50/40'
                        : 'border-red-500 bg-red-50 text-red-900 font-bold'
                    }`}
                  />
                )}
              </div>
            </div>

            {/* Math Check Banner */}
            {!isBuyingHouse && (
              <div
                className={`p-3 rounded-lg border text-xs ${
                  mathPasses
                    ? 'bg-green-50 border-green-200 text-green-900'
                    : 'bg-red-50 border-red-300 text-red-900'
                }`}
              >
                {mathPasses ? (
                  <span>
                    <strong>Math Check Passed:</strong> {qty} × ${unitPrice.toFixed(2)} ={' '}
                    <strong>{formatCurrency(expectedTotal)}</strong> matches extracted total.
                  </span>
                ) : (
                  <span>
                    <strong>Math Mismatch:</strong> {qty} × ${unitPrice.toFixed(2)} ={' '}
                    <strong>${expectedTotal.toFixed(2)}</strong>, but extracted total is{' '}
                    <strong>${totalUsd.toFixed(2)}</strong>. Correct the red field above to pass
                    verification.
                  </span>
                )}
              </div>
            )}

            <div className="pt-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-slate-500">
                {uploadedMeta
                  ? `Extracted from ${uploadedMeta.filename} (${uploadedMeta.engine})`
                  : selectedSample.notes}
              </span>
              <Button
                variant={mathPasses ? 'primary' : 'danger'}
                onClick={handleVerifyCommit}
                disabled={stage < 3 || needsReview}
              >
                {t.buttons.verifyLedger}
              </Button>
            </div>
              </>
            )}
          </div>
        </Card>
      </div>

      {/* Mock Ledger Rows Committed */}
      {state.ledgerRows.length > 0 && (
        <Card>
          <h3 className="text-sm font-bold text-slate-900 mb-3">
            Verified Stock Ledger Updates
          </h3>
          <div className="divide-y divide-slate-100">
            {state.ledgerRows.map((row) => (
              <div
                key={row.id}
                className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
              >
                <div>
                  <span className="font-bold text-slate-900">{row.challanNo}</span> ·{' '}
                  <span className="text-slate-700">{row.supplier}</span> ·{' '}
                  <Badge variant="navy">{row.poRef}</Badge>
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-semibold text-teal-700 tabular-nums">
                    +{row.qty.toLocaleString()} {row.unit}
                  </span>
                  {!isBuyingHouse && (
                    <span className="text-slate-600 tabular-nums">
                      ${row.totalUsd.toLocaleString()}
                    </span>
                  )}
                  <Badge variant="green">Committed {row.verifiedAt}</Badge>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
};
