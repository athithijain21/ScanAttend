import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ScanSessionPage } from "../pages/ScanSessionPage";
import { api } from "../api/client";

describe("ScanAttend Frontend Smoke Tests", () => {
  it("renders login screen and fills demo faculty credentials", () => {
    localStorage.clear();
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <App />
      </MemoryRouter>
    );

    expect(screen.getByText("ScanAttend")).toBeInTheDocument();
    const demoBtn = screen.getByText("Faculty Demo");
    fireEvent.click(demoBtn);

    const emailInput = screen.getByLabelText("Faculty / Admin Email") as HTMLInputElement;
    expect(emailInput.value).toBe("faculty@scanattend.edu");
  });

  it("displays flagged verification queue, blocks premature submit, and updates on verify", async () => {
    const flaggedSession = {
      id: 1,
      class_id: 1,
      class_name: "4th Sem CSBS - A",
      subject_id: 1,
      subject_code: "24CB401",
      subject_name: "Software Engineering",
      faculty_id: 2,
      session_date: "2026-12-05",
      status: "needs_verification",
      confidence_threshold: 0.85,
      total_students: 2,
      present_count: 1,
      absent_count: 0,
      auto_read_count: 1,
      verified_count: 0,
      flagged_count: 1,
      continuo_mode: "file_export",
      export_file_path: null,
      export_message: null,
      submitted_at: null,
      created_at: "2026-12-05T10:00:00Z",
      uploaded_images: [],
      records: [
        {
          id: 101,
          session_id: 1,
          student_id: 1,
          roll_no: 1,
          student_usn: "4SO24CB001",
          student_name: "Aarav Sharma",
          sl_no_detected: 1,
          usn_detected: "4SO24CB001",
          name_detected: "Aarav Sharma",
          match_score: 1,
          match_method: "sl_no",
          match_mismatch: false,
          raw_prediction: "P",
          status: "P" as const,
          source: "auto" as const,
          confidence: 0.98,
          flagged_reason: null,
          cell_image_url: null,
          bbox: null,
          verified_at: null,
        },
        {
          id: 102,
          session_id: 1,
          student_id: 2,
          roll_no: 2,
          student_usn: "4SO24CB002",
          student_name: "Diya Nair",
          sl_no_detected: 2,
          usn_detected: "4SO24CB002",
          name_detected: "Diya Nair",
          match_score: 1,
          match_method: "sl_no",
          match_mismatch: false,
          raw_prediction: "UNCLEAR",
          status: "FLAGGED" as const,
          source: "auto" as const,
          confidence: 0.55,
          flagged_reason: "unclear_or_overwritten",
          cell_image_url: null,
          bbox: null,
          verified_at: null,
        },
      ],
    };

    const resolvedSession = {
      ...flaggedSession,
      status: "ready",
      absent_count: 1,
      verified_count: 1,
      flagged_count: 0,
      records: [
        flaggedSession.records[0],
        { ...flaggedSession.records[1], status: "AB" as const, source: "verified" as const },
      ],
    };

    const getSpy = vi
      .spyOn(api, "getSession")
      .mockResolvedValueOnce(flaggedSession)
      .mockResolvedValueOnce(resolvedSession);

    const verifySpy = vi.spyOn(api, "verifyRecord").mockResolvedValue(resolvedSession.records[1]);

    render(
      <MemoryRouter initialEntries={["/sessions/1"]}>
        <Routes>
          <Route path="/sessions/:sessionId" element={<ScanSessionPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Diya Nair")).toBeInTheDocument();
    });
    // Auto-read student is hidden when viewing Flagged Only
    expect(screen.queryByText("Aarav Sharma")).not.toBeInTheDocument();

    const submitBtn = screen.getByRole("button", { name: /Submit Attendance/i });
    expect(submitBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Absent (AB)" }));

    await waitFor(() => {
      expect(verifySpy).toHaveBeenCalledWith(1, 102, "AB");
      expect(screen.getByText("All marks verified!")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Submit Attendance/i })).toBeEnabled();
    });

    getSpy.mockRestore();
    verifySpy.mockRestore();
  });
});
