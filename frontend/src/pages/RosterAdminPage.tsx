import React, { useEffect, useState } from "react";
import { Loader2, Trash2, Upload } from "lucide-react";
import { api, ClassSection, Student } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function RosterAdminPage() {
  const { user } = useAuth();
  const [classes, setClasses] = useState<ClassSection[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<number | "">("");
  const [students, setStudents] = useState<Student[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getClasses()
      .then((list) => {
        setClasses(list);
        if (list.length > 0) setSelectedClassId(list[0].id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load classes"))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedClassId) return;
    api
      .getClassRoster(Number(selectedClassId))
      .then(setStudents)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load roster"));
  }, [selectedClassId]);

  const handleCsvUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !selectedClassId) return;
    setError(null);
    setMessage(null);
    try {
      const res = await api.importRosterCsv(Number(selectedClassId), file);
      setMessage(
        `Imported ${res.imported_count} students (${res.created_students} created, ${res.updated_students} updated).` +
          (res.errors.length ? ` Warnings: ${res.errors.join("; ")}` : "")
      );
      const updated = await api.getClassRoster(Number(selectedClassId));
      setStudents(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed");
    } finally {
      e.target.value = "";
    }
  };

  const handleRetentionCleanup = async () => {
    setError(null);
    setMessage(null);
    try {
      const res = await api.runRetentionCleanup();
      setMessage(`Retention cleanup completed: ${res.deleted_images} expired image(s) purged.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cleanup failed");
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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Class Rosters</h1>
          <p className="text-sm text-slate-500">
            View enrolled students per section. Admins can import CSV rosters and run image retention cleanup.
          </p>
        </div>

        {user?.role === "admin" && (
          <div className="flex flex-wrap gap-2">
            <label className="cursor-pointer inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold">
              <Upload className="w-4 h-4" />
              <span>Import CSV Roster</span>
              <input type="file" accept=".csv,text/csv" className="hidden" onChange={handleCsvUpload} />
            </label>
            <button
              type="button"
              onClick={handleRetentionCleanup}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold"
            >
              <Trash2 className="w-4 h-4" />
              <span>Run Retention Cleanup</span>
            </button>
          </div>
        )}
      </div>

      {message && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm">
          {message}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-sm">{error}</div>
      )}

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
        <div className="max-w-sm">
          <label className="block text-xs font-semibold text-slate-500 uppercase mb-1">Select Class / Section</label>
          <select
            value={selectedClassId}
            onChange={(e) => setSelectedClassId(Number(e.target.value))}
            className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm bg-white"
          >
            {classes.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Sl. No.</th>
                <th className="px-4 py-2.5">USN</th>
                <th className="px-4 py-2.5">Student Name</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {students.map((st) => (
                <tr key={st.id}>
                  <td className="px-4 py-2.5 font-semibold text-slate-700">{st.roll_no}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-600">{st.usn}</td>
                  <td className="px-4 py-2.5 text-slate-900">{st.name}</td>
                </tr>
              ))}
              {students.length === 0 && (
                <tr>
                  <td colSpan={3} className="px-4 py-6 text-center text-slate-500">
                    No students enrolled in this class yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
