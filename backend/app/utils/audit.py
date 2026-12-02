from .db import run


def audit(actor_id, action, target_type=None, target_id=None):
    """Append an admin/status-change record (NFR-10). Caller commits."""
    run("INSERT INTO audit_log (actor_id, action, target_type, target_id) VALUES (:a, :ac, :t, :i)",
        a=actor_id, ac=action, t=target_type, i=target_id)
