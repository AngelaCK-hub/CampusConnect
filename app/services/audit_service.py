"""Audit logging service for administrative and check-in actions."""

from app.extensions import db
from app.models import AuditLog


def log_audit_action(
    *,
    actor_id: int | None,
    action: str,
    target_type: str,
    target_id: int | None,
    details: str,
    commit: bool = False,
) -> AuditLog:
    """Record an administrative action in the audit log."""
    entry = AuditLog(
        actor_id=actor_id,
        action=action[:80],
        target_type=target_type[:40],
        target_id=target_id,
        details=details[:400],
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry
