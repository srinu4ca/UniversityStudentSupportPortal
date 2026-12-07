"""Metadata-only notifications; caller owns the transaction."""
from extensions import db
from models import StudentNotification

EVENTS = {
    "submitted": ("Support request submitted", "Your support request has been submitted successfully."),
    "assigned": ("Staff member assigned", "A support staff member has been assigned to your request."),
    "reassigned": ("Staff member reassigned", "Your support request has been assigned to a different staff member."),
    "in_progress": ("Support request status updated", "Your support request is now being reviewed."),
    "resumed": ("Support request status updated", "Your support request is being reviewed again."),
    "awaiting": ("Awaiting your response", "Your support request is awaiting your response."),
    "closed": ("Support request closed", "Your support request has been closed."),
    "archived": ("Support request archived", "Your closed support request has been archived."),
}

def notify(case, event):
    title, message = EVENTS[event]
    db.session.add(StudentNotification(student_profile_id=case.student_profile_id,
        support_request_id=case.id, notification_type=event, title=title, message=message))
