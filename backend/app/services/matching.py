"""Student roster matching service using Sl. No. and RapidFuzz USN/name matching."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from rapidfuzz import fuzz


@dataclass
class RosterEntry:
    student_id: int
    roll_no: int
    usn: str
    name: str


@dataclass
class MatchResult:
    student_id: int | None
    roll_no: int | None
    usn: str | None
    name: str | None
    match_score: float
    match_method: str  # sl_no | usn_fuzzy | name_fuzzy | row_order | unmatched
    match_mismatch: bool
    mismatch_detail: str | None = None


def normalize_usn(value: str | None) -> str:
    if not value:
        return ""
    return "".join(ch for ch in value.upper().strip() if ch.isalnum())


def normalize_name(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.upper().strip().split())


def match_row_to_roster(
    roster: Sequence[RosterEntry],
    *,
    sl_no_detected: int | None = None,
    usn_detected: str | None = None,
    name_detected: str | None = None,
    row_index_fallback: int | None = None,
) -> MatchResult:
    """
    Match an extracted sheet row to the class roster.

    Order of matching:
    1. Match by Sl. No. (`sl_no_detected` == `roll_no`).
       If `usn_detected` or `name_detected` is also supplied, verify similarity and flag mismatch
       if the OCR'd USN/name strongly contradicts the Sl. No. student and matches another student.
    2. Match by USN using RapidFuzz (>= 82 score).
    3. Match by Name using RapidFuzz token_sort_ratio (>= 80 score).
    4. Optional fallback to 1-based `row_index_fallback` if Sl. No. could not be read.
    """
    if not roster:
        return MatchResult(
            student_id=None,
            roll_no=None,
            usn=None,
            name=None,
            match_score=0.0,
            match_method="unmatched",
            match_mismatch=True,
            mismatch_detail="empty_roster",
        )

    by_roll = {entry.roll_no: entry for entry in roster}
    norm_usn = normalize_usn(usn_detected)
    norm_name = normalize_name(name_detected)

    best_usn_entry: RosterEntry | None = None
    best_usn_score = 0.0
    if norm_usn:
        for entry in roster:
            score = float(fuzz.ratio(norm_usn, normalize_usn(entry.usn)))
            if score > best_usn_score:
                best_usn_score = score
                best_usn_entry = entry

    best_name_entry: RosterEntry | None = None
    best_name_score = 0.0
    if norm_name:
        for entry in roster:
            score = float(fuzz.token_sort_ratio(norm_name, normalize_name(entry.name)))
            if score > best_name_score:
                best_name_score = score
                best_name_entry = entry

    # 1. Primary Sl. No. match
    if sl_no_detected is not None and sl_no_detected in by_roll:
        entry = by_roll[sl_no_detected]
        mismatch = False
        detail = None
        score = 1.0

        if norm_usn:
            usn_sim = float(fuzz.ratio(norm_usn, normalize_usn(entry.usn))) / 100.0
            score = usn_sim
            better_other = (
                best_usn_entry is not None
                and best_usn_entry.student_id != entry.student_id
                and best_usn_score >= 85.0
                and (best_usn_score / 100.0) > (usn_sim + 0.08)
            )
            if usn_sim < 0.70 or better_other:
                mismatch = True
                detail = f"sl_no {sl_no_detected} USN mismatch (detected={norm_usn}, expected={entry.usn})"
                # If another student clearly matches the USN, prefer that match while keeping mismatch flag
                if best_usn_entry and best_usn_score >= 85.0 and best_usn_entry.student_id != entry.student_id:
                    return MatchResult(
                        student_id=best_usn_entry.student_id,
                        roll_no=best_usn_entry.roll_no,
                        usn=best_usn_entry.usn,
                        name=best_usn_entry.name,
                        match_score=best_usn_score / 100.0,
                        match_method="usn_fuzzy",
                        match_mismatch=True,
                        mismatch_detail=detail,
                    )

        if not mismatch and norm_name:
            name_sim = float(fuzz.token_sort_ratio(norm_name, normalize_name(entry.name))) / 100.0
            if not norm_usn:
                score = name_sim
            if name_sim < 0.65:
                mismatch = True
                detail = f"sl_no {sl_no_detected} name mismatch (detected={name_detected}, expected={entry.name})"

        return MatchResult(
            student_id=entry.student_id,
            roll_no=entry.roll_no,
            usn=entry.usn,
            name=entry.name,
            match_score=round(score, 4),
            match_method="sl_no",
            match_mismatch=mismatch,
            mismatch_detail=detail,
        )

    # 2. USN fuzzy match
    if best_usn_entry is not None and best_usn_score >= 82.0:
        mismatch = sl_no_detected is not None and sl_no_detected != best_usn_entry.roll_no
        return MatchResult(
            student_id=best_usn_entry.student_id,
            roll_no=best_usn_entry.roll_no,
            usn=best_usn_entry.usn,
            name=best_usn_entry.name,
            match_score=round(best_usn_score / 100.0, 4),
            match_method="usn_fuzzy",
            match_mismatch=mismatch,
            mismatch_detail="sl_no_unmatched_fell_back_to_usn" if mismatch else None,
        )

    # 3. Name fuzzy match
    if best_name_entry is not None and best_name_score >= 80.0:
        mismatch = sl_no_detected is not None and sl_no_detected != best_name_entry.roll_no
        return MatchResult(
            student_id=best_name_entry.student_id,
            roll_no=best_name_entry.roll_no,
            usn=best_name_entry.usn,
            name=best_name_entry.name,
            match_score=round(best_name_score / 100.0, 4),
            match_method="name_fuzzy",
            match_mismatch=mismatch,
            mismatch_detail="sl_no_unmatched_fell_back_to_name" if mismatch else None,
        )

    # 4. Row-order fallback when Sl. No. wasn't detected
    if row_index_fallback is not None and row_index_fallback in by_roll:
        entry = by_roll[row_index_fallback]
        return MatchResult(
            student_id=entry.student_id,
            roll_no=entry.roll_no,
            usn=entry.usn,
            name=entry.name,
            match_score=0.75,
            match_method="row_order",
            match_mismatch=False,
        )

    return MatchResult(
        student_id=None,
        roll_no=None,
        usn=None,
        name=None,
        match_score=0.0,
        match_method="unmatched",
        match_mismatch=True,
        mismatch_detail="student_not_found_in_roster",
    )
