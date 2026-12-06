"""SQL Server integration tests; use existing guarded fixture, never operational DB."""
import pytest
from extensions import db
from models import User, StaffProfile, StudentProfile, SupportCategory, SupportRequest, AuditLog, CaseNote
from sqlalchemy import select
from werkzeug.security import check_password_hash
from models.user import utc_now
ORIGIN={'Origin':'http://localhost:5173'}
@pytest.fixture
def setup(sqlserver_app):
    def user(role):
        u=User(email=role+'@example.test',password_hash='test-only',role=role,is_active=True,is_email_verified=True);db.session.add(u);db.session.flush();return u
    a,s,t=user('admin'),user('staff'),user('student')
    p=StaffProfile(user_id=s.id,staff_id='TEST-S',first_name='Test',last_name='Staff',)
    st=StudentProfile(user_id=t.id,student_id='TEST-T',first_name='Test',last_name='Student')
    cat=SupportCategory(name='Synthetic');p.department_category=cat;db.session.add_all([p,st,cat]);db.session.flush()
    c=SupportRequest(student_profile_id=st.id,category_id=cat.id,subject='Synthetic',description='Test')
    db.session.add(c);db.session.flush();db.session.add(CaseNote(support_request_id=c.id,staff_profile_id=p.id,note='SECRET SYNTHETIC NOTE'))
    ids=dict(admin=a.id,staff=s.id,student=t.id,pid=p.id,category_id=cat.id,ref=c.request_reference);db.session.commit();return ids

def client(app,uid=None):
    c=app.test_client()
    if uid:
        with c.session_transaction() as s:s['user_id']=uid
    return c

@pytest.mark.parametrize('role,code',[(None,401),('student',403),('staff',403),('admin',200)])
@pytest.mark.parametrize('endpoint',['overview','staff','students','requests','audit','profile','eligible-staff','categories','support-services'])
def test_rbac(sqlserver_app,setup,role,code,endpoint):
    assert client(sqlserver_app,setup.get(role)).get('/api/admin/'+endpoint).status_code==code

def test_staff_create(sqlserver_app,setup):
    c=client(sqlserver_app,setup['admin']);d=dict(staff_id='TEST-NEW',first_name='New',last_name='Staff',department_id=setup['category_id'],email='new@example.test',password='Synthetic!1234',confirm_password='Synthetic!1234')
    assert c.post('/api/admin/staff',json=d).status_code==403
    assert c.post('/api/admin/staff',json=dict(d,role='admin'),headers=ORIGIN).status_code==400
    assert c.post('/api/admin/staff',json=d,headers=ORIGIN).status_code==201
    assert c.post('/api/admin/staff',json=d,headers=ORIGIN).status_code==409
    u=db.session.scalar(select(User).where(User.email==d['email']));assert u.role=='staff' and not u.is_email_verified and check_password_hash(u.password_hash,d['password'])
    assert db.session.scalar(select(AuditLog).where(AuditLog.event=='staff_created')) is not None

def test_assignment_archive_and_confidentiality(sqlserver_app,setup):
    c=client(sqlserver_app,setup['admin']);path='/api/admin/requests/'+setup['ref'];d=dict(staff_id=setup['pid'],expected_staff_id=None)
    assert 'SECRET SYNTHETIC NOTE' not in c.get(path).get_data(as_text=True)
    assert c.post(path+'/archive',json={'confirm':True},headers=ORIGIN).status_code==409
    assert c.patch(path+'/assignment',json=d,headers=ORIGIN).status_code==200
    assert c.patch(path+'/assignment',json=d,headers=ORIGIN).status_code==409
    assert c.patch('/api/admin/staff/'+str(setup['pid']),json=dict(first_name='Test',last_name='Staff',department_id=setup['category_id'],active=False),headers=ORIGIN).status_code==409
    row=db.session.scalar(select(SupportRequest).where(SupportRequest.request_reference==setup['ref']));assert row.status=='New';row.status='Closed';row.closed_at=utc_now();db.session.commit()
    assert c.post(path+'/archive',json={'confirm':True},headers=ORIGIN).status_code==200
    assert c.post(path+'/archive',json={'confirm':True},headers=ORIGIN).status_code==409
    assert c.get('/api/admin/requests?archived=true').get_json()['total']==1
    assert c.get('/api/admin/requests').get_json()['total']==0
    assert 'SECRET SYNTHETIC NOTE' not in c.get('/api/admin/audit').get_data(as_text=True)


def test_service_availability(sqlserver_app,setup):
    c=client(sqlserver_app,setup['admin']); student=client(sqlserver_app,setup['student'])
    path='/api/admin/support-services/'+str(setup['category_id'])
    assert student.patch(path,json={'active':False,'expected_active':True},headers=ORIGIN).status_code==403
    assert c.patch(path,json={'active':False,'expected_active':True},headers=ORIGIN).status_code==200
    assert student.get('/api/student/support-categories').get_json()['categories']==[]
    assert c.get('/api/admin/requests').get_json()['total']==1
    assert c.patch(path,json={'active':True,'expected_active':False},headers=ORIGIN).status_code==200
    assert len(student.get('/api/student/support-categories').get_json()['categories'])==1
    assert db.session.scalar(select(AuditLog).where(AuditLog.event=='support_service_deactivated')) is not None

@pytest.mark.parametrize('q,expected',[('Test Staff',1),('synthetic',1),('active',1),('inactive',0)])
def test_staff_search_enhanced(sqlserver_app,setup,q,expected):
    assert client(sqlserver_app,setup['admin']).get('/api/admin/staff',query_string={'q':q}).get_json()['total']==expected
