from flask import g
from extensions import db
from models import AuditLog

def record(event, target_type, target_id=None, actor=None, outcome='success'):
    """Add metadata only to the caller's transaction; never log payloads."""
    actor = actor if actor is not None else getattr(g, 'current_user', None)
    db.session.add(AuditLog(actor_id=actor.id if actor else None,
        actor_role=actor.role if actor else None, event=event, target_type=target_type,
        target_id=str(target_id) if target_id is not None else None, outcome=outcome))
