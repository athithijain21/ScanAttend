import React, { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, Loader2, ScanLine, Sparkles } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError, ClassSection, SessionSummary, Subject } from "../api/client";
import { CameraCapture } from "../components/CameraCapture";
import { StatusBadge } from "../components/StatusBadge";

export function DashboardPage() {
  const navigate = useNavigate();

  const [classes, setClasses] = useState<ClassSection[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [recentSessions, setRecentSessions] = useState<SessionSummary[]>([]);

  const [classId, setClassId] = useState<number | "">("");
  const [subjectId, setSubjectId] = useState<number | "">("");
  const [sessionDate, setSessionDate] = useState<string>(new Date().toISOString().slice(0, 10));
  const [threshold, setThreshold] = useState<number>(0.85);
  const [files, setFiles] = useState<File[]>([]);

  const [loadingInit, setLoadingInit] = useState(true);
  const [scanningStage, setScanningStage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [duplicateConflict, setDuplicateConflict] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.getClasses(), api.getSubjects(), api.listSessions()])
      .then(([clsList, subjList, sessList]) => {
        setClasses(clsList);
        setSubjects(subjList);
        setRecentSessions(sessList.slice(0, 5));
        if (clsList.length > 0) {
          setClassId(clsList[0].id);
          const firstSubj = subjList.find((s) => s.class_id === clsList[0].id);
          if (firstSubj) setSubjectId(firstSubj.id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load classes"))
      .finally(() => setLoadingInit(false));
  }, []);

  const filteredSubjects = subjects.filter((s) => s.class_id === Number(classId));

  const handleClassChange = (newClassId: number) => {
    setClassId(newClassId);
    const matching = subjects.filter((s) => s.class_id === newClassId);
    setSubjectId(matching[0]?.id ?? "");
  };

  const runScanPipeline = async (allowOverwrite = false) => {
    if (!classId || !subjectId) {
      setError("Please select a class/section and subject.");
      return;
    }
    if (files.length === 0) {
      setError("Please capture or upload at least one attendance sheet image.");
      return;
    }

    setError(null);
    setDuplicateConflict(null);
    try {
      setScanningStage("Creating attendance session...");
      const session = await api.createSession({
        class_id: Number(classId),
        subject_id: Number(subjectId),
        session_date: sessionDate,
        confidence_threshold: threshold,
        allow_overwrite: allowOverwrite,
      });

      setScanningStage(`Preprocessing ${files.length} sheet page(s) & classifying marks...`);
      await api.scanSession(session.id, files);

      navigate(`/sessions/${session.id}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setDuplicateConflict(err.message);
      } else {
        setError(err instanceof Error ? err.message : "Scan failed");
      }
    } finally {
      setScanningStage(null);
    }
  };

  if (loadingInit) {
    return (
      <div className="py-16 flex flex-col items-center gap-3 text-slate-500">
        <Loader2 className="w-7 h-7 animate-spin text-brand-600" />
        <p className="text-sm">Loading faculty workspace...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">New Attendance Scan</h1>
          <p className="text-sm text-slate-500">
            Select your class, subject, and date, then photograph or upload filled attendance sheets.
          </p>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 sm:p-6 space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <label htmlFor="class-select" className="block text-xs font-semibold text-slate-600 uppercase mb-1">
              Class / Section
            </label>
            <select
              id="class-select"
              value={classId}
              onChange={(e) => handleClassChange(Number(e.target.value))}
              className="w-full px-3 py-2.5 rounded-xl border border-slate-300 text-sm bg-white focus:ring-2 focus:ring-brand-500 outline-none"
            >
              {classes.length === 0 && <option value="">No assigned classes</option>}
              {classes.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.student_count} students)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="subject-select" className="block text-xs font-semibold text-slate-600 uppercase mb-1">
              Subject
            </label>
            <select
              id="subject-select"
              value={subjectId}
              onChange={(e) => setSubjectId(Number(e.target.value))}
              className="w-full px-3 py-2.5 rounded-xl border border-slate-300 text-sm bg-white focus:ring-2 focus:ring-brand-500 outline-none"
            >
              {filteredSubjects.length === 0 && <option value="">No subjects</option>}
              {filteredSubjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="date-input" className="block text-xs font-semibold text-slate-600 uppercase mb-1">
              Session Date
            </label>
            <input
              id="date-input"
              type="date"
              value={sessionDate}
              onChange={(e) => setSessionDate(e.target.value)}
              className="w-full px-3 py-2.5 rounded-xl border border-slate-300 text-sm bg-white focus:ring-2 focus:ring-brand-500 outline-none"
            />
          </div>

          <div>
            <label htmlFor="threshold-input" className="block text-xs font-semibold text-slate-600 uppercase mb-1">
              Auto-Accept Threshold ({Math.round(threshold * 100)}%)
            </label>
            <input
              id="threshold-input"
              type="range"
              min={0.65}
              max={0.95}
              step={0.05}
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
              className="w-full mt-2 accent-brand-600"
            />
          </div>
        </div>

        <CameraCapture files={files} onChange={setFiles} />

        {error && (
          <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-3 text-rose-800 text-sm" role="alert">
            <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Action Required</div>
              <div>{error}</div>
            </div>
          </div>
        )}

        {duplicateConflict && (
          <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 space-y-3 text-amber-900 text-sm">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="w-5 h-5 shrink-0 text-amber-600 mt-0.5" />
              <div>
                <div className="font-bold">Duplicate Submission Detected</div>
                <p>{duplicateConflict}</p>
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => runScanPipeline(true)}
                className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-semibold text-xs"
              >
                Overwrite & Proceed (Logged)
              </button>
              <button
                type="button"
                onClick={() => setDuplicateConflict(null)}
                className="px-4 py-2 rounded-lg bg-white border border-amber-300 text-amber-900 font-semibold text-xs"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {scanningStage ? (
          <div className="p-5 rounded-xl bg-brand-50 border border-brand-200 flex items-center gap-3">
            <Loader2 className="w-6 h-6 animate-spin text-brand-600 shrink-0" />
            <div>
              <div className="font-semibold text-brand-900 text-sm">{scanningStage}</div>
              <div className="text-xs text-brand-700">
                Running deskew, shadow removal, table grid detection, CNN inference, and roster matching...
              </div>
            </div>
          </div>
        ) : (
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pt-2">
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Sparkles className="w-4 h-4 text-brand-500" />
              <span>Nothing is uploaded to Continuo until you review and press Submit.</span>
            </div>
            <button
              type="button"
              onClick={() => runScanPipeline(false)}
              disabled={files.length === 0 || !classId || !subjectId}
              className="inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-bold text-sm shadow-sm transition"
            >
              <ScanLine className="w-4 h-4" />
              <span>Scan & Recognize Marks</span>
            </button>
          </div>
        )}
      </div>

      {/* Recent sessions */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-bold text-slate-900">Recent Sessions</h2>
          <Link to="/history" className="text-xs font-semibold text-brand-600 hover:underline flex items-center gap-1">
            View All <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {recentSessions.length === 0 ? (
          <p className="text-sm text-slate-500 py-4">No scan sessions yet. Upload your first sheet above!</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {recentSessions.map((s) => (
              <Link
                key={s.id}
                to={`/sessions/${s.id}`}
                className="py-3 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-50 px-2 -mx-2 rounded-lg transition"
              >
                <div>
                  <div className="font-semibold text-sm text-slate-900">
                    {s.subject_code} — {s.subject_name}
                  </div>
                  <div className="text-xs text-slate-500">
                    {s.class_name} · {s.session_date} · {s.present_count} P / {s.absent_count} AB
                    {s.flagged_count > 0 ? ` · ${s.flagged_count} flagged` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={s.status} />
                  {s.status === "submitted" && <CheckCircle2 className="w-4 h-4 text-emerald-600" />}
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
