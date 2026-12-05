# ScanAttend Faculty User Guide

## 1. Sign In
Open the ScanAttend web/PWA app and sign in with your faculty credentials:
- **Demo Faculty**: `faculty@scanattend.edu` / `faculty123`
- **Demo Admin**: `admin@scanattend.edu` / `admin123`

## 2. Scan a Paper Attendance Sheet
1. On **Scan Sheet**, choose **Class / Section**, **Subject**, and **Session Date**.
2. Adjust the **Auto-Accept Confidence Threshold** if desired (default `85%`).
3. Capture or upload sheet image(s):
   - **Mobile**: tap **Take Photo** to open the phone camera directly.
   - **Desktop / Live**: click **Live Camera** for a live viewfinder, or **Upload Sheet(s)** to select multi-page photos (e.g., `sample_data/sheet_60_page1.png` and `sample_data/sheet_60_page2.png` for a 60-student section).
4. Click **Scan & Recognize Marks**.
   - Blurry, too-dark, or heavily skewed photos are automatically rejected with a clear **Retake** message.

## 3. Verify Flagged Entries
- Only uncertain, blank, overwritten, or roster-mismatched cells appear in the **Flagged Verification Queue**.
- Each item shows the cropped cell photo beside the student's **Sl. No.**, **Name**, and **USN**.
- Tap **Present (P)** or **Absent (AB)** — or on desktop press **`P`** / **`A`** and use **`↑` / `↓`** arrows.
- Click **View Full Sheet (`V`)** to inspect the deskewed sheet with color-coded bounding boxes.
- Switch to **All Rows / Override** to manually correct any auto-read mark if needed.

## 4. Review Summary & Submit to Continuo
1. Verify the summary counts (**Total**, **Present**, **Absent**, **Auto-Read**, **Verified / Flagged**).
2. Choose **Continuo File Export (Excel / CSV)** or **Continuo Direct HTTP API** (when configured).
3. Click **Submit Attendance** and download the `.xlsx` or `.csv` file.
4. Use **History** to view past sessions or re-export files at any time.
