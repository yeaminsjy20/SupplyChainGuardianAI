import React, { useState } from 'react';
import { Download, FileSpreadsheet, AlertTriangle } from 'lucide-react';
import { Modal, Badge, Button } from '../ui';
import { useApp } from '../../context/AppContext';
import { importPosCsv } from '../../api/client';
import type { ImportCsvResponse } from '../../api/types';

export interface ImportCsvModalProps {
  open: boolean;
  onClose: () => void;
}

const TEMPLATE_CSV =
  'po_number,buyer_code,supplier_name,style,qty,grams_per_unit,on_hand_kg,days_to_cutoff,air_freight_risk_usd\n' +
  'PO #521,Buyer-EU-07,Supplier B (Gazipur),6000 Crew Tees 180 GSM,6000,200,700,12,15000\n';

export const ImportCsvModal: React.FC<ImportCsvModalProps> = ({ open, onClose }) => {
  const { state, pushToast, refreshLive } = useApp();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportCsvResponse | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const downloadTemplate = () => {
    const blob = new Blob([TEMPLATE_CSV], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'guardian_po_template.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImport = async () => {
    if (!file) return;
    if (state.apiMode !== 'live') {
      pushToast({
        variant: 'warning',
        title: 'Backend required for CSV import',
        description: 'Start the FastAPI backend to import and validate CSV rows.',
      });
      return;
    }
    setSubmitting(true);
    try {
      const res = await importPosCsv(file);
      if (!res.ok) {
        pushToast({
          variant: 'error',
          title: res.offline ? 'API unavailable' : `Import rejected (${res.status})`,
          description: 'Ensure required columns exist and file is UTF-8 <= 2 MB.',
        });
        return;
      }
      setResult(res.body);
      await refreshLive();
      pushToast({
        variant: res.body.errors && res.body.errors.length > 0 ? 'warning' : 'success',
        title: `Imported ${res.body.imported_count} PO(s)`,
        description: `${res.body.skipped_pos.length} skipped · ${res.body.errors?.length ?? 0} row error(s).`,
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Zero-ERP CSV PO Import">
      <div className="space-y-4 text-xs">
        <p className="text-slate-600">
          Upload a UTF-8 CSV with columns: <code>po_number</code>, <code>buyer_code</code>,{' '}
          <code>supplier_name</code>, <code>style</code>, <code>qty</code>. Formula-injection
          prefixes (<code>=</code>, <code>+</code>, <code>-</code>, <code>@</code>) and non-finite
          numbers are sanitized/rejected per row.
        </p>

        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={downloadTemplate}
          icon={<Download className="w-3.5 h-3.5" />}
        >
          Download CSV Template
        </Button>

        <label className="block rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-5 text-center cursor-pointer hover:border-teal-500 transition-colors">
          <FileSpreadsheet className="w-7 h-7 text-teal-600 mx-auto mb-1.5" />
          <span className="font-semibold text-slate-800 block">
            {file ? file.name : 'Choose a .csv file'}
          </span>
          <input
            type="file"
            accept=".csv,text/csv"
            className="sr-only"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setResult(null);
            }}
          />
        </label>

        {result && (
          <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="flex flex-wrap gap-2">
              <Badge variant="green">Imported: {result.imported_count}</Badge>
              <Badge variant="neutral">Skipped: {result.skipped_pos.length}</Badge>
              <Badge variant={result.errors && result.errors.length > 0 ? 'red' : 'green'}>
                Row errors: {result.errors?.length ?? 0}
              </Badge>
            </div>
            {result.errors && result.errors.length > 0 && (
              <div className="space-y-1 max-h-36 overflow-y-auto pt-1">
                {result.errors.map((err, idx) => (
                  <div key={idx} className="flex items-start gap-1.5 text-red-700">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>
                      Row {err.row} ({err.po_number ?? err.field}): {err.message}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
          <Button type="button" size="sm" disabled={!file || submitting} onClick={() => void handleImport()}>
            {submitting ? 'Importing…' : 'Upload & Import CSV'}
          </Button>
        </div>
      </div>
    </Modal>
  );
};
