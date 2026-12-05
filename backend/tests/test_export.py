"""Tests for ContinuoUploader adapters (FileExportUploader and HttpApiUploader)."""

from __future__ import annotations

from app.services.continuo import ContinuoExportRow, FileExportUploader, HttpApiUploader


def test_file_export_uploader_xlsx_and_csv(tmp_path):
    rows = [
        ContinuoExportRow(1, "4SO24CB001", "Aarav Sharma", "24CB401", "2026-12-05", "P", "auto", 0.97),
        ContinuoExportRow(2, "4SO24CB002", "Diya Nair", "24CB401", "2026-12-05", "AB", "verified", 0.65),
    ]
    uploader = FileExportUploader(export_dir=tmp_path)

    res_xlsx = uploader.upload(
        session_id=10,
        class_name="4th Sem CSBS - A",
        subject_code="24CB401",
        session_date="2026-12-05",
        rows=rows,
        export_format="xlsx",
    )
    assert res_xlsx.success is True
    assert res_xlsx.file_path is not None and res_xlsx.file_path.exists()

    res_csv = uploader.upload(
        session_id=10,
        class_name="4th Sem CSBS - A",
        subject_code="24CB401",
        session_date="2026-12-05",
        rows=rows,
        export_format="csv",
    )
    assert res_csv.success is True
    assert res_csv.file_path is not None and res_csv.file_path.exists()
    text = res_csv.file_path.read_text(encoding="utf-8")
    assert "4SO24CB001" in text and "AB" in text


def test_http_api_uploader_reports_unconfigured_cleanly():
    rows = [
        ContinuoExportRow(1, "4SO24CB001", "Aarav Sharma", "24CB401", "2026-12-05", "P", "auto", 0.97),
    ]
    uploader = HttpApiUploader(base_url="https://continuo.example.edu/api", api_token="")
    res = uploader.upload(
        session_id=10,
        class_name="4th Sem CSBS - A",
        subject_code="24CB401",
        session_date="2026-12-05",
        rows=rows,
    )
    assert res.success is False
    assert "token is not configured" in res.message.lower()
