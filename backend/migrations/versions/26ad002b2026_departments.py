"""Link staff departments to existing support categories."""
from alembic import op
import sqlalchemy as sa
revision = '26ad002b2026'
down_revision = '26ad001a2026'
branch_labels = None
depends_on = None

def upgrade():
    conn=op.get_bind()
    categories={}
    for row in conn.execute(sa.text('SELECT id,name FROM support_categories')).mappings():
        key=row['name'].strip().casefold()
        if key in categories: raise RuntimeError('Ambiguous category names')
        categories[key]=row['id']
    aliases={'academic and learning support':'academic','student wellbeing and welfare':'wellbeing','student wellbeing':'wellbeing'}
    mapping=[]
    for row in conn.execute(sa.text('SELECT id,department FROM staff_profiles')).mappings():
        key=(row['department'] or '').strip().casefold()
        key=aliases.get(key,key)
        if key not in categories: raise RuntimeError('Unmapped staff department; migration stopped')
        mapping.append({'pid':row['id'],'cid':categories[key]})
    op.add_column('staff_profiles',sa.Column('department_id',sa.Integer(),nullable=True))
    for values in mapping:
        conn.execute(sa.text('UPDATE staff_profiles SET department_id=:cid WHERE id=:pid'),values)
    op.alter_column('staff_profiles','department_id',existing_type=sa.Integer(),nullable=False)
    op.create_foreign_key('fk_staff_department','staff_profiles','support_categories',['department_id'],['id'])
    op.create_index('ix_staff_profiles_department_id','staff_profiles',['department_id'])
    op.drop_column('staff_profiles','department')

def downgrade():
    raise RuntimeError('Restore verified pre-migration backup to recover original department text.')
