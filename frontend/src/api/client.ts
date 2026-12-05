export interface User {
  id: number;
  email: string;
  full_name: string;
  role: "faculty" | "admin";
  department_id: number | null;
  is_active: boolean;
}

export interface ClassSection {
  id: number;
  department_id: number;
  name: string;
  semester: number;
  academic_year: string;
  faculty_id: number | null;
  student_count: number;
}

export interface Subject {
  id: number;
  department_id: number;
  class_id: number;
  faculty_id: number;
  code: string;
  name: string;
  class_name: string | null;
}

export interface Student {
  id: number;
  usn: string;
  name: string;
  department_id: number;
  roll_no: number | null;
}

export interface UploadedImageInfo {
  id: number;
  page_number: number;
  original_filename: string;
  image_url: string | null;
  processed_url: string | null;
  quality_score: number;
  blur_score: number;
  brightness_score: number;
  skew_angle: number;
  quality_status: "ok" | "warning" | "rejected";
  quality_message: string | null;
  rows_detected: number;
}

export interface RecordBBox {
  page: number;
  image_id: number;
  x: number;
  y: number;
  w: number;
  h: number;
  img_w: number;
  img_h: number;
}

export interface AttendanceRecord {
  id: number;
  session_id: number;
  student_id: number | null;
  roll_no: number | null;
  student_usn: string | null;
  student_name: string | null;
  sl_no_detected: number | null;
  usn_detected: string | null;
  name_detected: string | null;
  match_score: number;
  match_method: string;
  match_mismatch: boolean;
  raw_prediction: string;
  status: "P" | "AB" | "FLAGGED";
  source: "auto" | "verified" | "manual";
  confidence: number;
  flagged_reason: string | null;
  cell_image_url: string | null;
  bbox: RecordBBox | null;
  verified_at: string | null;
}

export interface SessionSummary {
  id: number;
  class_id: number;
  class_name: string | null;
  subject_id: number;
  subject_code: string | null;
  subject_name: string | null;
  faculty_id: number;
  session_date: string;
  status: string;
  confidence_threshold: number;
  total_students: number;
  present_count: number;
  absent_count: number;
  auto_read_count: number;
  verified_count: number;
  flagged_count: number;
  continuo_mode: string;
  export_file_path: string | null;
  export_message: string | null;
  submitted_at: string | null;
  created_at: string;
}

export interface SessionDetail extends SessionSummary {
  uploaded_images: UploadedImageInfo[];
  records: AttendanceRecord[];
}

export interface ExportResponse {
  session_id: number;
  success: boolean;
  mode: string;
  message: string;
  download_url: string | null;
  filename: string | null;
}

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

const API_BASE = import.meta.env.VITE_API_BASE || "";
const TOKEN_KEY = "scanattend_jwt";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export function withTokenUrl(url: string | null | undefined): string {
  if (!url) return "";
  const token = getStoredToken();
  const sep = url.includes("?") ? "&" : "?";
  return `${API_BASE}${url}${token ? `${sep}token=${encodeURIComponent(token)}` : ""}`;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!resp.ok) {
    let payload: unknown = null;
    try {
      payload = await resp.json();
    } catch {
      payload = await resp.text();
    }
    const detail = (payload as { detail?: unknown })?.detail ?? payload;
    const msg =
      typeof detail === "string"
        ? detail
        : typeof detail === "object" && detail && "message" in detail
          ? String((detail as { message: unknown }).message)
          : `Request failed (${resp.status})`;
    throw new ApiError(resp.status, msg, detail);
  }

  return (await resp.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<User>("/api/auth/me"),
  getClasses: () => request<ClassSection[]>("/api/academic/classes"),
  getSubjects: (classId?: number) =>
    request<Subject[]>(`/api/academic/subjects${classId ? `?class_id=${classId}` : ""}`),
  getClassRoster: (classId: number) => request<Student[]>(`/api/roster/classes/${classId}/students`),
  importRosterCsv: (classId: number, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{
      class_id: number;
      imported_count: number;
      created_students: number;
      updated_students: number;
      errors: string[];
    }>(`/api/roster/classes/{class_id}/import-csv`.replace("{class_id}", String(classId)), {
      method: "POST",
      body: fd,
    });
  },
  listSessions: () => request<SessionSummary[]>("/api/sessions"),
  getSession: (sessionId: number) => request<SessionDetail>(`/api/sessions/${sessionId}`),
  createSession: (payload: {
    class_id: number;
    subject_id: number;
    session_date: string;
    confidence_threshold: number;
    allow_overwrite?: boolean;
  }) =>
    request<SessionSummary>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  scanSession: (sessionId: number, files: File[], markColIndex = -1) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("mark_col_index", String(markColIndex));
    return request<SessionDetail>(`/api/sessions/${sessionId}/scan`, {
      method: "POST",
      body: fd,
    });
  },
  verifyRecord: (sessionId: number, recordId: number, status: "P" | "AB") =>
    request<AttendanceRecord>(`/api/sessions/${sessionId}/records/${recordId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  submitSession: (
    sessionId: number,
    payload: {
      uploader_mode: "file_export" | "http_api";
      export_format: "xlsx" | "csv";
      allow_overwrite?: boolean;
    }
  ) =>
    request<ExportResponse>(`/api/export/sessions/${sessionId}/submit`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  reexportSession: (sessionId: number, exportFormat: "xlsx" | "csv") =>
    request<ExportResponse>(
      `/api/export/sessions/${sessionId}/re-export?export_format=${exportFormat}`,
      { method: "POST" }
    ),
  runRetentionCleanup: () =>
    request<{ deleted_images: number }>("/api/admin/retention-cleanup", { method: "POST" }),
  exportFeedbackCrops: () =>
    request<{ output_dir: string; exported_counts: Record<string, number> }>(
      "/api/admin/export-feedback-crops",
      { method: "POST" }
    ),
};
