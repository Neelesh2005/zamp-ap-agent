import React, { useState, useEffect, useRef } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  Cpu,
  Database,
  DollarSign,
  FileText,
  Layers,
  LayoutDashboard,
  Loader2,
  Play,
  RefreshCw,
  Send,
  Settings,
  ShieldAlert,
  Sparkles,
  Upload,
  XCircle,
} from 'lucide-react';
import ReconciliationCard from './components/ReconciliationCard.jsx';
const API_BASE = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '');

const STAGE_SKELETON = [
  { stage_id: 'intake', name: 'Intake & Hash Registration', actor: 'DETERMINISTIC' },
  { stage_id: 'extract', name: 'Multimodal PDF Extraction', actor: 'AI' },
  { stage_id: 'validate', name: 'Math & Mandatory Field Check', actor: 'DETERMINISTIC' },
  { stage_id: 'vendor', name: 'Vendor & Bank Verification', actor: 'DETERMINISTIC' },
  { stage_id: 'duplicate', name: 'Duplicate & Fuzzy Fraud Check', actor: 'DETERMINISTIC' },
  { stage_id: 'po_match', name: 'PO Discovery & Balance Match', actor: 'HYBRID' },
  { stage_id: 'policy', name: 'AOP Policy Decision & Routing', actor: 'HYBRID' },
];

function fmtMoney(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
  }).format(Number(val));
}

function fmtDuration(ms) {
  if (ms === null || ms === undefined) return '';
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function StatusBadge({ status }) {
  const styles = {
    'AUTO-APPROVED': 'bg-emerald-50 text-emerald-700 border-emerald-200',
    'APPROVED (MANUAL)': 'bg-emerald-50 text-emerald-700 border-emerald-200',
    'NEEDS REVIEW': 'bg-amber-50 text-amber-800 border-amber-200',
    'AWAITING VENDOR': 'bg-blue-50 text-blue-700 border-blue-200',
    REJECTED: 'bg-rose-50 text-rose-700 border-rose-200',
    'REJECTED (MANUAL)': 'bg-rose-50 text-rose-700 border-rose-200',
    RUNNING: 'bg-indigo-50 text-indigo-700 border-indigo-200',
    QUEUED: 'bg-slate-100 text-slate-600 border-slate-200',
  };
  const cls = styles[status] || 'bg-slate-100 text-slate-700 border-slate-200';
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}>
      {status === 'RUNNING' && <Loader2 className="w-3 h-3 animate-spin" />}
      {(status === 'AUTO-APPROVED' || status === 'APPROVED (MANUAL)') && <CheckCircle2 className="w-3 h-3" />}
      {(status === 'NEEDS REVIEW' || status === 'AWAITING VENDOR') && <AlertTriangle className="w-3 h-3" />}
      {(status === 'REJECTED' || status === 'REJECTED (MANUAL)') && <XCircle className="w-3 h-3" />}
      {status}
    </span>
  );
}

function ActorBadge({ actor }) {
  if (actor === 'AI') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-violet-100 text-violet-800">
        <Sparkles className="w-2.5 h-2.5" /> AI VISION
      </span>
    );
  }
  if (actor === 'HYBRID') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-sky-100 text-sky-800">
        <Layers className="w-2.5 h-2.5" /> HYBRID
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-700">
      <Cpu className="w-2.5 h-2.5" /> PYTHON RULE
    </span>
  );
}

