"""Add OTP purpose for registration and login

Revision ID: 48b3b82213c0
Revises: f686cb518452
Create Date: 2026-11-02 02:57:22.076086

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '48b3b82213c0'
down_revision = 'f686cb518452'
branch_labels = None
depends_on = None



def upgrade():
    with op.batch_alter_table('email_otps', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'purpose',
                sa.String(length=20),
                server_default='registration',
                nullable=False
            )
        )

        batch_op.create_check_constraint(
            'ck_email_otps_purpose',
            "purpose IN ('registration', 'login')"
        )


def downgrade():
    with op.batch_alter_table('email_otps', schema=None) as batch_op:
        batch_op.drop_constraint(
            'ck_email_otps_purpose',
            type_='check'
        )

        batch_op.drop_column('purpose')

