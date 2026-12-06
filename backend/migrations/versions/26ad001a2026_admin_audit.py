"""Add Admin profiles and metadata audit records."""
from alembic import op
import sqlalchemy as sa
revision = '26ad001a2026'
down_revision = '5a67dac1aabe'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('admin_profiles', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, unique=True),
        sa.Column('admin_id', sa.Unicode(50), nullable=False, unique=True),
        sa.Column('first_name', sa.Unicode(100), nullable=False),
        sa.Column('last_name', sa.Unicode(100), nullable=False),
        sa.Column('department', sa.Unicode(150), nullable=False))
    op.create_table('audit_logs', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('actor_id', sa.Integer()), sa.Column('actor_role', sa.String(20)),
        sa.Column('event', sa.String(50), nullable=False), sa.Column('target_type', sa.String(30), nullable=False),
        sa.Column('target_id', sa.Unicode(100)), sa.Column('outcome', sa.String(20), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))

def downgrade():
    op.drop_table('audit_logs')
    op.drop_table('admin_profiles')
