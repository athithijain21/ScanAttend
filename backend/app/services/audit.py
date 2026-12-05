"""Audit logging helper."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def log_audit(
    db: Session,
    action: str,
    *,
    user_id: int | None = None,
    session_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Create and stage an immutable audit log entry."""
    entry = AuditLog(
        user_id=user_id,
        session_id=session_id,
        action=action,
        details_json=json.dumps(details or {}, default=str),
    )
    db.add(entry)
    return entry
