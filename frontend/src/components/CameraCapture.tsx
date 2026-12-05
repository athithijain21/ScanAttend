import React, { useEffect, useRef, useState } from "react";
import { Camera, FileImage, Trash2, Upload, Video, X } from "lucide-react";

interface CameraCaptureProps {
  files: File[];
  onChange: (files: File[]) => void;
}

export function CameraCapture({ files, onChange }: CameraCaptureProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const cameraInputRef = useRef<HTMLInputElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [previews, setPreviews] = useState<string[]>([]);

  useEffect(() => {
    const urls = files.map((f) => URL.createObjectURL(f));
    setPreviews(urls);
    return () => {
      urls.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [files]);

  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, []);

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraOpen(false);
  };

  const openLiveCamera = async () => {
    setCameraError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Live camera API unavailable in this browser. Use Take Photo or Upload Files.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      });
      streamRef.current = stream;
      setCameraOpen(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
        }
      }, 50);
    } catch {
      setCameraError("Could not access camera permission. Use Upload Files instead.");
    }
  };

  const snapPhoto = () => {
    const video = videoRef.current;
    if (!video) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 960;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob) return;
        const pageNum = files.length + 1;
        const captured = new File([blob], `camera_page_${pageNum}.jpg`, { type: "image/jpeg" });
        onChange([...files, captured]);
      },
      "image/jpeg",
      0.92
    );
  };

  const appendFiles = (list: FileList | null) => {
    if (!list || list.length === 0) return;
    onChange([...files, ...Array.from(list)]);
  };

  const removeAt = (idx: number) => {
    onChange(files.filter((_, i) => i !== idx));
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {/* Native phone camera capture */}
        <button
          type="button"
          onClick={() => cameraInputRef.current?.click()}
          className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-brand-600 text-white font-semibold hover:bg-brand-700 transition shadow-sm"
        >
          <Camera className="w-5 h-5" />
          <span>Take Photo</span>
        </button>
        <input
          ref={cameraInputRef}
          type="file"
          accept="image/*"
          capture="environment"
          className="hidden"
          onChange={(e) => {
            appendFiles(e.target.files);
            e.target.value = "";
          }}
        />

        {/* Live WebRTC viewfinder */}
        <button
          type="button"
          onClick={cameraOpen ? stopCamera : openLiveCamera}
          className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-slate-800 text-white font-semibold hover:bg-slate-900 transition shadow-sm"
        >
          <Video className="w-5 h-5" />
          <span>{cameraOpen ? "Close Viewfinder" : "Live Camera"}</span>
        </button>

        {/* Multi-page file upload */}
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl border-2 border-dashed border-slate-300 bg-white text-slate-700 font-semibold hover:border-brand-500 hover:text-brand-700 transition"
        >
          <Upload className="w-5 h-5" />
          <span>Upload Sheet(s)</span>
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          multiple
          className="hidden"
          data-testid="sheet-file-input"
          onChange={(e) => {
            appendFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {cameraError && (
        <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-sm">
          {cameraError}
        </div>
      )}

      {cameraOpen && (
        <div className="relative rounded-2xl overflow-hidden bg-black border border-slate-300">
          <video ref={videoRef} autoPlay playsInline muted className="w-full max-h-96 object-contain" />
          <div className="p-3 bg-slate-900/90 flex items-center justify-between">
            <span className="text-xs text-slate-200">Align the entire printed attendance table inside the frame.</span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={snapPhoto}
                className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-white text-sm font-semibold"
              >
                Capture Page ({files.length + 1})
              </button>
              <button
                type="button"
                onClick={stopCamera}
                className="p-2 rounded-lg bg-slate-700 text-white hover:bg-slate-600"
                aria-label="Close camera"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      )}

      {files.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500 uppercase tracking-wider">
            <span>Selected Sheet Pages ({files.length})</span>
            <button type="button" onClick={() => onChange([])} className="text-rose-600 hover:underline">
              Clear All
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {files.map((f, idx) => (
              <div
                key={`${f.name}-${idx}`}
                className="relative group rounded-xl border border-slate-200 bg-white p-2 shadow-sm"
              >
                <div className="aspect-[3/4] rounded-lg overflow-hidden bg-slate-100 flex items-center justify-center">
                  {previews[idx] ? (
                    <img src={previews[idx]} alt={`Page ${idx + 1}`} className="w-full h-full object-cover" />
                  ) : (
                    <FileImage className="w-8 h-8 text-slate-400" />
                  )}
                </div>
                <div className="mt-1.5 flex items-center justify-between gap-1">
                  <span className="text-xs font-medium text-slate-700 truncate">
                    Page {idx + 1}: {f.name}
                  </span>
                  <button
                    type="button"
                    onClick={() => removeAt(idx)}
                    className="p-1 text-slate-400 hover:text-rose-600"
                    aria-label={`Remove page ${idx + 1}`}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
