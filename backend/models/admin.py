from extensions import db
from .user import utc_now

class AdminProfile(db.Model):
    __tablename__ = 'admin_profiles'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    admin_id = db.Column(db.Unicode(50), unique=True, nullable=False)
    first_name = db.Column(db.Unicode(100), nullable=False)
    last_name = db.Column(db.Unicode(100), nullable=False)
    department = db.Column(db.Unicode(150), nullable=False)

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, nullable=True)
    actor_role = db.Column(db.String(20), nullable=True)
    event = db.Column(db.String(50), nullable=False)
    target_type = db.Column(db.String(30), nullable=False)
    target_id = db.Column(db.Unicode(100), nullable=True)
    outcome = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
