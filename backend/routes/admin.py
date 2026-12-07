"""Admin-only API. Explicit response allowlists exclude confidential notes."""
import re
from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import select, func, false, true, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash
from extensions import db, limiter
from models import User, StaffProfile, StudentProfile, SupportRequest, SupportCategory, AdminProfile, AuditLog
from models.user import utc_now
from routes.student import utc_isoformat
from security.authorization import roles_required
from services.audit import record
from services.notifications import notify

admin_bp = Blueprint('admin', __name__, url_prefix='/api/admin')
STATUSES = ('New', 'In Progress', 'Awaiting Student', 'Closed')

def error(msg, code): return jsonify(message=msg), code

@admin_bp.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    if response.status_code in (401,403):
        try:
            db.session.rollback()
            record('admin_access_denied','admin_api',outcome='denied')
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.error('Admin denial audit failed')
    return response

@admin_bp.errorhandler(ValueError)
def invalid(exc):
    db.session.rollback()
    return error('Invalid input or filter.', 400)

@admin_bp.errorhandler(IntegrityError)
def conflict(exc):
    db.session.rollback()
    return error('Duplicate or conflicting record.', 409)

@admin_bp.errorhandler(SQLAlchemyError)
def db_error(exc):
    db.session.rollback()
    return error('Database operation failed.', 500)

@admin_bp.before_request
def origin():
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.headers.get('Origin') != current_app.config.get('STUDENT_FRONTEND_ORIGIN', 'http://localhost:5173'):
        return error('Untrusted origin.', 403)

def payload(fields):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != set(fields): raise ValueError()
    return data

def clean(value, limit):
    if not isinstance(value,str) or not value.strip() or len(value.strip().encode('utf-16-le')) > limit*2 or any(ord(c)<32 for c in value): raise ValueError()
    return value.strip()

def password_hash(p):
    if not isinstance(p,str) or not 12<=len(p)<=128 or not any(c.isupper() for c in p) or not any(c.isdigit() for c in p) or not any(not c.isalnum() and not c.isspace() for c in p): raise ValueError()
    return generate_password_hash(p,method='scrypt')

