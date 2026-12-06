"""Assigned-case-only Staff API. No public account or assignment operations."""
import re
from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import select, false, func, or_
from sqlalchemy.exc import SQLAlchemyError
from extensions import db, limiter
from models import StaffProfile, StudentProfile, SupportRequest, SupportCategory, CaseNote
from models.user import utc_now
from security.authorization import roles_required
from routes.student import utc_isoformat
from services.notifications import notify

staff_bp = Blueprint('staff', __name__, url_prefix='/api/staff')
TRANSITIONS = {'New': ('In Progress',), 'In Progress': ('Awaiting Student', 'Closed'),
               'Awaiting Student': ('In Progress',), 'Closed': ()}
PAGE_SIZE = 5
NOTE_LIMIT = 5000


def error(message, status):
    return jsonify(message=message), status


@staff_bp.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


@staff_bp.errorhandler(SQLAlchemyError)
def database_error(exc):
    db.session.rollback()
    current_app.logger.error('Staff database operation failed')
    return error('Unable to complete the request.', 500)


def profile():
    return db.session.scalar(select(StaffProfile).where(StaffProfile.user_id == g.current_user.id))


def scope(p):
    return (SupportRequest.assigned_staff_id == p.id, SupportRequest.is_archived == false())


def case(p, reference, lock=False):
    if not re.fullmatch(r'SR-[A-F0-9]{32}', reference):
        return None
    stmt = select(SupportRequest).where(*scope(p), SupportRequest.request_reference == reference)
    # SQL Server update locks serialize case mutations, including note writes.
    if lock:
        stmt = stmt.with_hint(SupportRequest, 'WITH (UPDLOCK, HOLDLOCK)', dialect_name='mssql')
    return db.session.scalar(stmt)


def name(p):
    return ' '.join(x for x in (p.first_name, getattr(p, 'middle_name', None), p.last_name) if x)


def summary(c):
    return dict(request_reference=c.request_reference, student=name(c.student),
                category=c.category.name, subject=c.subject, status=c.status,
                updated_at=utc_isoformat(c.updated_at))


def note_json(n, p, c):
    return dict(id=n.id, note=n.note, author=name(n.author), created_at=utc_isoformat(n.created_at),
                updated_at=utc_isoformat(n.updated_at), editable=n.staff_profile_id == p.id and c.status != 'Closed')


def audit(action, c, note_id=None):
    # Metadata only; not a durable or tamper-evident audit trail.
    current_app.logger.warning('staff_event action=%s user_id=%s case_id=%s note_id=%s', action, g.current_user.id, c.id, note_id)


@staff_bp.get('/profile')
@roles_required('staff')
def get_profile():
    p = profile()
    if not p:
        return error('Staff profile unavailable.', 403)
    return jsonify(profile=dict(name=name(p), staff_id=p.staff_id, department=p.department))


@staff_bp.get('/requests')
@roles_required('staff')
def list_requests():
    p = profile()
    if not p:
        return error('Staff profile unavailable.', 403)
    q = request.args.get('q', '').strip()
    status = request.args.get('status', '')
    category = request.args.get('category', '')
    page_text = request.args.get('page', '1')
    if len(q) > 200 or (status and status not in TRANSITIONS) or len(category) > 100 or not re.fullmatch(r'[0-9]{1,7}', page_text):
        return error('Invalid filter or page.', 400)
    page = int(page_text)
    if page < 1:
        return error('Invalid page.', 400)
    base = scope(p)
    counts = dict(db.session.execute(select(SupportRequest.status, func.count()).where(*base).group_by(SupportRequest.status)).all())
    categories = db.session.scalars(select(SupportCategory.name).join(SupportRequest, SupportRequest.category_id == SupportCategory.id).where(*base).distinct().order_by(SupportCategory.name)).all()
    stmt = select(SupportRequest).join(StudentProfile, SupportRequest.student_profile_id == StudentProfile.id).join(SupportCategory, SupportRequest.category_id == SupportCategory.id).where(*base)
    if status:
        stmt = stmt.where(SupportRequest.status == status)
    if category:
        stmt = stmt.where(SupportCategory.name == category)
    if q:
        # Escape LIKE metacharacters, including SQL Server bracket syntax.
        pattern = '%' + q.replace('~', '~~').replace('%', '~%').replace('_', '~_').replace('[', '~[') + '%'
        stmt = stmt.where(or_(*(col.like(pattern, escape='~') for col in (SupportRequest.request_reference, SupportRequest.subject, StudentProfile.first_name, StudentProfile.last_name, StudentProfile.student_id))))
    total = db.session.scalar(select(func.count()).select_from(stmt.subquery()))
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(page, max(1, pages))
    rows = db.session.scalars(stmt.order_by(SupportRequest.updated_at.desc(), SupportRequest.id.desc()).offset((page-1)*PAGE_SIZE).limit(PAGE_SIZE)).all()
    return jsonify(requests=[summary(c) for c in rows], categories=categories,
                   counts={'total': sum(counts.values()), **{k: counts.get(k, 0) for k in TRANSITIONS}},
                   pagination=dict(page=page, pages=pages, total=total, per_page=PAGE_SIZE))


