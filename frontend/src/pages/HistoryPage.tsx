import React, { useEffect, useState } from "react";
import { Download, ExternalLink, FileSpreadsheet, Loader2 } from "lucide-react";
import { Link } from "react-router-dom";
import { api, SessionSummary, withTokenUrl } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";

export function HistoryPage() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = () => {
    api
      .listSessions()
      .then(setSessions)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load history"))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const handleReexport = async (sessionId: number, fmt: "xlsx" | "csv") => {
    setBusyId(sessionId);
    try {
      const res = await api.reexportSession(sessionId, fmt);
      if (res.download_url) {
        window.open(withTokenUrl(res.download_url), "_blank", "noopener");
      }
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-export failed");
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return (
      <div className="py-16 flex justify-center text-slate-500">
        <Loader2 className="w-6 h-6 animate-spin" />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Attendance Upload History</h1>
        <p className="text-sm text-slate-500">Review past scans, inspect verification records, or re-export Continuo files.</p>
      </div>

      {error && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-sm">{error}</div>}

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        {sessions.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No attendance sessions recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Class & Subject</th>
                  <th className="px-4 py-3">Summary</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {sessions.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-medium text-slate-900 whitespace-nowrap">{s.session_date}</td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">
                        {s.subject_code} — {s.subject_name}
                      </div>
                      <div className="text-xs text-slate-500">{s.class_name}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <span className="text-emerald-700 font-semibold">{s.present_count} P</span> /{" "}
                      <span className="text-rose-700 font-semibold">{s.absent_count} AB</span>
                      <div className="text-[11px] text-slate-400">
                        Auto: {s.auto_read_count} · Verified: {s.verified_count}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={s.status} />
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap space-x-2">
                      <Link
                        to={`/sessions/${s.id}`}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                        Open
                      </Link>
                      {s.flagged_count === 0 && s.total_students > 0 && (
                        <>
                          <button
                            type="button"
                            disabled={busyId === s.id}
                            onClick={() => handleReexport(s.id, "xlsx")}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                          >
                            <FileSpreadsheet className="w-3.5 h-3.5" />
                            XLSX
                          </button>
                          <button
                            type="button"
                            disabled={busyId === s.id}
                            onClick={() => handleReexport(s.id, "csv")}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-700 hover:bg-slate-800 text-white text-xs font-semibold"
                          >
                            <Download className="w-3.5 h-3.5" />
                            CSV
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
