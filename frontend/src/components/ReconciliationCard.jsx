import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CopyX,
  FileWarning,
  Layers,
  Scale,
  ShieldAlert,
} from 'lucide-react';

function fmtMoney(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
  }).format(Number(val));
}

function prettyField(key) {
  const map = {
    invoice_number: 'Invoice Number',
    invoice_date: 'Invoice Date',
    vendor_name: 'Vendor Name',
    total_amount: 'Invoice Total',
  };
  return map[key] || key.replace(/_/g, ' ');
}

export default function ReconciliationCard({ activeRun, liveStages, isStreaming }) {
  if (isStreaming || !activeRun) return null;

  const validateDetails = liveStages?.validate?.details || {};
  const vendorDetails = liveStages?.vendor?.details || {};
  const dupDetails = liveStages?.duplicate?.details || {};
  const poDetails = liveStages?.po_match?.details || {};

  const missingFields = validateDetails.missing_fields || [];
  const hasBankMismatch = Boolean(vendorDetails.bank_mismatch);
  const hasDuplicate = Boolean(dupDetails.is_duplicate);
  const hasPo = Boolean(poDetails.po_number);

  if (!missingFields.length && !hasBankMismatch && !hasDuplicate && !hasPo) {
    return null;
  }

  // PO Bar geometry
  const poTotal = Number(poDetails.po_total || 0);
  const priorBilled = Number(poDetails.prior_billed || 0);
  const invTotal = Number(poDetails.invoice_total || 0);
  const cumulative = Number(poDetails.cumulative_billed || priorBilled + invTotal);
  const varianceDollars = Number(poDetails.variance_dollars || 0);
  const variancePct = Number(poDetails.variance_pct || 0);
  const withinTolerance = Boolean(poDetails.within_tolerance);

  const scaleMax = Math.max(poTotal, cumulative, 1);
  const poLimitLeftPct = Math.min(100, (poTotal / scaleMax) * 100);
  const priorPct = Math.min(100, (priorBilled / scaleMax) * 100);
  const overAmount = Math.max(0, cumulative - poTotal);
  const withinPoInvoicePart = Math.max(0, invTotal - overAmount);
  const withinPoInvoicePct = Math.min(100 - priorPct, (withinPoInvoicePart / scaleMax) * 100);
  const overflowPct = Math.max(0, (overAmount / scaleMax) * 100);

  const invoiceLines = activeRun.extracted?.line_items || [];
  const poLines = poDetails.po_line_items || [];

  return (
    <div className="space-y-4">
      {/* 1. SECURITY BANK DIFF BOX (Edge Case 4) */}
      {hasBankMismatch && (
        <div className="bg-white rounded-xl border-2 border-rose-300 shadow-sm overflow-hidden">
          <div className="px-5 py-3 bg-rose-600 text-white flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
              <ShieldAlert className="w-4 h-4" />
              Security Control: Remittance Bank Mismatch Detected
            </div>
            <span className="text-[10px] font-bold bg-rose-800 px-2 py-0.5 rounded">
              AOP-SEC-01 · PAYMENT HELD
            </span>
          </div>

          <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-3.5">
              <div className="flex items-center justify-between mb-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-800 flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Vendor Master (Trusted)
                </span>
                <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                  ON FILE
                </span>
              </div>
              <div className="space-y-1.5 text-xs">
                <div>
                  <span className="text-emerald-700/80 text-[10px] block">BANK NAME</span>
                  <span className="font-semibold text-slate-900">{vendorDetails.master_bank_name}</span>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-1">
                  <div>
                    <span className="text-emerald-700/80 text-[10px] block">ABA ROUTING</span>
                    <span className="font-mono font-bold text-slate-900">{vendorDetails.master_routing_masked}</span>
                  </div>
                  <div>
                    <span className="text-emerald-700/80 text-[10px] block">ACCOUNT #</span>
                    <span className="font-mono font-bold text-slate-900">{vendorDetails.master_account_masked}</span>
                  </div>
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-rose-200 bg-rose-50/80 p-3.5">
              <div className="flex items-center justify-between mb-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-rose-800 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5" /> Invoice PDF (Untrusted)
                </span>
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-600 text-white">
                  MISMATCH
                </span>
              </div>
              <div className="space-y-1.5 text-xs">
                <div>
                  <span className="text-rose-700/80 text-[10px] block">BANK NAME</span>
                  <span className="font-semibold text-rose-950">{vendorDetails.invoice_bank_name}</span>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-1">
                  <div>
                    <span className="text-rose-700/80 text-[10px] block">ABA ROUTING</span>
                    <span className="font-mono font-bold text-rose-700">{vendorDetails.invoice_routing_masked}</span>
                  </div>
                  <div>
                    <span className="text-rose-700/80 text-[10px] block">ACCOUNT #</span>
                    <span className="font-mono font-bold text-rose-700">{vendorDetails.invoice_account_masked}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="px-4 py-2.5 bg-rose-50 border-t border-rose-100 text-[11px] text-rose-900">
            <strong>Policy Enforcement:</strong> Never update ACH details from an invoice PDF. Contact{' '}
            <span className="font-mono font-semibold">{vendorDetails.verified_contact_email}</span> out-of-band before releasing funds.
          </div>
        </div>
      )}

      {/* 2. DUPLICATE COMPARISON BOX (Edge Case 3) */}
      {hasDuplicate && dupDetails.existing && (
        <div className="bg-white rounded-xl border-2 border-rose-300 shadow-sm overflow-hidden">
          <div className="px-5 py-3 bg-rose-600 text-white flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
              <CopyX className="w-4 h-4" />
              Duplicate Payment Blocked — Side-by-Side Diff
            </div>
            <span className="text-[10px] font-bold bg-rose-800 px-2 py-0.5 rounded">
              {Math.round((dupDetails.similarity_score || 0) * 100)}% MATCH
              {dupDetails.days_apart !== null && dupDetails.days_apart !== undefined
                ? ` · ${dupDetails.days_apart} DAY(S) APART`
                : ''}
            </span>
          </div>

          <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="rounded-lg border border-rose-200 bg-rose-50/70 p-3.5 text-xs space-y-1.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-bold uppercase text-rose-800">Incoming Submission</span>
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-600 text-white">BLOCKED</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <span className="text-[10px] text-slate-500 block">INVOICE #</span>
                  <span className="font-mono font-bold text-rose-900">{dupDetails.incoming?.invoice_number}</span>
                </div>
                <div>
                  <span className="text-[10px] text-slate-500 block">DATE</span>
                  <span className="font-mono font-semibold">{dupDetails.incoming?.invoice_date}</span>
                </div>
                <div>
                  <span className="text-[10px] text-slate-500 block">PO REFERENCE</span>
                  <span className="font-mono">{dupDetails.incoming?.po_number}</span>
                </div>
                <div>
                  <span className="text-[10px] text-slate-500 block">AMOUNT</span>
                  <span className="font-mono font-bold text-rose-900">{fmtMoney(dupDetails.incoming?.total_amount)}</span>
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs space-y-1.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-bold uppercase text-slate-700">Prior Ledger Record</span>
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                  ALREADY {dupDetails.existing.status}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <span className="text-[10px] text-slate-500 block">INVOICE #</span>
                  <span className="font-mono font-bold text-slate-900">{dupDetails.existing.invoice_number}</span>
                </div>
                <div>
                  <span className="text-[10px] text-slate-500 block">DATE</span>
                  <span className="font-mono font-semibold">{dupDetails.existing.invoice_date}</span>
                </div>
                <div>
                  <span className="text-[10px] text-slate-500 block">PO REFERENCE</span>
                  <span className="font-mono">{dupDetails.existing.po_number}</span>
                </div>
                <div>
                  <span className="text-[10px] text-slate-500 block">AMOUNT</span>
                  <span className="font-mono font-bold text-slate-900">{fmtMoney(dupDetails.existing.total_amount)}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 3. MISSING MANDATORY LEGAL FIELDS ALERT (Pocket Backup PDF) */}
      {missingFields.length > 0 && (
        <div className="bg-white rounded-xl border-2 border-amber-300 shadow-sm overflow-hidden">
          <div className="px-5 py-3 bg-amber-500 text-white flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
              <FileWarning className="w-4 h-4" />
              Incomplete Invoice — Mandatory Legal Fields Missing
            </div>
            <span className="text-[10px] font-bold bg-amber-700 px-2 py-0.5 rounded">AOP-DOC-01</span>
          </div>
          <div className="p-4 space-y-2.5">
            <p className="text-xs text-slate-700">
              Deterministic validation paused auto-approval because the document is missing mandatory audit fields required for ERP posting:
            </p>
            <div className="flex flex-wrap gap-2">
              {missingFields.map((f) => (
                <span
                  key={f}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-xs font-bold text-amber-900"
                >
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
                  Missing: {prettyField(f)}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* 4. PO BUDGET RECONCILIATION BAR + SIDE-BY-SIDE LINE ITEMS */}
      {hasPo && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Scale className="w-4 h-4 text-indigo-600" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800">
                PO Budget &amp; Line-Item Reconciliation ({poDetails.po_number})
              </h3>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span
                className={`text-[10px] font-bold px-2 py-0.5 rounded ${
                  poDetails.match_type === 'IMPLIED_PO'
                    ? 'bg-violet-100 text-violet-800'
                    : 'bg-slate-200 text-slate-700'
                }`}
              >
                {poDetails.match_type === 'IMPLIED_PO' ? 'IMPLIED PO DISCOVERED' : 'EXPLICIT PO'}
              </span>
              {poDetails.line_match_mode && (
                <span
                  className={`text-[10px] font-bold px-2 py-0.5 rounded inline-flex items-center gap-1 ${
                    poDetails.line_match_mode === 'BUNDLED'
                      ? 'bg-sky-100 text-sky-800'
                      : 'bg-emerald-100 text-emerald-800'
                  }`}
                >
                  <Layers className="w-2.5 h-2.5" />
                  {poDetails.line_match_mode}
                </span>
              )}
            </div>
          </div>

          <div className="p-5 space-y-4">
            {/* Stacked PO Budget Bar */}
            <div>
              <div className="flex items-center justify-between text-xs mb-1.5">
                <span className="font-semibold text-slate-700">
                  Cumulative PO Utilization: {fmtMoney(cumulative)} / {fmtMoney(poTotal)}
                </span>
                {varianceDollars > 0 ? (
                  <span
                    className={`font-bold ${
                      withinTolerance ? 'text-amber-700' : 'text-rose-600'
                    }`}
                  >
                    +{fmtMoney(varianceDollars)} (+{variancePct.toFixed(2)}%){' '}
                    {withinTolerance
                      ? `· Within ${poDetails.tolerance_pct}% / $${poDetails.tolerance_abs} Tolerance`
                      : `· Exceeds ${poDetails.tolerance_pct}% / $${poDetails.tolerance_abs} Tolerance`}
                  </span>
                ) : (
                  <span className="font-bold text-emerald-700">
                    Exact / Within PO Budget ({fmtMoney(Math.max(0, poTotal - cumulative))} left)
                  </span>
                )}
              </div>

              <div className="relative h-6 w-full bg-slate-100 rounded-lg overflow-hidden border border-slate-200 flex">
                {priorBilled > 0 && (
                  <div
                    style={{ width: `${priorPct}%` }}
                    className="h-full bg-slate-500 text-[10px] text-white font-semibold flex items-center justify-center truncate px-1"
                    title={`Prior Billed: ${fmtMoney(priorBilled)}`}
                  >
                    {priorPct > 18 ? `Prior ${fmtMoney(priorBilled)}` : ''}
                  </div>
                )}
                {withinPoInvoicePart > 0 && (
                  <div
                    style={{ width: `${withinPoInvoicePct}%` }}
                    className={`h-full text-[10px] text-white font-semibold flex items-center justify-center truncate px-1 ${
                      overAmount > 0 && !withinTolerance ? 'bg-indigo-500' : 'bg-emerald-500'
                    }`}
                    title={`This Invoice (within PO): ${fmtMoney(withinPoInvoicePart)}`}
                  >
                    {withinPoInvoicePct > 18 ? `This Invoice` : ''}
                  </div>
                )}
                {overAmount > 0 && (
                  <div
                    style={{ width: `${Math.max(overflowPct, 4)}%` }}
                    className={`h-full text-[10px] text-white font-bold flex items-center justify-center truncate px-1 ${
                      withinTolerance ? 'bg-amber-500' : 'bg-rose-600'
                    }`}
                    title={`Variance Over PO: +${fmtMoney(overAmount)}`}
                  >
                    {overflowPct > 10 ? `+${fmtMoney(overAmount)}` : ''}
                  </div>
                )}

                {/* Vertical PO Ceiling Marker when cumulative exceeds PO */}
                {overAmount > 0 && (
                  <div
                    style={{ left: `${poLimitLeftPct}%` }}
                    className="absolute top-0 bottom-0 w-0.5 bg-slate-900 z-10"
                    title={`PO Ceiling: ${fmtMoney(poTotal)}`}
                  />
                )}
              </div>

              {/* Legend / Numeric Strip */}
              <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                <div className="bg-slate-50 rounded-lg p-2.5 border border-slate-100">
                  <span className="text-[10px] uppercase text-slate-400 font-semibold block">PO Total</span>
                  <span className="font-mono font-bold text-slate-900">{fmtMoney(poTotal)}</span>
                </div>
                <div className="bg-slate-50 rounded-lg p-2.5 border border-slate-100">
                  <span className="text-[10px] uppercase text-slate-400 font-semibold block">Prior Billed</span>
                  <span className="font-mono font-bold text-slate-700">{fmtMoney(priorBilled)}</span>
                </div>
                <div className="bg-slate-50 rounded-lg p-2.5 border border-slate-100">
                  <span className="text-[10px] uppercase text-slate-400 font-semibold block">This Invoice</span>
                  <span className="font-mono font-bold text-indigo-700">{fmtMoney(invTotal)}</span>
                </div>
                <div
                  className={`rounded-lg p-2.5 border ${
                    varianceDollars > 0
                      ? withinTolerance
                        ? 'bg-amber-50 border-amber-200'
                        : 'bg-rose-50 border-rose-200'
                      : 'bg-emerald-50 border-emerald-200'
                  }`}
                >
                  <span className="text-[10px] uppercase text-slate-500 font-semibold block">
                    {varianceDollars > 0 ? 'Over-PO Variance' : 'Remaining PO'}
                  </span>
                  <span
                    className={`font-mono font-bold ${
                      varianceDollars > 0
                        ? withinTolerance
                          ? 'text-amber-800'
                          : 'text-rose-700'
                        : 'text-emerald-700'
                    }`}
                  >
                    {varianceDollars > 0
                      ? `+${fmtMoney(varianceDollars)}`
                      : fmtMoney(Math.max(0, poTotal - cumulative))}
                  </span>
                </div>
              </div>
            </div>

            {/* Bundled Line-Items Notice */}
            {poDetails.line_match_mode === 'BUNDLED' && (
              <div className="rounded-lg bg-sky-50 border border-sky-200 px-3.5 py-2.5 text-xs text-sky-900">
                <strong>Bundled Billing Detected:</strong> Vendor consolidated{' '}
                <strong>{poLines.length}</strong> PO line items into{' '}
                <strong>{invoiceLines.length}</strong> bundled invoice line(s). Reconciled cleanly at the PO total level.
              </div>
            )}

            {/* Side-by-Side Line Item Comparison */}
            {(invoiceLines.length > 0 || poLines.length > 0) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                <div className="border border-slate-200 rounded-lg overflow-hidden">
                  <div className="px-3 py-2 bg-slate-50 border-b border-slate-200 text-[11px] font-bold text-slate-700">
                    Invoice PDF Lines ({invoiceLines.length})
                  </div>
                  <div className="divide-y divide-slate-100 text-[11px]">
                    {invoiceLines.map((l, idx) => (
                      <div key={idx} className="px-3 py-2 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-medium text-slate-800 truncate">{l.description}</div>
                          <div className="text-[10px] text-slate-400 font-mono">
                            {l.quantity} × {fmtMoney(l.unit_price)}
                          </div>
                        </div>
                        <span className="font-mono font-semibold text-slate-900 shrink-0">
                          {fmtMoney(l.line_total)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="border border-slate-200 rounded-lg overflow-hidden">
                  <div className="px-3 py-2 bg-slate-50 border-b border-slate-200 text-[11px] font-bold text-slate-700">
                    Procurement PO Lines ({poLines.length})
                  </div>
                  <div className="divide-y divide-slate-100 text-[11px]">
                    {poLines.map((l, idx) => (
                      <div key={idx} className="px-3 py-2 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-medium text-slate-800 truncate">{l.description}</div>
                          <div className="text-[10px] text-slate-400 font-mono">
                            {l.qty} × {fmtMoney(l.unit_price)}
                          </div>
                        </div>
                        <span className="font-mono font-semibold text-slate-900 shrink-0">
                          {fmtMoney(l.amount)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}