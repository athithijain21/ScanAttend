import React, { useState } from "react";
import { X } from "lucide-react";
import { AttendanceRecord, UploadedImageInfo, withTokenUrl } from "../api/client";

interface SheetOverlayModalProps {
  open: boolean;
  onClose: () => void;
  images: UploadedImageInfo[];
  records: AttendanceRecord[];
  onSelectRecord?: (recordId: number) => void;
}

export function SheetOverlayModal({
  open,
  onClose,
  images,
  records,
  onSelectRecord,
}: SheetOverlayModalProps) {
  const [activePage, setActivePage] = useState<number>(images[0]?.page_number || 1);

  if (!open) return null;

  const activeImg = images.find((i) => i.page_number === activePage) || images[0];
  const pageRecords = records.filter((r) => r.bbox?.page === activeImg?.page_number);

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-5xl w-full max-h-[92vh] flex flex-col overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between gap-3">
          <div>
            <h3 className="font-bold text-slate-900">Full Sheet Bounding Box Overlay</h3>
            <p className="text-xs text-slate-500">
              Green = Clear / Verified | Amber = Flagged (click any box to inspect)
            </p>
          </div>
          <div className="flex items-center gap-2">
            {images.map((img) => (
              <button
                key={img.id}
                type="button"
                onClick={() => setActivePage(img.page_number)}
                className={`px-3 py-1 rounded-lg text-xs font-semibold ${
                  activeImg?.id === img.id
                    ? "bg-brand-600 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                Page {img.page_number}
              </button>
            ))}
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
              aria-label="Close overlay"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-auto p-4 bg-slate-100 flex justify-center">
          {activeImg?.processed_url ? (
            <div className="relative inline-block max-w-full">
              <img
                src={withTokenUrl(activeImg.processed_url)}
                alt={`Processed Page ${activeImg.page_number}`}
                className="max-w-full h-auto rounded-lg shadow"
              />
              {pageRecords.map((rec) => {
                if (!rec.bbox) return null;
                const { x, y, w, h, img_w, img_h } = rec.bbox;
                const isFlagged = rec.status === "FLAGGED";
                const borderColor = isFlagged
                  ? "border-amber-500 bg-amber-400/20"
                  : rec.status === "AB"
                    ? "border-rose-500 bg-rose-400/15"
                    : "border-emerald-500 bg-emerald-400/15";
                return (
                  <button
                    key={rec.id}
                    type="button"
                    title={`#${rec.roll_no} ${rec.student_name || ""} — ${rec.status} (${Math.round(rec.confidence * 100)}%)`}
                    onClick={() => {
                      onSelectRecord?.(rec.id);
                      onClose();
                    }}
                    style={{
                      left: `${(x / img_w) * 100}%`,
                      top: `${(y / img_h) * 100}%`,
                      width: `${(w / img_w) * 100}%`,
                      height: `${(h / img_h) * 100}%`,
                    }}
                    className={`absolute border-2 ${borderColor} hover:ring-2 hover:ring-brand-600 transition`}
                  />
                );
              })}
            </div>
          ) : (
            <div className="text-sm text-slate-500 py-12">Sheet image expired or unavailable.</div>
          )}
        </div>
      </div>
    </div>
  );
}
