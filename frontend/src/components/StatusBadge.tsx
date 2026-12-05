import React from "react";

const STYLES: Record<string, string> = {
  submitted: "bg-emerald-100 text-emerald-800 border-emerald-200",
  ready: "bg-blue-100 text-blue-800 border-blue-200",
  needs_verification: "bg-amber-100 text-amber-800 border-amber-200",
  draft: "bg-slate-100 text-slate-700 border-slate-200",
  export_failed: "bg-rose-100 text-rose-800 border-rose-200",
  superseded: "bg-slate-100 text-slate-500 border-slate-200 line-through",
  P: "bg-emerald-100 text-emerald-800 border-emerald-200",
  AB: "bg-rose-100 text-rose-800 border-rose-200",
  FLAGGED: "bg-amber-100 text-amber-800 border-amber-200",
};

const LABELS: Record<string, string> = {
  submitted: "Submitted",
  ready: "Ready to Submit",
  needs_verification: "Needs Verification",
  draft: "Draft",
  export_failed: "Export Failed",
  superseded: "Superseded",
  P: "Present (P)",
  AB: "Absent (AB)",
  FLAGGED: "Flagged",
};

export function StatusBadge({ status }: { status: string }) {
  const cls = STYLES[status] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}>
      {LABELS[status] || status}
    </span>
  );
}