def lock(stmt, model): return stmt.with_hint(model,'WITH (UPDLOCK, HOLDLOCK)',dialect_name='mssql')
def count(stmt): return db.session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
def name(p): return ' '.join(x for x in (p.first_name,getattr(p,'middle_name',None),p.last_name) if x)
def open_cases(pid): return select(SupportRequest.id).where(SupportRequest.assigned_staff_id==pid,SupportRequest.is_archived==false(),SupportRequest.status!='Closed')
def staff_json(p): return dict(id=p.id,staff_id=p.staff_id,first_name=p.first_name,last_name=p.last_name,name=name(p),department=p.department,department_id=p.department_id,email=p.user.email,active=p.user.is_active,verified=p.user.is_email_verified,open_requests=count(open_cases(p.id)))
def student_json(p): return dict(id=p.id,student_id=p.student_id,name=name(p),email=p.user.email,course=p.course,semester=p.semester,active=p.user.is_active)
def case_json(c): return dict(request_reference=c.request_reference,student=name(c.student),student_id=c.student.student_id,category=c.category.name,subject=c.subject,status=c.status,assigned_staff_id=c.assigned_staff_id,assigned_staff=name(c.assigned_staff) if c.assigned_staff else None,updated_at=utc_isoformat(c.updated_at),archived=c.is_archived)
def page(stmt, serializer):
    p=request.args.get('page','1')
    if not re.fullmatch(r'[0-9]{1,7}',p) or int(p)<1: raise ValueError()
    p=int(p); total=count(stmt)
    return jsonify(items=[serializer(x) for x in db.session.scalars(stmt.offset((p-1)*5).limit(5))],page=p,pages=max(1,(total+4)//5),total=total)
def search():
    q=request.args.get('q','').strip()
    if len(q)>200: raise ValueError()
    return q

def profile_json():
    p=db.session.scalar(select(AdminProfile).where(AdminProfile.user_id==g.current_user.id))
    return dict(name=name(p) if p else 'Administrator',admin_id=p.admin_id if p else None,department=p.department if p else None,email=g.current_user.email)

@admin_bp.get('/profile')
@roles_required('admin')
def profile(): return jsonify(profile=profile_json())

@admin_bp.get('/overview')
@roles_required('admin')
def overview():
    base=select(SupportRequest).where(SupportRequest.is_archived==false())
    request_counts = (
        select(
            SupportRequest.status,
            func.count(SupportRequest.id),
            func.count(SupportRequest.assigned_staff_id),
        )
        .where(SupportRequest.is_archived == false())
        .group_by(SupportRequest.status)
    )
    counts = dict.fromkeys(STATUSES, 0)
    total_requests = 0
    unassigned_requests = 0
    for status, total, assigned in db.session.execute(request_counts):
        if status in counts:
            counts[status] = total
        total_requests += total
        unassigned_requests += total - assigned

    return jsonify(
        profile=profile_json(),
        students=count(select(StudentProfile)),
        staff=count(select(User).where(User.role == 'staff', User.is_active == true())),
        counts=counts,
        total_requests=total_requests,
        unassigned_requests=unassigned_requests,
        recent=[
            case_json(c)
            for c in db.session.scalars(
                base.order_by(SupportRequest.updated_at.desc(), SupportRequest.id.desc()).limit(3)
            )
        ],
    )

@admin_bp.get('/staff')
@roles_required('admin')
def staff_list():
    q=search().lower(); stmt=select(StaffProfile).join(User).join(SupportCategory, StaffProfile.department_id==SupportCategory.id).where(User.role=='staff')
    if q in ('active','inactive'):
        stmt=stmt.where(User.is_active==(true() if q=='active' else false()))
    elif q:
        stmt=stmt.where(or_(*(func.lower(c).contains(q,autoescape=True) for c in (StaffProfile.staff_id,StaffProfile.first_name,StaffProfile.last_name,StaffProfile.first_name+' '+StaffProfile.last_name,User.email,SupportCategory.name))))
    status=request.args.get('active','')
    if status not in ('','true','false'): raise ValueError()
    if status: stmt=stmt.where(User.is_active==(true() if status=='true' else false()))
    return page(stmt.order_by(StaffProfile.id),staff_json)

@admin_bp.get('/eligible-staff')
@roles_required('admin')
def eligible():
    return jsonify(items=[staff_json(p) for p in db.session.scalars(select(StaffProfile).join(User).where(User.role=='staff',User.is_active==true(),User.is_email_verified==true()).order_by(StaffProfile.id))])

@admin_bp.post('/staff')
@roles_required('admin')
@limiter.limit('20 per minute')
def create_staff():
    d=payload(('staff_id','first_name','last_name','department_id','email','password','confirm_password'))
    if d['password']!=d['confirm_password']: raise ValueError()
    email=clean(d['email'],255).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise ValueError()
    u=User(email=email,password_hash=password_hash(d['password']),role='staff',is_active=True,is_email_verified=False)
    p=StaffProfile(user=u,department_category=department_for(d['department_id']),**{k:clean(d[k],n) for k,n in [('staff_id',50),('first_name',100),('last_name',100)]})
    db.session.add(p); db.session.flush(); record('staff_created','staff',p.staff_id); db.session.commit()
    return jsonify(message='Staff created. First login OTP verifies mailbox.',item=staff_json(p)),201

@admin_bp.patch('/staff/<int:pid>')
@roles_required('admin')
@limiter.limit('30 per minute')
def edit_staff(pid):
    d=payload(('first_name','last_name','department_id','active'))
    if type(d['active']) is not bool: raise ValueError()
    p=db.session.scalar(lock(select(StaffProfile).where(StaffProfile.id==pid),StaffProfile))
    if not p or p.user.role!='staff': return error('Staff not found.',404)
    if not d['active'] and count(open_cases(pid)): return error('Reassign open requests before deactivation.',409)
    for k,n in [('first_name',100),('last_name',100)]: setattr(p,k,clean(d[k],n))
    p.department_category=department_for(d['department_id'],p.department_id)
    old=p.user.is_active; p.user.is_active=d['active']; record('staff_updated','staff',p.staff_id)
    if old!=d['active']: record('staff_activated' if d['active'] else 'staff_deactivated','staff',p.staff_id)
    db.session.commit(); return jsonify(message='Staff updated.')

@admin_bp.get('/students')
@roles_required('admin')
def students():
    q=search(); stmt=select(StudentProfile).join(User).where(User.role=='student')
    if q: stmt=stmt.where(or_(*(c.contains(q,autoescape=True) for c in (StudentProfile.student_id,StudentProfile.first_name,StudentProfile.last_name,User.email))))
    active=request.args.get('active','')
    if active not in ('','true','false'): raise ValueError()
    if active: stmt=stmt.where(User.is_active==(true() if active=='true' else false()))
    return page(stmt.order_by(StudentProfile.id),student_json)

@admin_bp.get('/requests')
@roles_required('admin')
def requests_list():
    q=search(); archived=request.args.get('archived','false'); status=request.args.get('status',''); category=request.args.get('category',''); staff=request.args.get('staff',''); student=request.args.get('student','')
    if archived not in ('true','false') or status not in ('',*STATUSES) or len(category)>100: raise ValueError()
    stmt=select(SupportRequest).join(StudentProfile).join(SupportCategory).where(SupportRequest.is_archived==(true() if archived=='true' else false()))
    if q: stmt=stmt.where(or_(*(c.contains(q,autoescape=True) for c in (SupportRequest.request_reference,SupportRequest.subject,StudentProfile.first_name,StudentProfile.last_name,StudentProfile.student_id))))
    if status: stmt=stmt.where(SupportRequest.status==status)
    if category: stmt=stmt.where(SupportCategory.name==category)
    if staff=='unassigned': stmt=stmt.where(SupportRequest.assigned_staff_id.is_(None))
    elif staff:
        if not re.fullmatch(r'[0-9]{1,9}',staff): raise ValueError()
        stmt=stmt.where(SupportRequest.assigned_staff_id==int(staff))
    if student:
        if not re.fullmatch(r'[0-9]{1,9}',student): raise ValueError()
        stmt=stmt.where(SupportRequest.student_profile_id==int(student))
    return page(stmt.order_by(SupportRequest.updated_at.desc(),SupportRequest.id.desc()),case_json)

def find_case(ref, locked=False):
    if not re.fullmatch(r'SR-[A-F0-9]{32}',ref): return None
    stmt=select(SupportRequest).where(SupportRequest.request_reference==ref)
    return db.session.scalar(lock(stmt,SupportRequest) if locked else stmt)

@admin_bp.get('/requests/<ref>')
@roles_required('admin')
def detail(ref):
    c=find_case(ref)
    if not c: return error('Request not found.',404)
    return jsonify(item=dict(case_json(c),description=c.description,created_at=utc_isoformat(c.created_at),closed_at=utc_isoformat(c.closed_at),archived_at=utc_isoformat(c.archived_at)))

@admin_bp.patch('/requests/<ref>/assignment')
@roles_required('admin')
@limiter.limit('30 per minute')
def assign(ref):
    d=payload(('staff_id','expected_staff_id'))
    if type(d['staff_id']) is not int or d['staff_id']<=0 or (d['expected_staff_id'] is not None and type(d['expected_staff_id']) is not int): raise ValueError()
    p=db.session.scalar(lock(select(StaffProfile).where(StaffProfile.id==d['staff_id']),StaffProfile))
    if not p or p.user.role!='staff' or not p.user.is_active or not p.user.is_email_verified: return error('Staff is not eligible.',409)
    c=find_case(ref,True)
    if not c: return error('Request not found.',404)
    if c.is_archived or c.status=='Closed' or c.assigned_staff_id!=d['expected_staff_id']: return error('Request is closed or assignment changed.',409)
    if c.assigned_staff_id == p.id: return jsonify(message='Assignment unchanged.')
    event='request_assigned' if c.assigned_staff_id is None else 'request_reassigned'
    c.assigned_staff_id=p.id; c.updated_at=utc_now(); record(event,'request',ref); notify(c, 'assigned' if event == 'request_assigned' else 'reassigned'); db.session.commit(); return jsonify(message='Assignment saved.')

@admin_bp.post('/requests/<ref>/archive')
@roles_required('admin')
@limiter.limit('30 per minute')
def archive(ref):
    if payload(('confirm',))['confirm'] is not True: raise ValueError()
    c=find_case(ref,True)
    if not c: return error('Request not found.',404)
    if c.status!='Closed' or c.is_archived: return error('Only non-archived closed requests may be archived.',409)
    c.is_archived=True; c.archived_at=utc_now(); record('request_archived','request',ref); notify(c, 'archived'); db.session.commit(); return jsonify(message='Request archived.')

@admin_bp.get('/categories')
@roles_required('admin')
def categories(): return jsonify(items=list(db.session.scalars(select(SupportCategory.name).order_by(SupportCategory.name))))

@admin_bp.get('/audit')
@roles_required('admin')
def audit():
    q=search(); event=request.args.get('event',''); stmt=select(AuditLog)
    if len(event)>50: raise ValueError()
    if event: stmt=stmt.where(AuditLog.event==event)
    if q: stmt=stmt.where(or_(AuditLog.event.contains(q,autoescape=True),AuditLog.target_id.contains(q,autoescape=True)))
    return page(stmt.order_by(AuditLog.id.desc()),lambda a:dict(id=a.id,actor_id=a.actor_id,actor_role=a.actor_role,event=a.event,target_type=a.target_type,target_id=a.target_id,outcome=a.outcome,created_at=utc_isoformat(a.created_at)))


def department_for(value, existing=None):
    if type(value) is not int or not 0 < value <= 2147483647: raise ValueError()
    category=db.session.scalar(lock(select(SupportCategory).where(SupportCategory.id==value),SupportCategory))
    if not category or (not category.is_active and value!=existing): raise ValueError()
    return category

@admin_bp.get('/support-services')
@roles_required('admin')
def services():
    return jsonify(items=[dict(id=c.id,name=c.name,description=c.description,contact_email=c.contact_email,active=c.is_active) for c in db.session.scalars(select(SupportCategory).order_by(SupportCategory.id))])

@admin_bp.patch('/support-services/<int:cid>')
@roles_required('admin')
@limiter.limit('30 per minute')
def service_status(cid):
    d=payload(('active','expected_active'))
    if any(type(v) is not bool for v in d.values()): raise ValueError()
    c=db.session.scalar(lock(select(SupportCategory).where(SupportCategory.id==cid),SupportCategory))
    if not c: return error('Service not found.',404)
    if c.is_active!=d['expected_active']: return error('Service status changed. Reload and retry.',409)
    if c.is_active!=d['active']:
        c.is_active=d['active']
        record('support_service_activated' if c.is_active else 'support_service_deactivated','support_category',str(c.id))
    db.session.commit()
    return jsonify(message='Service availability saved.')
