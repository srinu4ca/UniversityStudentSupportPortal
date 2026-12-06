"""Local operator-only synthetic fixture provisioning; never expose as an API."""
import argparse
from getpass import getpass
from sqlalchemy import select, text
from werkzeug.security import generate_password_hash
from app import app
from extensions import db
from models import User, StaffProfile, SupportRequest, SupportCategory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm-local-synthetic', action='store_true', required=True)
    parser.add_argument('--email', required=True)
    parser.add_argument('--staff-id', required=True)
    parser.add_argument('--department-id',type=int,required=True)
    parser.add_argument('--request', action='append', default=[])
    args = parser.parse_args()
    email = args.email.strip().lower()
    staff_id = args.staff_id.strip()
    if not email or '@' not in email or len(email)>255 or not staff_id.startswith('TEST-') or len(staff_id)>50:
        parser.error('Use a controlled mailbox and a TEST- prefixed staff ID.')
    with app.app_context():
        actual = db.session.execute(text('SELECT DB_NAME()')).scalar_one()
        if actual != 'UniversityStudentSupportPortal':
            raise SystemExit('Unexpected database; refusing provisioning.')
        print('Local database:', actual, '| Synthetic staff:', staff_id)
        if input('Type SYNTHETIC ONLY to confirm mailbox ownership and synthetic records: ') != 'SYNTHETIC ONLY':
            raise SystemExit('Cancelled.')
        if db.session.scalar(select(User).where(User.email == email)) or db.session.scalar(select(StaffProfile).where(StaffProfile.staff_id == staff_id)):
            raise SystemExit('Account already exists; no changes made.')
        category=db.session.scalar(select(SupportCategory).where(SupportCategory.id==args.department_id,SupportCategory.is_active==True).with_hint(SupportCategory,'WITH (UPDLOCK, HOLDLOCK)',dialect_name='mssql'))
        if not category: raise SystemExit('Active department required.')
        password = getpass('New test password: ')
        if not 12 <= len(password) <= 128 or not any(c.isupper() for c in password) or not any(c.isdigit() for c in password) or not any(not c.isalnum() and not c.isspace() for c in password) or password != getpass('Confirm password: '):
            raise SystemExit('Password mismatch or insufficient complexity.')
        rows = []
        for ref in dict.fromkeys(args.request):
            row = db.session.scalar(select(SupportRequest).where(SupportRequest.request_reference == ref).with_hint(SupportRequest,'WITH (UPDLOCK, HOLDLOCK)',dialect_name='mssql'))
            if not row or row.is_archived or row.assigned_staff_id is not None or row.status != 'New':
                raise SystemExit('Only existing unassigned New synthetic requests may be assigned.')
            print('Candidate:', row.request_reference, row.subject)
            if input('Type ASSIGN to confirm this is synthetic: ') != 'ASSIGN':
                raise SystemExit('Cancelled.')
            rows.append(row)
        try:
            user = User(email=email, password_hash=generate_password_hash(password,method='scrypt'),role='staff',is_active=True,is_email_verified=True)
            p = StaffProfile(user=user,staff_id=staff_id,first_name='Synthetic',last_name='Staff',department_category=category)
            db.session.add(p); db.session.flush()
            for row in rows:
                row.assigned_staff_id=p.id
            db.session.commit()
        except Exception:
            db.session.rollback(); raise SystemExit('Provisioning failed; transaction rolled back.')
        print('Synthetic account created. Login still requires mailbox OTP. Assigned cases:',len(rows))

if __name__ == '__main__':
    main()