@staff_bp.get('/requests/<reference>')
@roles_required('staff')
def details(reference):
    p = profile()
    c = case(p, reference) if p else None
    if not c:
        return error('Request not found.', 404)
    notes = db.session.scalars(select(CaseNote).where(CaseNote.support_request_id == c.id).order_by(CaseNote.created_at.desc(), CaseNote.id.desc())).all()
    return jsonify(request={**summary(c), 'description': c.description, 'student_id': c.student.student_id,
                            'course': c.student.course, 'created_at': utc_isoformat(c.created_at),
                            'closed_at': utc_isoformat(c.closed_at), 'allowed_statuses': TRANSITIONS[c.status]},
                   notes=[note_json(n,p,c) for n in notes])


def mutation(reference, fields):
    if request.headers.get('Origin') != current_app.config.get('STUDENT_FRONTEND_ORIGIN'):
        return None, None, None, error('Request origin is not permitted.', 403)
    if not request.is_json:
        return None, None, None, error('JSON required.', 415)
    if request.content_length is not None and request.content_length > 65536:
        return None, None, None, error('Request too large.', 413)
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != set(fields):
        return None, None, None, error('Invalid request fields.', 400)
    p = profile()
    c = case(p, reference, lock=True) if p else None
    if not c:
        return None, None, None, error('Request not found.', 404)
    if c.status == 'Closed':
        return None, None, None, error('Closed requests are read-only.', 409)
    return p, c, data, None


@staff_bp.patch('/requests/<reference>/status')
@roles_required('staff')
@limiter.limit('60 per minute')
def update_status(reference):
    p,c,data,err = mutation(reference, ('status', 'expected_status'))
    if err:
        return err
    target = data['status']
    if data['expected_status'] != c.status:
        return error('Request changed. Reload and try again.', 409)
    if not isinstance(target, str) or target not in TRANSITIONS[c.status]:
        return error('Invalid status transition.', 400)
    previous = c.status
    c.status = target
    c.updated_at = utc_now()
    c.closed_at = c.updated_at if target == 'Closed' else None
    from services.audit import record
    record('status_changed', 'request', c.request_reference)
    notify(c, {'Closed':'closed', 'Awaiting Student':'awaiting', 'In Progress':'resumed' if previous == 'Awaiting Student' else 'in_progress'}[target])
    db.session.commit()
    audit('status_changed', c)
    return jsonify(message='Status updated.')


def save_note(reference, note_id=None):
    p,c,data,err = mutation(reference, ('note',))
    if err:
        return err
    value = data['note']
    if not isinstance(value, str) or not value.strip():
        return error('Note is required.', 400)
    value = value.strip()
    if len(value) > NOTE_LIMIT or len(value.encode('utf-16-le', errors='surrogatepass')) > NOTE_LIMIT*2 or any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        return error('Note exceeds the permitted length or contains invalid text.', 400)
    if note_id is None:
        n = CaseNote(support_request_id=c.id, staff_profile_id=p.id, note=value)
        db.session.add(n)
    else:
        n = db.session.scalar(select(CaseNote).where(CaseNote.id == note_id, CaseNote.support_request_id == c.id, CaseNote.staff_profile_id == p.id))
        if not n:
            return error('Note not found.', 404)
        n.note = value
        n.updated_at = utc_now()
    c.updated_at = utc_now()
    db.session.flush()
    nid = n.id
    from services.audit import record
    record('note_created' if note_id is None else 'note_edited', 'request', c.request_reference)
    db.session.commit()
    audit('note_created' if note_id is None else 'note_edited', c, nid)
    return jsonify(message='Note saved.'), 201 if note_id is None else 200


@staff_bp.post('/requests/<reference>/notes')
@roles_required('staff')
@limiter.limit('60 per minute')
def create_note(reference):
    return save_note(reference)


@staff_bp.patch('/requests/<reference>/notes/<int:note_id>')
@roles_required('staff')
@limiter.limit('60 per minute')
def edit_note(reference, note_id):
    return save_note(reference, note_id)
