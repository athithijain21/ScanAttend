"""Continuo upload/export adapter interface and implementations."""

from __future__ import annotations

import csv
import io
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from app.config import get_settings


@dataclass
class ContinuoExportRow:
    sl_no: int
    usn: str
    student_name: str
    subject_code: str
    session_date: str
    status: str  # P | AB
    source: str  # auto | verified | manual
    confidence: float


@dataclass
class UploadResult:
    success: bool
    mode: str
    message: str
    file_path: Path | None = None
    filename: str | None = None
    remote_reference: str | None = None


class ContinuoUploader(ABC):
    """Abstract adapter interface for pushing/exporting attendance to Continuo."""

    @abstractmethod
    def upload(
        self,
        *,
        session_id: int,
        class_name: str,
        subject_code: str,
        session_date: str,
        rows: list[ContinuoExportRow],
        export_format: str = "xlsx",
    ) -> UploadResult:
        """Export or upload attendance records in Continuo format."""


def _map_row(row: ContinuoExportRow, fmt_cfg: dict[str, Any]) -> dict[str, Any]:
    mapped_status = (
        fmt_cfg.get("present_value", "P") if row.status == "P" else fmt_cfg.get("absent_value", "AB")
    )
    raw = {
        "sl_no": row.sl_no,
        "usn": row.usn,
        "student_name": row.student_name,
        "subject_code": row.subject_code,
        "session_date": row.session_date,
        "status": mapped_status,
        "source": row.source,
        "confidence": round(row.confidence, 4),
    }
    columns = fmt_cfg.get("columns", [])
    return {col["header"]: raw.get(col["source"], "") for col in columns}


class FileExportUploader(ContinuoUploader):
    """Default ContinuoUploader generating styled Excel (.xlsx) or CSV files."""

    def __init__(self, export_dir: Path | None = None, format_config: dict[str, Any] | None = None) -> None:
        settings = get_settings()
        self.export_dir = export_dir or settings.CONTINUO_EXPORT_DIR
        self.format_config = format_config or settings.CONTINUO_FORMAT_CONFIG
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def upload(
        self,
        *,
        session_id: int,
        class_name: str,
        subject_code: str,
        session_date: str,
        rows: list[ContinuoExportRow],
        export_format: str = "xlsx",
    ) -> UploadResult:
        safe_subj = "".join(ch if ch.isalnum() else "_" for ch in subject_code)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        ext = "csv" if export_format.lower() == "csv" else "xlsx"
        filename = f"continuo_{safe_subj}_{session_date}_s{session_id}_{timestamp}.{ext}"
        dest = self.export_dir / filename

        mapped_rows = [_map_row(r, self.format_config) for r in rows]
        headers = [col["header"] for col in self.format_config.get("columns", [])]

        if ext == "csv":
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=headers)
            writer.writeheader()
            for item in mapped_rows:
                writer.writerow(item)
            dest.write_text(buf.getvalue(), encoding="utf-8")
        else:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = self.format_config.get("sheet_name", "Continuo_Attendance")[:31]

            # Metadata banner rows
            ws.append(["Continuo Attendance Export", f"Class: {class_name}", f"Subject: {subject_code}", f"Date: {session_date}"])
            ws.append([])
            ws.append(headers)

            header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
            header_font = Font(color="FFFFFF", bold=True)
            for col_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=3, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center")

            for item in mapped_rows:
                ws.append([item.get(h, "") for h in headers])

            for col_cells in ws.columns:
                max_len = max((len(str(c.value or "")) for c in col_cells), default=10)
                col_letter = openpyxl.utils.get_column_letter(col_cells[0].column)
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 40)

            wb.save(dest)

        return UploadResult(
            success=True,
            mode="file_export",
            message=f"Exported {len(rows)} attendance records in Continuo {ext.upper()} format.",
            file_path=dest,
            filename=filename,
        )


class HttpApiUploader(ContinuoUploader):
    """
    Configurable HTTP API adapter for direct Continuo portal integration.
    Uses base URL, bearer token, and configurable payload mapping; falls back cleanly
    with a descriptive status message if the portal endpoint is unreachable/unconfigured.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_token: str | None = None,
        format_config: dict[str, Any] | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.CONTINUO_API_BASE_URL).rstrip("/")
        self.api_token = api_token if api_token is not None else settings.CONTINUO_API_TOKEN
        self.format_config = format_config or settings.CONTINUO_FORMAT_CONFIG

    def upload(
        self,
        *,
        session_id: int,
        class_name: str,
        subject_code: str,
        session_date: str,
        rows: list[ContinuoExportRow],
        export_format: str = "xlsx",
    ) -> UploadResult:
        _ = export_format
        if not self.api_token:
            return UploadResult(
                success=False,
                mode="http_api",
                message=(
                    "Continuo HTTP API token is not configured (set CONTINUO_API_TOKEN). "
                    "Use File Export (Excel/CSV) or configure portal credentials."
                ),
            )

        payload = {
            "session_id": session_id,
            "class_name": class_name,
            "subject_code": subject_code,
            "session_date": session_date,
            "records": [_map_row(r, self.format_config) for r in rows],
        }
        url = f"{self.base_url}/attendance/bulk"
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(url, content=json.dumps(payload), headers=headers)
            if 200 <= resp.status_code < 300:
                return UploadResult(
                    success=True,
                    mode="http_api",
                    message=f"Uploaded {len(rows)} records to Continuo API ({resp.status_code}).",
                    remote_reference=resp.text[:200],
                )
            return UploadResult(
                success=False,
                mode="http_api",
                message=f"Continuo API rejected upload with HTTP {resp.status_code}: {resp.text[:200]}",
            )
        except httpx.HTTPError as exc:
            return UploadResult(
                success=False,
                mode="http_api",
                message=f"Continuo API connection failed: {exc}",
            )


def get_uploader(mode: str | None = None) -> ContinuoUploader:
    """Factory returning the requested ContinuoUploader adapter."""
    selected = (mode or get_settings().CONTINUO_UPLOADER_MODE).lower()
    if selected == "http_api":
        return HttpApiUploader()
    return FileExportUploader()
