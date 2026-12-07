"""Add password recovery OTPs and session revocation versions."""
from alembic import op
import sqlalchemy as sa

revision = "31ad001a2026"
down_revision = "30ad001a2026"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("auth_version", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.drop_constraint("ck_email_otps_purpose", "email_otps", type_="check")
    op.create_check_constraint(
        "ck_email_otps_purpose", "email_otps",
        "purpose IN ('registration', 'login', 'password_reset')",
    )


def downgrade():
    op.execute("DELETE FROM email_otps WHERE purpose = 'password_reset'")
    op.drop_constraint("ck_email_otps_purpose", "email_otps", type_="check")
    op.create_check_constraint(
        "ck_email_otps_purpose", "email_otps", "purpose IN ('registration', 'login')",
    )
    op.drop_column("users", "auth_version")