export default function App() {
  const [tab, setTab] = useState('dashboard'); // 'dashboard' | 'run' | 'procurement'
  const [samples, setSamples] = useState([]);
  const [runsData, setRunsData] = useState({
    metrics: {
      total_runs: 0,
      auto_approved: 0,
      needs_review: 0,
      rejected: 0,
      touchless_rate: 0,
      dollars_protected: 0,
      total_processed_value: 0,
    },
    runs: [],
  });
  const [vendors, setVendors] = useState([]);
  const [pos, setPos] = useState([]);
  const [history, setHistory] = useState([]);
  const [policy, setPolicy] = useState(null);
  const [policySaved, setPolicySaved] = useState(false);

  // Active Live / Inspected Run State
  const [activeRunId, setActiveRunId] = useState(null);
  const [activeRun, setActiveRun] = useState(null);
  const [liveStages, setLiveStages] = useState({});
  const [runningStageId, setRunningStageId] = useState(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [expandedStages, setExpandedStages] = useState({});
  const [humanNote, setHumanNote] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const [copiedEmail, setCopiedEmail] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [bannerError, setBannerError] = useState(null);

  const eventSourceRef = useRef(null);
  const fileInputRef = useRef(null);

  async function refreshAll() {
    try {
      const [sRes, rRes, vRes, pRes, hRes, polRes] = await Promise.all([
        fetch(`${API_BASE}/api/samples`),
        fetch(`${API_BASE}/api/runs`),
        fetch(`${API_BASE}/api/vendors`),
        fetch(`${API_BASE}/api/pos`),
        fetch(`${API_BASE}/api/history`),
        fetch(`${API_BASE}/api/policy`),
      ]);
      if (sRes.ok) setSamples(await sRes.json());
      if (rRes.ok) setRunsData(await rRes.json());
      if (vRes.ok) setVendors(await vRes.json());
      if (pRes.ok) setPos(await pRes.json());
      if (hRes.ok) setHistory(await hRes.json());
      if (polRes.ok) setPolicy(await polRes.json());
      setBannerError(null);
    } catch {
      setBannerError('Cannot connect to backend at http://127.0.0.1:8000. Make sure uvicorn is running in your first terminal.');
    }
  }

  useEffect(() => {
    refreshAll();
    return () => {
      if (eventSourceRef.current) eventSourceRef.current.close();
    };
  }, []);

  function closeStream() {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    setIsStreaming(false);
    setRunningStageId(null);
  }

  function startStreamingRun(runId, filename) {
    closeStream();
    setActiveRunId(runId);
    setActiveRun({
      run_id: runId,
      filename,
      status: 'RUNNING',
      decision_reason: null,
      extracted: null,
      stages: [],
      audit_log: [],
      vendor_email_draft: null,
    });
    setLiveStages({});
    setExpandedStages({});
    setHumanNote('');
    setIsStreaming(true);
    setTab('run');

    const es = new EventSource(`${API_BASE}/api/runs/${runId}/stream`);
    eventSourceRef.current = es;

    es.onmessage = async (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === 'stage_start') {
          setRunningStageId(msg.stage_id);
        } else if (msg.type === 'stage') {
          setLiveStages((prev) => ({ ...prev, [msg.stage_id]: msg }));
          setRunningStageId(null);
          if (msg.status === 'FAIL' || msg.status === 'WARN') {
            setExpandedStages((prev) => ({ ...prev, [msg.stage_id]: true }));
          }
        } else if (msg.type === 'complete' || msg.type === 'error') {
          closeStream();
          const detailRes = await fetch(`${API_BASE}/api/runs/${runId}`);
          if (detailRes.ok) {
            const fullRun = await detailRes.json();
            setActiveRun(fullRun);
            const map = {};
            (fullRun.stages || []).forEach((st) => {
              map[st.stage_id] = st;
            });
            setLiveStages(map);
          }
          refreshAll();
        }
      } catch (err) {
        console.error('Stream parse error:', err);
      }
    };

    es.onerror = () => {
      closeStream();
      refreshAll();
    };
  }

  async function handleRunSample(filename) {
    setBannerError(null);
    try {
      const res = await fetch(`${API_BASE}/api/runs/sample/${encodeURIComponent(filename)}`, {
        method: 'POST',
      });
      if (!res.ok) throw new Error('Failed to start sample run');
      const data = await res.json();
      startStreamingRun(data.run_id, data.filename);
    } catch (e) {
      setBannerError(e.message);
    }
  }

  async function handleFileUpload(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setBannerError('Please upload a PDF invoice file.');
      return;
    }
    setUploading(true);
    setBannerError(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(`${API_BASE}/api/runs/upload`, {
        method: 'POST',
        body: fd,
      });
      if (!res.ok) throw new Error('Upload failed');
      const data = await res.json();
      startStreamingRun(data.run_id, data.filename);
    } catch (e) {
      setBannerError(e.message);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  async function openExistingRun(runId) {
    closeStream();
    setActiveRunId(runId);
    setTab('run');
    setExpandedStages({});
    setHumanNote('');
    const res = await fetch(`${API_BASE}/api/runs/${runId}`);
    if (res.ok) {
      const fullRun = await res.json();
      setActiveRun(fullRun);
      const map = {};
      const exp = {};
      (fullRun.stages || []).forEach((st) => {
        map[st.stage_id] = st;
        if (st.status === 'FAIL' || st.status === 'WARN') exp[st.stage_id] = true;
      });
      setLiveStages(map);
      setExpandedStages(exp);
    }
  }

  async function submitHumanAction(action) {
    if (!activeRunId) return;
    setActionBusy(true);
    try {
      const res = await fetch(`${API_BASE}/api/runs/${activeRunId}/action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, note: humanNote }),
      });
      if (res.ok) {
        const updated = await res.json();
        setActiveRun(updated);
        setHumanNote('');
        refreshAll();
      }
    } finally {
      setActionBusy(false);
    }
  }

  async function handleSavePolicy(e) {
    e.preventDefault();
    if (!policy) return;
    const res = await fetch(`${API_BASE}/api/policy`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(policy),
    });
    if (res.ok) {
      setPolicySaved(true);
      setTimeout(() => setPolicySaved(false), 2500);
    }
  }

  async function handleResetDemo() {
    setResetting(true);
    closeStream();
    try {
      await fetch(`${API_BASE}/api/admin/reset`, { method: 'POST' });
      setActiveRunId(null);
      setActiveRun(null);
      setLiveStages({});
      setTab('dashboard');
      await refreshAll();
    } finally {
      setResetting(false);
    }
  }

  function copyEmailDraft() {
    if (!activeRun?.vendor_email_draft) return;
    navigator.clipboard.writeText(activeRun.vendor_email_draft);
    setCopiedEmail(true);
    setTimeout(() => setCopiedEmail(false), 2000);
  }

  const m = runsData.metrics;

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      {/* Top Navigation Bar */}
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200 px-6 min-h-16 py-2.5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3 shrink-0">
          <div className="w-9 h-9 rounded-lg bg-slate-900 text-white flex items-center justify-center font-bold text-sm shadow-sm shrink-0">
            AP
          </div>
          <div className="text-left">
            <h1 className="text-sm font-bold tracking-tight text-slate-900 whitespace-nowrap">
              Meridian AP Digital Employee
            </h1>
            <p className="text-[11px] text-slate-500 whitespace-nowrap">
              Governed Invoice-to-PO Reconciliation &amp; AOP Engine
            </p>
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav className="flex items-center gap-1 bg-slate-100 p-1 rounded-lg shrink-0">
          <button
            onClick={() => setTab('dashboard')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold whitespace-nowrap transition ${
              tab === 'dashboard'
                ? 'bg-white text-slate-900 shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <LayoutDashboard className="w-3.5 h-3.5 shrink-0" /> Command Dashboard
          </button>
          <button
            onClick={() => setTab('run')}
            disabled={!activeRunId}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold whitespace-nowrap transition ${
              tab === 'run'
                ? 'bg-white text-slate-900 shadow-sm'
                : activeRunId
                ? 'text-slate-600 hover:text-slate-900'
                : 'text-slate-400 cursor-not-allowed'
            }`}
          >
            <Activity className="w-3.5 h-3.5 shrink-0" />
            Live Run View
            {isStreaming && <span className="w-2 h-2 rounded-full bg-indigo-600 animate-ping" />}
          </button>
          <button
            onClick={() => setTab('procurement')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold whitespace-nowrap transition ${
              tab === 'procurement'
                ? 'bg-white text-slate-900 shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Database className="w-3.5 h-3.5 shrink-0" /> Procurement &amp; AOP
          </button>
        </nav>

        <button
          onClick={handleResetDemo}
          disabled={resetting}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 whitespace-nowrap shrink-0 transition"
          title="Reset database, PO balances, and run history for a clean demo"
        >
          <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${resetting ? 'animate-spin' : ''}`} />
          Reset Demo Data
        </button>
      </header>

      {bannerError && (
        <div className="bg-rose-50 border-b border-rose-200 px-6 py-2.5 text-xs text-rose-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{bannerError}</span>
        </div>
      )}

      {/* ============================================================ */}
      {/* TAB 1: COMMAND DASHBOARD                                     */}
      {/* ============================================================ */}
      {tab === 'dashboard' && (
        <main className="max-w-7xl w-full mx-auto px-6 py-6 space-y-6">
          {/* KPI Strip */}
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs font-medium text-slate-500">
                <span>Invoices Processed</span>
                <FileText className="w-4 h-4 text-slate-400" />
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900">{m.total_runs}</div>
              <div className="mt-1 text-xs text-slate-500">
                Total value: {fmtMoney(m.total_processed_value)}
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs font-medium text-slate-500">
                <span>Touchless Auto-Approve</span>
                <CheckCircle2 className="w-4 h-4 text-emerald-500" />
              </div>
              <div className="mt-2 text-2xl font-bold text-emerald-600">{m.touchless_rate}%</div>
              <div className="mt-1 text-xs text-slate-500">
                {m.auto_approved} approved without human touch
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs font-medium text-slate-500">
                <span>Exceptions &amp; Holds Caught</span>
                <ShieldAlert className="w-4 h-4 text-amber-500" />
              </div>
              <div className="mt-2 text-2xl font-bold text-amber-600">
                {m.needs_review + m.rejected}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {m.needs_review} pending review · {m.rejected} blocked
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs font-medium text-slate-500">
                <span>Risk Exposure Protected</span>
                <DollarSign className="w-4 h-4 text-indigo-500" />
              </div>
              <div className="mt-2 text-2xl font-bold text-indigo-600">
                {fmtMoney(m.dollars_protected)}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                Stopped from overbilling, fraud, or duplicates
              </div>
            </div>
          </section>

          {/* Intake Panel: Upload + 1-Click Demo Scenarios */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Upload Custom PDF */}
            <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
              <div>
                <h2 className="text-sm font-bold text-slate-900">Upload Any Invoice PDF</h2>
                <p className="text-xs text-slate-500 mt-1">
                  Drop a real digital or scanned vendor invoice PDF to watch the 7-stage agent run live.
                </p>
              </div>

              <div
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const file = e.dataTransfer.files?.[0];
                  handleFileUpload(file);
                }}
                onClick={() => fileInputRef.current?.click()}
                className="mt-4 border-2 border-dashed border-slate-300 hover:border-indigo-400 hover:bg-indigo-50/30 rounded-xl p-6 text-center cursor-pointer transition"
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf"
                  className="hidden"
                  onChange={(e) => handleFileUpload(e.target.files?.[0])}
                />
                {uploading ? (
                  <Loader2 className="w-8 h-8 text-indigo-600 mx-auto animate-spin" />
                ) : (
                  <Upload className="w-8 h-8 text-slate-400 mx-auto" />
                )}
                <p className="mt-2 text-xs font-semibold text-slate-700">
                  {uploading ? 'Uploading PDF...' : 'Click to browse or drag & drop PDF'}
                </p>
                <p className="mt-1 text-[11px] text-slate-400">
                  Supports clean digital PDFs &amp; scanned images
                </p>
              </div>
            </div>

            {/* 1-Click Scenario Runner */}
            <div className="lg:col-span-8 bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-bold text-slate-900">
                    Prepared Demo Scenarios (Happy Path + 4 Edge Cases)
                  </h2>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Click Run Live to execute the real PDF through Gemini Vision + deterministic Python AOP rules.
                  </p>
                </div>
              </div>

              <div className="mt-4 divide-y divide-slate-100 border border-slate-200 rounded-lg overflow-hidden">
                {samples.map((s) => (
                  <div
                    key={s.filename}
                    className="px-4 py-3 flex items-center justify-between gap-4 hover:bg-slate-50 transition"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-semibold text-slate-900 truncate">
                          {s.label}
                        </span>
                        <span className="text-[10px] font-medium px-2 py-0.5 rounded bg-slate-100 text-slate-600 shrink-0">
                          Expected: {s.expected}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5 font-mono">
                        {s.filename} · {s.size_kb} KB
                      </div>
                    </div>

                    <button
                      onClick={() => handleRunSample(s.filename)}
                      className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-indigo-600 text-white text-xs font-semibold transition shadow-sm"
                    >
                      <Play className="w-3 h-3 fill-current" /> Run Live
                    </button>
                  </div>
                ))}
                {samples.length === 0 && (
                  <div className="p-6 text-center text-xs text-slate-400">
                    No sample PDFs found in sample_invoices/.
                  </div>
                )}
              </div>
            </div>
          </section>

          {/* Run History Table */}
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-bold text-slate-900">Processing Run History</h2>
                <p className="text-xs text-slate-500">
                  Click any row to inspect its PDF evidence, 7-stage execution trace, and audit log.
                </p>
              </div>
              <span className="text-xs text-slate-400">{runsData.runs.length} total runs</span>
            </div>

            {runsData.runs.length === 0 ? (
              <div className="p-10 text-center text-xs text-slate-400">
                No invoices processed yet. Click any <strong>Run Live</strong> button above to watch the agent execute.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider border-b border-slate-200">
                    <tr>
                      <th className="px-5 py-3">Run ID</th>
                      <th className="px-4 py-3">Vendor</th>
                      <th className="px-4 py-3">Invoice #</th>
                      <th className="px-4 py-3">Matched PO</th>
                      <th className="px-4 py-3 text-right">Amount</th>
                      <th className="px-4 py-3">Decision</th>
                      <th className="px-5 py-3">Summary</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {runsData.runs.map((r) => (
                      <tr
                        key={r.run_id}
                        onClick={() => openExistingRun(r.run_id)}
                        className="hover:bg-indigo-50/40 cursor-pointer transition"
                      >
                        <td className="px-5 py-3 font-mono font-semibold text-indigo-700 whitespace-nowrap">
                          {r.run_id}
                        </td>
                        <td className="px-4 py-3 font-medium text-slate-900">
                          {r.vendor_name || r.filename}
                        </td>
                        <td className="px-4 py-3 font-mono text-slate-600">
                          {r.invoice_number || '—'}
                        </td>
                        <td className="px-4 py-3 font-mono text-slate-600">
                          {r.po_number || '—'}
                        </td>
                        <td className="px-4 py-3 text-right font-semibold text-slate-900 whitespace-nowrap">
                          {fmtMoney(r.total_amount)}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap">
                          <StatusBadge status={r.status} />
                        </td>
                        <td className="px-5 py-3 text-slate-500 max-w-xs truncate">
                          {r.decision_reason || 'Processing...'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </main>
      )}

      {/* ============================================================ */}
      {/* TAB 2: LIVE RUN & EVIDENCE INSPECTOR                         */}
      {/* ============================================================ */}
      {tab === 'run' && activeRun && (
        <main className="max-w-[1440px] w-full mx-auto px-6 py-5 space-y-4">
          {/* Sub-header */}
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200 rounded-xl px-5 py-3.5 shadow-sm">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setTab('dashboard')}
                className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-600 transition"
                title="Back to Dashboard"
              >
                <ArrowLeft className="w-4 h-4" />
              </button>
              <div>
                <div className="flex items-center gap-2.5">
                  <span className="font-mono text-xs font-bold text-indigo-700">
                    {activeRun.run_id}
                  </span>
                  <span className="text-sm font-bold text-slate-900">
                    {activeRun.vendor_name || activeRun.filename}
                  </span>
                  <StatusBadge status={activeRun.status} />
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  Source file: <span className="font-mono">{activeRun.filename}</span>
                  {activeRun.invoice_number ? ` · Invoice ${activeRun.invoice_number}` : ''}
                  {activeRun.po_number ? ` · Matched ${activeRun.po_number}` : ''}
                </p>
              </div>
            </div>
            <div className="text-right">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                Invoice Total
              </div>
              <div className="text-lg font-bold text-slate-900">
                {fmtMoney(activeRun.total_amount)}
              </div>
            </div>
          </div>

          {/* Split Screen: Left = PDF + Extracted Data, Right = Live Pipeline + Decision + HITL */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            {/* LEFT PANE: PDF Viewer + Extracted Line Items */}
            <div className="lg:col-span-5 space-y-4">
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                    <FileText className="w-3.5 h-3.5 text-slate-500" /> Source Invoice Evidence (PDF)
                  </span>
                  <a
                    href={`${API_BASE}/api/runs/${activeRunId}/pdf`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[11px] font-semibold text-indigo-600 hover:underline"
                  >
                    Open Full PDF ↗
                  </a>
                </div>
                <iframe
                  title="Invoice PDF"
                  src={`${API_BASE}/api/runs/${activeRunId}/pdf`}
                  className="w-full h-[540px] bg-slate-200"
                />
              </div>

              {/* Extracted Structured Data Card */}
              {activeRun.extracted && (
                <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                      AI-Extracted Invoice Payload
                    </h3>
                    <span className="text-[11px] px-2 py-0.5 rounded bg-violet-50 text-violet-700 font-semibold">
                      Conf: {Math.round((activeRun.extracted.extraction_confidence || 0) * 100)}%
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs bg-slate-50 p-3 rounded-lg border border-slate-100">
                    <div>
                      <span className="text-slate-400 block text-[10px]">INVOICE #</span>
                      <span className="font-mono font-semibold">{activeRun.extracted.invoice_number || 'MISSING'}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px]">PRINTED PO #</span>
                      <span className="font-mono font-semibold">{activeRun.extracted.po_number || 'None (Implied)'}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px]">INVOICE DATE</span>
                      <span className="font-mono">{activeRun.extracted.invoice_date || '—'}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px]">REMITTANCE ACCT</span>
                      <span className="font-mono">
                        {activeRun.extracted.account_number
                          ? `••••${activeRun.extracted.account_number.slice(-4)}`
                          : '—'}
                      </span>
                    </div>
                  </div>

                  {activeRun.extracted.line_items?.length > 0 && (
                    <table className="w-full text-[11px]">
                      <thead className="text-slate-400 border-b border-slate-200">
                        <tr>
                          <th className="py-1.5 text-left font-semibold">Line Item</th>
                          <th className="py-1.5 text-right font-semibold">Qty</th>
                          <th className="py-1.5 text-right font-semibold">Unit</th>
                          <th className="py-1.5 text-right font-semibold">Total</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {activeRun.extracted.line_items.map((item, idx) => (
                          <tr key={idx}>
                            <td className="py-1.5 pr-2 text-slate-700">{item.description}</td>
                            <td className="py-1.5 text-right font-mono">{item.quantity}</td>
                            <td className="py-1.5 text-right font-mono">{fmtMoney(item.unit_price)}</td>
                            <td className="py-1.5 text-right font-mono font-semibold">{fmtMoney(item.line_total)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}
            </div>

            {/* RIGHT PANE: Live 7-Stage Pipeline + Decision + HITL + Audit Trail */}
            <div className="lg:col-span-7 space-y-4">
              {/* Final Decision Banner */}
              {!isStreaming && activeRun.decision_reason && (
                <div
                  className={`rounded-xl border p-4 shadow-sm ${
                    activeRun.status.includes('APPROVED')
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-950'
                      : activeRun.status.includes('REJECTED')
                      ? 'bg-rose-50 border-rose-200 text-rose-950'
                      : 'bg-amber-50 border-amber-200 text-amber-950'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider">
                      Agent Decision &amp; Reasoning
                    </span>
                    <StatusBadge status={activeRun.status} />
                  </div>
                  <p className="mt-2 text-xs leading-relaxed font-medium">
                    {activeRun.decision_reason}
                  </p>
                </div>
              )}
              {/* Executive Visual Reconciliation & Diff Card */} 
              <ReconciliationCard                                 // <-- ADD THIS
                activeRun={activeRun}                             // <-- ADD THIS
                liveStages={liveStages}                           // <-- ADD THIS
                isStreaming={isStreaming}                         // <-- ADD THIS
              />

              {/* Live 7-Stage Execution Pipeline */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-2">
                    <Activity className="w-4 h-4 text-indigo-600" />
                    Live 7-Stage Execution Trace
                  </h3>
                  <span className="text-[11px] text-slate-400">
                    {isStreaming ? 'Executing live...' : 'Execution complete'}
                  </span>
                </div>

                <div className="divide-y divide-slate-100">
                  {STAGE_SKELETON.map((skel, index) => {
                    const done = liveStages[skel.stage_id];
                    const isRunning = runningStageId === skel.stage_id;
                    const isExpanded = !!expandedStages[skel.stage_id];

                    return (
                      <div key={skel.stage_id} className="px-5 py-3.5">
                        <div
                          onClick={() =>
                            done &&
                            setExpandedStages((prev) => ({
                              ...prev,
                              [skel.stage_id]: !prev[skel.stage_id],
                            }))
                          }
                          className={`flex items-start justify-between gap-3 ${done ? 'cursor-pointer' : ''}`}
                        >
                          <div className="flex items-start gap-3 min-w-0">
                            <div className="mt-0.5 shrink-0">
                              {isRunning ? (
                                <Loader2 className="w-4 h-4 text-indigo-600 animate-spin" />
                              ) : done?.status === 'PASS' ? (
                                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                              ) : done?.status === 'WARN' ? (
                                <AlertTriangle className="w-4 h-4 text-amber-500" />
                              ) : done?.status === 'FAIL' ? (
                                <XCircle className="w-4 h-4 text-rose-600" />
                              ) : (
                                <Clock className="w-4 h-4 text-slate-300" />
                              )}
                            </div>

                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-xs font-bold text-slate-900">
                                  {index + 1}. {skel.name}
                                </span>
                                <ActorBadge actor={done?.actor || skel.actor} />
                              </div>
                              <p className="text-xs text-slate-600 mt-1 leading-relaxed">
                                {isRunning
                                  ? skel.stage_id === 'extract'
                                    ? 'Reading PDF page image with Gemini Vision...'
                                    : 'Running deterministic verification checks...'
                                  : done?.summary || 'Waiting for previous stage...'}
                              </p>
                            </div>
                          </div>

                          <div className="flex items-center gap-2 shrink-0">
                            {done && (
                              <span className="text-[11px] font-mono text-slate-400">
                                {fmtDuration(done.duration_ms)}
                              </span>
                            )}
                            {done &&
                              (isExpanded ? (
                                <ChevronDown className="w-4 h-4 text-slate-400" />
                              ) : (
                                <ChevronRight className="w-4 h-4 text-slate-400" />
                              ))}
                          </div>
                        </div>

                        {/* Expandable Evidence Details */}
                        {done && isExpanded && done.details && (
                          <div className="mt-3 ml-7 bg-slate-50 border border-slate-200 rounded-lg p-3 grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-[11px]">
                            {Object.entries(done.details).map(([k, v]) => (
                              <div key={k} className="flex flex-col">
                                <span className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                                  {k.replace(/_/g, ' ')}
                                </span>
                                <span className="font-mono text-slate-800 break-words">
                                  {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Ready-to-Send Vendor Follow-Up Email Draft */}
              {!isStreaming && activeRun.vendor_email_draft && (
                <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                  <div className="px-5 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                      <Send className="w-3.5 h-3.5 text-indigo-600" />
                      AI-Drafted Vendor Remediation Email (Human-in-the-Loop)
                    </span>
                    <button
                      onClick={copyEmailDraft}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white border border-slate-200 hover:bg-slate-100 text-[11px] font-semibold text-slate-700 transition"
                    >
                      {copiedEmail ? (
                        <>
                          <Check className="w-3 h-3 text-emerald-600" /> Copied
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" /> Copy Draft
                        </>
                      )}
                    </button>
                  </div>
                  <pre className="p-4 text-xs text-slate-700 whitespace-pre-wrap font-sans leading-relaxed bg-white">
                    {activeRun.vendor_email_draft}
                  </pre>
                </div>
              )}

              {/* Human-in-the-Loop Action Bar */}
              {!isStreaming && (
                <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                      Human-in-the-Loop Resolution &amp; Audit Sign-Off
                    </h3>
                    {activeRun.human_action && (
                      <span className="text-[11px] font-semibold text-indigo-700 bg-indigo-50 px-2.5 py-0.5 rounded-full">
                        Recorded: {activeRun.human_action}
                      </span>
                    )}
                  </div>

                  <input
                    type="text"
                    value={humanNote}
                    onChange={(e) => setHumanNote(e.target.value)}
                    placeholder="Add audit justification note (e.g., 'Confirmed bank update via callback with CFO' or 'Credit note requested')..."
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      disabled={actionBusy}
                      onClick={() => submitHumanAction('APPROVE')}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold transition disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve &amp; Deduct PO
                    </button>
                    <button
                      disabled={actionBusy}
                      onClick={() => submitHumanAction('REQUEST_INFO')}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold transition disabled:opacity-50"
                    >
                      <Send className="w-3.5 h-3.5" /> Hold &amp; Request Vendor Action
                    </button>
                    <button
                      disabled={actionBusy}
                      onClick={() => submitHumanAction('REJECT')}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold transition disabled:opacity-50"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject Invoice
                    </button>
                  </div>
                </div>
              )}

              {/* Immutable Audit Trail */}
              {!isStreaming && activeRun.audit_log?.length > 0 && (
                <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 mb-2.5">
                    Immutable Audit Trail
                  </h3>
                  <div className="space-y-1.5 max-h-48 overflow-y-auto font-mono text-[11px]">
                    {activeRun.audit_log.map((entry, idx) => (
                      <div key={idx} className="flex gap-2 text-slate-600">
                        <span className="text-slate-400 shrink-0">
                          {new Date(entry.timestamp).toLocaleTimeString()}
                        </span>
                        <span className="font-bold text-slate-800 shrink-0">[{entry.actor}]</span>
                        <span>{entry.event}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </main>
      )}

      {/* ============================================================ */}
      {/* TAB 3: PROCUREMENT LEDGER & LIVE AOP POLICY CONSOLE          */}
      {/* ============================================================ */}
      {tab === 'procurement' && (
        <main className="max-w-7xl w-full mx-auto px-6 py-6 space-y-6">
          {/* Editable AOP Policy Console */}
          {policy && (
            <section className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                    <Settings className="w-4 h-4 text-indigo-600" />
                    Agent Operating Procedure (AOP) — Live Policy Rules
                  </h2>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Deterministic guardrails enforced in Python on every invoice run. Edit live and re-run any scenario.
                  </p>
                </div>
                {policySaved && (
                  <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 px-3 py-1 rounded-full">
                    Policy updated live!
                  </span>
                )}
              </div>

              <form onSubmit={handleSavePolicy} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 items-end">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Price Tolerance (%)
                  </label>
                  <input
                    type="number"
                    step="0.1"
                    value={policy.price_tolerance_pct}
                    onChange={(e) => setPolicy({ ...policy, price_tolerance_pct: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Max Tolerance ($)
                  </label>
                  <input
                    type="number"
                    step="1"
                    value={policy.price_tolerance_abs}
                    onChange={(e) => setPolicy({ ...policy, price_tolerance_abs: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Auto-Approve Cap ($)
                  </label>
                  <input
                    type="number"
                    step="100"
                    value={policy.auto_approve_max_amount}
                    onChange={(e) => setPolicy({ ...policy, auto_approve_max_amount: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Duplicate Window (Days)
                  </label>
                  <input
                    type="number"
                    value={policy.duplicate_window_days}
                    onChange={(e) => setPolicy({ ...policy, duplicate_window_days: parseInt(e.target.value, 10) })}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 font-mono"
                  />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={policy.require_bank_match}
                      onChange={(e) => setPolicy({ ...policy, require_bank_match: e.target.checked })}
                      className="rounded border-slate-300 text-indigo-600"
                    />
                    Strict Bank Check
                  </label>
                  <button
                    type="submit"
                    className="px-4 py-2 rounded-lg bg-slate-900 hover:bg-indigo-600 text-white text-xs font-semibold transition"
                  >
                    Save AOP
                  </button>
                </div>
              </form>
            </section>
          )}

          {/* Open Purchase Orders (Live Remaining Balances) */}
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200">
              <h2 className="text-sm font-bold text-slate-900">
                Procurement Purchase Orders (Live Cumulative Ledger)
              </h2>
              <p className="text-xs text-slate-500">
                Watch remaining balances automatically deduct as invoices are approved.
              </p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] border-b border-slate-200">
                  <tr>
                    <th className="px-5 py-3">PO Number</th>
                    <th className="px-4 py-3">Vendor</th>
                    <th className="px-4 py-3">Description</th>
                    <th className="px-4 py-3 text-right">PO Total</th>
                    <th className="px-4 py-3 text-right">Billed to Date</th>
                    <th className="px-4 py-3 text-right">Remaining</th>
                    <th className="px-5 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {pos.map((po) => {
                    const pct = Math.min(100, Math.round((po.billed_to_date / po.total_amount) * 100));
                    return (
                      <tr key={po.po_number}>
                        <td className="px-5 py-3 font-mono font-bold text-slate-900">{po.po_number}</td>
                        <td className="px-4 py-3 font-medium">{po.vendor_name}</td>
                        <td className="px-4 py-3 text-slate-600">{po.description}</td>
                        <td className="px-4 py-3 text-right font-mono">{fmtMoney(po.total_amount)}</td>
                        <td className="px-4 py-3 text-right font-mono">
                          <div>{fmtMoney(po.billed_to_date)}</div>
                          <div className="w-24 ml-auto h-1.5 bg-slate-100 rounded-full overflow-hidden mt-1">
                            <div
                              className={`h-full ${pct >= 100 ? 'bg-slate-500' : 'bg-indigo-600'}`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-bold text-emerald-700">
                          {fmtMoney(po.remaining_amount)}
                        </td>
                        <td className="px-5 py-3">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                              po.status === 'OPEN'
                                ? 'bg-emerald-50 text-emerald-700'
                                : 'bg-slate-200 text-slate-600'
                            }`}
                          >
                            {po.status}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Approved Vendor Master + Paid History */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h2 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                  <Building2 className="w-4 h-4 text-slate-500" /> Approved Vendor Master
                </h2>
              </div>
              <div className="divide-y divide-slate-100 text-xs">
                {vendors.map((v) => (
                  <div key={v.id} className="px-5 py-3 flex items-center justify-between">
                    <div>
                      <div className="font-semibold text-slate-900">
                        {v.name} <span className="text-slate-400 font-mono">({v.id})</span>
                      </div>
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        {v.bank_name} · Acct {v.account_masked} · {v.contact_email}
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-700">
                      {v.status}
                    </span>
                  </div>
                ))}
              </div>
            </section>

            <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h2 className="text-sm font-bold text-slate-900">
                  Prior Paid / Approved Invoice Ledger (Duplicate Shield)
                </h2>
              </div>
              <div className="divide-y divide-slate-100 text-xs">
                {history.map((h) => (
                  <div key={h.id} className="px-5 py-3 flex items-center justify-between">
                    <div>
                      <div className="font-mono font-semibold text-slate-900">
                        {h.invoice_number}{' '}
                        <span className="text-slate-400 font-sans font-normal">
                          · PO {h.po_number} · {h.invoice_date}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500">Vendor ID: {h.vendor_id}</div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono font-bold text-slate-900">{fmtMoney(h.total_amount)}</div>
                      <span className="text-[10px] font-bold text-slate-500">{h.status}</span>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>
        </main>
      )}
    </div>
  );
}