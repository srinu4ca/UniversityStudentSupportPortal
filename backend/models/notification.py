from extensions import db
from .user import utc_now

class StudentNotification(db.Model):
    __tablename__ = "student_notifications"
    id = db.Column(db.Integer, primary_key=True)
    student_profile_id = db.Column(db.Integer, db.ForeignKey("student_profiles.id"), nullable=False)
    support_request_id = db.Column(db.Integer, db.ForeignKey("support_requests.id"), nullable=False)
    notification_type = db.Column(db.String(50), nullable=False)
    title = db.Column(db.Unicode(150), nullable=False)
    message = db.Column(db.Unicode(500), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    read_at = db.Column(db.DateTime)
    __table_args__ = (
        db.Index("ix_notification_student_read_id", "student_profile_id", "is_read", "id"),
        db.Index("ix_notification_request", "support_request_id"),
        db.CheckConstraint("(is_read = 0 AND read_at IS NULL) OR (is_read = 1 AND read_at IS NOT NULL)", name="ck_notification_read"),
    )
