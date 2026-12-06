"""Staff API integration tests using the existing guarded SQL Server fixture."""
import pytest
from extensions import db
from models import User, StaffProfile, StudentProfile, SupportCategory, SupportRequest, CaseNote

ORIGIN = {'Origin':'http://localhost:5173'}

@pytest.fixture
def records(sqlserver_app):
    def user(role, suffix):
        u=User(email=f'{suffix}@example.test',password_hash='unused-test-hash',role=role,is_active=True,is_email_verified=True)
        db.session.add(u); db.session.flush(); return u
    a=user('staff','a'); b=user('staff','b'); st=user('student','s'); admin=user('admin','admin')
    pa=StaffProfile(user_id=a.id,staff_id='TEST-A',first_name='A',last_name='Staff')
    pb=StaffProfile(user_id=b.id,staff_id='TEST-B',first_name='B',last_name='Staff')
    ps=StudentProfile(user_id=st.id,student_id='TEST-S',first_name='S',last_name='Student')
    cat=SupportCategory(name='Synthetic'); pa.department_category=cat; pb.department_category=cat
    db.session.add_all([pa,pb,ps,cat]); db.session.flush()
    cases=[SupportRequest(student_profile_id=ps.id,category_id=cat.id,assigned_staff_id=owner,subject=f'Synthetic {i}',description='Test') for i,owner in enumerate([pa.id]*6+[pb.id,None])]
    db.session.add_all(cases); db.session.flush()
    foreign=CaseNote(support_request_id=cases[0].id,staff_profile_id=pb.id,note='Previous author')
    db.session.add(foreign); db.session.flush()
    result=dict(a=a.id,b=b.id,student=st.id,admin=admin.id,refs=[c.request_reference for c in cases],foreign=foreign.id)
    db.session.commit(); return result

def client_for(app, uid=None):
    c=app.test_client()
    if uid:
        with c.session_transaction() as session: session['user_id']=uid
    return c

def url(records,i=0): return '/api/staff/requests/'+records['refs'][i]

@pytest.mark.parametrize('role,expected',[(None,401),('student',403),('admin',403)])
def test_roles(sqlserver_app,records,role,expected):
    c=client_for(sqlserver_app,records.get(role)); assert c.get('/api/staff/requests').status_code==expected
    assert c.get(url(records)).status_code==expected

def test_pagination_and_filter(sqlserver_app,records):
    c=client_for(sqlserver_app,records['a']); r=c.get('/api/staff/requests').get_json()
    assert r['counts']['total']==6 and len(r['requests'])==5
    r2=c.get('/api/staff/requests?page=2').get_json(); assert len(r2['requests'])==1
    assert {x['request_reference'] for x in r['requests']+r2['requests']}==set(records['refs'][:6])
    assert c.get('/api/staff/requests?q=Synthetic%200').get_json()['pagination']['total']==1
    assert c.get('/api/staff/requests?status=Closed').get_json()['pagination']['total']==0
    assert c.get('/api/staff/requests?page=0').status_code==400

def test_ownership(sqlserver_app,records):
    c=client_for(sqlserver_app,records['a'])
    for i in (6,7):
        assert c.get(url(records,i)).status_code==404
        assert c.patch(url(records,i)+'/status',json={'status':'In Progress','expected_status':'New'},headers=ORIGIN).status_code==404
        assert c.post(url(records,i)+'/notes',json={'note':'Denied'},headers=ORIGIN).status_code==404
    assert c.get(url(records)).status_code==200

def test_lifecycle_and_notes(sqlserver_app,records):
    c=client_for(sqlserver_app,records['a']); p=url(records)
    def status(old,new): return c.patch(p+'/status',json={'expected_status':old,'status':new},headers=ORIGIN)
    assert status('New','Closed').status_code==400
    assert status('New','In Progress').status_code==200
    assert status('New','In Progress').status_code==409
    assert c.post(p+'/notes',json={'note':' '},headers=ORIGIN).status_code==400
    assert c.post(p+'/notes',json={'note':'test'},headers={'Origin':'https://invalid.example'}).status_code==403
    assert c.post(p+'/notes',json={'note':'x'*5001},headers=ORIGIN).status_code==400
    assert c.post(p+'/notes',json={'note':'<script>test</script>'},headers=ORIGIN).status_code==201
    notes=c.get(p).get_json()['notes']; own=next(n for n in notes if n['editable'])
    assert own['note']=='<script>test</script>'
    assert c.patch(p+'/notes/'+str(records['foreign']),json={'note':'Denied'},headers=ORIGIN).status_code==404
    assert c.patch(p+'/notes/'+str(own['id']),json={'note':'Edited'},headers=ORIGIN).status_code==200
    assert status('In Progress','Awaiting Student').status_code==200
    assert status('Awaiting Student','In Progress').status_code==200
    assert status('In Progress','Closed').status_code==200
    detail=c.get(p).get_json(); assert detail['request']['closed_at'] and not any(n['editable'] for n in detail['notes'])
    assert c.post(p+'/notes',json={'note':'Denied'},headers=ORIGIN).status_code==409
    student=client_for(sqlserver_app,records['student']); response=student.get('/api/student/support-requests/'+records['refs'][0]); assert response.status_code==200
    assert 'Edited' not in response.get_data(as_text=True) and 'Previous author' not in response.get_data(as_text=True)
