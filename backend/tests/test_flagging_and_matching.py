"""Tests for roster matching and mark flagging logic."""

from __future__ import annotations

from app.services.matching import RosterEntry, match_row_to_roster
from app.services.recognizer import PredictionResult, evaluate_flagging


SAMPLE_ROSTER = [
    RosterEntry(student_id=1, roll_no=1, usn="4SO24CB001", name="Aarav Sharma"),
    RosterEntry(student_id=2, roll_no=2, usn="4SO24CB002", name="Diya Nair"),
    RosterEntry(student_id=39, roll_no=39, usn="4SO24CB039", name="Rohan Kulkarni"),
]


def test_match_by_sl_no_clean():
    res = match_row_to_roster(SAMPLE_ROSTER, sl_no_detected=39, usn_detected="4SO24CB039")
    assert res.student_id == 39
    assert res.match_method == "sl_no"
    assert res.match_mismatch is False


def test_match_flags_sl_no_usn_mismatch():
    res = match_row_to_roster(SAMPLE_ROSTER, sl_no_detected=1, usn_detected="4SO24CB039")
    assert res.student_id == 39
    assert res.match_mismatch is True


def test_match_fuzzy_usn_when_sl_no_missing():
    res = match_row_to_roster(SAMPLE_ROSTER, sl_no_detected=None, usn_detected="4SO24CB03O")
    assert res.student_id == 39
    assert res.match_method == "usn_fuzzy"
    assert res.match_mismatch is False


def test_match_fuzzy_name_fallback():
    res = match_row_to_roster(SAMPLE_ROSTER, sl_no_detected=None, name_detected="Kulkarni Rohan")
    assert res.student_id == 39
    assert res.match_method == "name_fuzzy"


def test_flagging_never_guesses_on_low_confidence():
    pred_low = PredictionResult("P", 0.72, {"P": 0.72, "AB": 0.20, "BLANK": 0.03, "UNCLEAR": 0.05})
    decision = evaluate_flagging(pred_low, confidence_threshold=0.85)
    assert decision.status == "FLAGGED"
    assert decision.flagged_reason == "low_confidence"


def test_flagging_auto_accepts_high_confidence_clear_mark():
    pred_p = PredictionResult("P", 0.96, {"P": 0.96, "AB": 0.02, "BLANK": 0.01, "UNCLEAR": 0.01})
    decision = evaluate_flagging(pred_p, confidence_threshold=0.85)
    assert decision.status == "P"
    assert decision.source == "auto"
    assert decision.flagged_reason is None


def test_flagging_flags_blank_unclear_and_mismatch():
    pred_blank = PredictionResult("BLANK", 0.99, {"P": 0.0, "AB": 0.0, "BLANK": 0.99, "UNCLEAR": 0.01})
    assert evaluate_flagging(pred_blank).flagged_reason == "blank_cell"

    pred_unclear = PredictionResult("UNCLEAR", 0.91, {"P": 0.04, "AB": 0.04, "BLANK": 0.01, "UNCLEAR": 0.91})
    assert evaluate_flagging(pred_unclear).flagged_reason == "unclear_or_overwritten"

    pred_ab = PredictionResult("AB", 0.95, {"P": 0.02, "AB": 0.95, "BLANK": 0.01, "UNCLEAR": 0.02})
    assert evaluate_flagging(pred_ab, match_mismatch=True).flagged_reason == "roster_mismatch"
