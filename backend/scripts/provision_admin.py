"""One-time local operator provisioning; no public Admin registration."""
import argparse
from getpass import getpass
from sqlalchemy import select, text
from app import app
from extensions import db
from models import User, AdminProfile
from routes.admin import clean, password_hash, lock
from services.audit import record
import re

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('email','admin-id','first-name','last-name','department','server'):
        parser.add_argument('--'+key,required=True)
    args=parser.parse_args()
    with app.app_context():
        database,server=db.session.execute(text("SELECT DB_NAME(), CONVERT(nvarchar(128), SERVERPROPERTY('ServerName'))")).one()
        if database!='UniversityStudentSupportPortal' or server.casefold()!=args.server.casefold(): raise SystemExit('Unexpected database identity; cancelled.')
        print(server,database)
        if input('Type PROVISION ADMIN to confirm controlled mailbox and local database: ')!='PROVISION ADMIN': raise SystemExit('Cancelled.')
        try:
            email=clean(args.email,255).lower()
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise ValueError()
            p=getpass('New portal password: ')
            if p!=getpass('Confirm password: '): raise ValueError()
            hashed=password_hash(p)
            if db.session.scalar(lock(select(User).where(User.role=='admin'),User)) or db.session.scalar(select(User).where(User.email==email)): raise ValueError()
            u=User(email=email,password_hash=hashed,role='admin',is_active=True,is_email_verified=False)
            db.session.add(u); db.session.flush()
            db.session.add(AdminProfile(user_id=u.id,admin_id=clean(args.admin_id,50),first_name=clean(args.first_name,100),last_name=clean(args.last_name,100),department=clean(args.department,150)))
            record('admin_provisioned','user',u.id); db.session.commit()
        except Exception:
            db.session.rollback(); raise SystemExit('Provisioning failed; no changes committed.')
        print('Admin created. First successful login OTP verifies mailbox.')
if __name__=='__main__': main()
