import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  Eye,
  Keyboard,
  Loader2,
  Send,
  ShieldCheck,
} from "lucide-react";
import { useParams } from "react-router-dom";
import { api, ApiError, AttendanceRecord, ExportResponse, SessionDetail, withTokenUrl } from "../api/client";
import { SheetOverlayModal } from "../components/SheetOverlayModal";
import { StatusBadge } from "../components/StatusBadge";

export function ScanSessionPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const id = Number(sessionId);

  const [session, setSession] = useState<SessionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showAllRows, setShowAllRows] = useState(false);
  const [focusedIndex, setFocusedIndex] = useState(0);
  const [overlayOpen, setOverlayOpen] = useState(false);

  const [uploaderMode, setUploaderMode] = useState<"file_export" | "http_api">("file_export");
  const [exportFormat, setExportFormat] = useState<"xlsx" | "csv">("xlsx");
  const [submitting, setSubmitting] = useState(false);
  const [exportResult, setExportResult] = useState<ExportResponse | null>(null);
  const [savingRecordId, setSavingRecordId] = useState<number | null>(null);

  const loadSession = useCallback(async () => {
    try {
      const data = await api.getSession(id);
      setSession(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load session");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  const flaggedRecords = useMemo(
    () => (session?.records || []).filter((r) => r.status === "FLAGGED"),
    [session]
  );

  const visibleRecords: AttendanceRecord[] = useMemo(() => {
    if (!session) return [];
    return showAllRows ? session.records : flaggedRecords;
  }, [session, showAllRows, flaggedRecords]);

  const handleMark = useCallback(
    async (record: AttendanceRecord, newStatus: "P" | "AB") => {
      if (!session) return;
      setSavingRecordId(record.id);
      setError(null);
      try {
        await api.verifyRecord(session.id, record.id, newStatus);
        await loadSession();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to update record");
      } finally {
        setSavingRecordId(null);
      }
    },
    [session, loadSession]
  );

  // Desktop keyboard shortcuts: P = Present, A = Absent, Arrows = Navigate, V = Full Sheet Overlay
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement ||
        e.target instanceof HTMLSelectElement
      ) {
        return;
      }
      if (visibleRecords.length === 0) return;
      const safeIdx = Math.min(focusedIndex, visibleRecords.length - 1);
      const current = visibleRecords[safeIdx];

      if (e.key.toLowerCase() === "p" && current) {
        e.preventDefault();
        handleMark(current, "P");
      } else if (e.key.toLowerCase() === "a" && current) {
        e.preventDefault();
        handleMark(current, "AB");
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setFocusedIndex((prev) => Math.min(prev + 1, visibleRecords.length - 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setFocusedIndex((prev) => Math.max(prev - 1, 0));
      } else if (e.key.toLowerCase() === "v") {
        e.preventDefault();
        setOverlayOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [visibleRecords, focusedIndex, handleMark]);

  const handleSubmit = async (allowOverwrite = false) => {
    if (!session) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.submitSession(session.id, {
        uploader_mode: uploaderMode,
        export_format: exportFormat,
        allow_overwrite: allowOverwrite,
      });
      setExportResult(res);
      await loadSession();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && err.message.includes("Duplicate upload blocked")) {
        if (window.confirm(`${err.message}\n\nOverwrite previous submission?`)) {
          await handleSubmit(true);
          return;
        }
      }
      setError(err instanceof Error ? err.message : "Submit failed");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="py-16 flex flex-col items-center gap-3 text-slate-500">
        <Loader2 className="w-7 h-7 animate-spin text-brand-600" />
        <span>Loading attendance session...</span>
      </div>
    );
  }

  if (!session) {
    return <div className="p-6 bg-rose-50 text-rose-800 rounded-xl">{error || "Session not found"}</div>;
  }

  const readyToSubmit = session.flagged_count === 0 && session.total_students > 0;

  return (
    <div className="space-y-6">
      {/* Header & Summary */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-xl font-bold text-slate-900">
                {session.subject_code} — {session.subject_name}
              </h1>
              <StatusBadge status={session.status} />
            </div>
            <p className="text-sm text-slate-500 mt-0.5">
              {session.class_name} · Date: {session.session_date} · Confidence Threshold:{" "}
              {Math.round(session.confidence_threshold * 100)}%
            </p>
          </div>
          <button
            type="button"
            onClick={() => setOverlayOpen(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700"
          >
            <Eye className="w-4 h-4" />
            <span>View Full Sheet (V)</span>
          </button>
        </div>

        {/* Quality warnings if any */}
        {session.uploaded_images
          .filter((img) => img.quality_status === "warning")
          .map((img) => (
            <div
              key={img.id}
              className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-center gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-amber-600" />
              <span>
                Page {img.page_number}: {img.quality_message} (Quality score {Math.round(img.quality_score * 100)}%)
              </span>
            </div>
          ))}

        {/* Summary metrics */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xs text-slate-500">Total Students</div>
            <div className="text-xl font-bold text-slate-900">{session.total_students}</div>
          </div>
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200">
            <div className="text-xs text-emerald-700">Present (P)</div>
            <div className="text-xl font-bold text-emerald-800">{session.present_count}</div>
          </div>
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200">
            <div className="text-xs text-rose-700">Absent (AB)</div>
            <div className="text-xl font-bold text-rose-800">{session.absent_count}</div>
          </div>
          <div className="p-3 rounded-xl bg-blue-50 border border-blue-200">
            <div className="text-xs text-blue-700">Auto-Read</div>
            <div className="text-xl font-bold text-blue-800">{session.auto_read_count}</div>
          </div>
          <div className="p-3 rounded-xl bg-amber-50 border border-amber-200">
            <div className="text-xs text-amber-700">Verified / Flagged</div>
            <div className="text-xl font-bold text-amber-800">
              {session.verified_count} / <span className="text-amber-600">{session.flagged_count}</span>
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-sm" role="alert">
          {error}
        </div>
      )}

      {/* Verification Queue / Full List */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-bold text-slate-900">
              {showAllRows
                ? `All Extracted Rows (${session.records.length})`
                : `Flagged Verification Queue (${flaggedRecords.length})`}
            </h2>
            <p className="text-xs text-slate-500 flex items-center gap-1.5 mt-0.5">
              <Keyboard className="w-3.5 h-3.5" />
              <span>Shortcuts: press P for Present, A for Absent, ↑/↓ to navigate.</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setShowAllRows(false);
                setFocusedIndex(0);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${
                !showAllRows ? "bg-amber-100 text-amber-900" : "bg-slate-100 text-slate-600"
              }`}
            >
              Flagged Only ({flaggedRecords.length})
            </button>
            <button
              type="button"
              onClick={() => {
                setShowAllRows(true);
                setFocusedIndex(0);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${
                showAllRows ? "bg-brand-100 text-brand-900" : "bg-slate-100 text-slate-600"
              }`}
            >
              All Rows / Override ({session.records.length})
            </button>
          </div>
        </div>

        {visibleRecords.length === 0 ? (
          <div className="p-8 rounded-xl bg-emerald-50 border border-emerald-200 text-center space-y-2">
            <ShieldCheck className="w-8 h-8 text-emerald-600 mx-auto" />
            <div className="font-bold text-emerald-900">All marks verified!</div>
            <p className="text-xs text-emerald-700">
              Zero flagged entries remain. You can review all rows above or submit to Continuo below.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {visibleRecords.map((rec, idx) => {
              const isFocused = idx === Math.min(focusedIndex, visibleRecords.length - 1);
              return (
                <div
                  key={rec.id}
                  onClick={() => setFocusedIndex(idx)}
                  className={`p-3.5 rounded-xl border transition flex flex-col sm:flex-row sm:items-center justify-between gap-4 ${
                    isFocused
                      ? "border-brand-500 ring-2 ring-brand-100 bg-brand-50/30"
                      : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex items-center gap-4">
                    {rec.cell_image_url ? (
                      <img
                        src={withTokenUrl(rec.cell_image_url)}
                        alt={`Cell for ${rec.student_name || rec.roll_no}`}
                        className="w-24 h-14 object-contain rounded-lg border border-slate-300 bg-white shrink-0"
                      />
                    ) : (
                      <div className="w-24 h-14 rounded-lg border border-slate-200 bg-slate-100 flex items-center justify-center text-xs text-slate-400">
                        No crop
                      </div>
                    )}

                    <div className="space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                          Sl. #{rec.roll_no ?? "?"}
                        </span>
                        <span className="font-bold text-sm text-slate-900">
                          {rec.student_name || "Unmatched Student"}
                        </span>
                        <span className="text-xs font-mono text-slate-500">{rec.student_usn || "—"}</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                        <StatusBadge status={rec.status} />
                        <span>
                          Model: <strong>{rec.raw_prediction}</strong> ({Math.round(rec.confidence * 100)}%)
                        </span>
                        <span>· Source: {rec.source}</span>
                        {rec.flagged_reason && (
                          <span className="text-amber-700 font-medium">· Reason: {rec.flagged_reason}</span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      disabled={savingRecordId === rec.id}
                      onClick={(e) => {
                        e.stopPropagation();
                        handleMark(rec, "P");
                      }}
                      className={`flex-1 sm:flex-none px-4 py-2 rounded-xl font-bold text-xs transition border ${
                        rec.status === "P"
                          ? "bg-emerald-600 text-white border-emerald-600"
                          : "bg-white text-emerald-700 border-emerald-300 hover:bg-emerald-50"
                      }`}
                    >
                      Present (P)
                    </button>
                    <button
                      type="button"
                      disabled={savingRecordId === rec.id}
                      onClick={(e) => {
                        e.stopPropagation();
                        handleMark(rec, "AB");
                      }}
                      className={`flex-1 sm:flex-none px-4 py-2 rounded-xl font-bold text-xs transition border ${
                        rec.status === "AB"
                          ? "bg-rose-600 text-white border-rose-600"
                          : "bg-white text-rose-700 border-rose-300 hover:bg-rose-50"
                      }`}
                    >
                      Absent (AB)
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Final Review & Continuo Submit */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
        <h2 className="font-bold text-slate-900">Final Review & Continuo Upload / Export</h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase mb-1">
              Continuo Delivery Mode
            </label>
            <select
              value={uploaderMode}
              onChange={(e) => setUploaderMode(e.target.value as "file_export" | "http_api")}
              className="w-full px-3 py-2.5 rounded-xl border border-slate-300 text-sm bg-white"
            >
              <option value="file_export">Continuo File Export (Excel / CSV)</option>
              <option value="http_api">Continuo Direct HTTP API (Configured Portal)</option>
            </select>
          </div>

          {uploaderMode === "file_export" && (
            <div>
              <label className="block text-xs font-semibold text-slate-600 uppercase mb-1">
                Export File Format
              </label>
              <select
                value={exportFormat}
                onChange={(e) => setExportFormat(e.target.value as "xlsx" | "csv")}
                className="w-full px-3 py-2.5 rounded-xl border border-slate-300 text-sm bg-white"
              >
                <option value="xlsx">Excel Workbook (.xlsx)</option>
                <option value="csv">CSV (.csv)</option>
              </select>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="text-xs text-slate-500">
            {readyToSubmit
              ? `Ready to submit ${session.total_students} records (${session.present_count} Present, ${session.absent_count} Absent).`
              : `Resolve all ${session.flagged_count} flagged record(s) to enable Submit.`}
          </div>

          <button
            type="button"
            disabled={!readyToSubmit || submitting}
            onClick={() => handleSubmit(false)}
            className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white font-bold text-sm shadow-sm transition"
          >
            {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
            <span>{session.status === "submitted" ? "Re-Submit / Export" : "Submit Attendance"}</span>
          </button>
        </div>

        {(exportResult || session.export_message) && (
          <div
            className={`p-4 rounded-xl border flex flex-wrap items-center justify-between gap-3 text-sm ${
              exportResult?.success === false || session.status === "export_failed"
                ? "bg-rose-50 border-rose-200 text-rose-800"
                : "bg-emerald-50 border-emerald-200 text-emerald-900"
            }`}
          >
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-5 h-5 shrink-0" />
              <span>{exportResult?.message || session.export_message}</span>
            </div>
            {(exportResult?.download_url || session.export_file_path) && (
              <a
                href={withTokenUrl(exportResult?.download_url || `/api/export/sessions/${session.id}/download`)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold"
              >
                <Download className="w-4 h-4" />
                <span>Download Export</span>
              </a>
            )}
          </div>
        )}
      </div>

      <SheetOverlayModal
        open={overlayOpen}
        onClose={() => setOverlayOpen(false)}
        images={session.uploaded_images}
        records={session.records}
        onSelectRecord={(recId) => {
          setShowAllRows(true);
          const idx = session.records.findIndex((r) => r.id === recId);
          if (idx >= 0) setFocusedIndex(idx);
        }}
      />
    </div>
  );
}
