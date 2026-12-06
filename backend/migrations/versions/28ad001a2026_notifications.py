"""Add persistent Student notifications without backfill."""
from alembic import op
import sqlalchemy as sa
revision = "28ad001a2026"
down_revision = "26ad002b2026"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("student_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_profile_id", sa.Integer(), sa.ForeignKey("student_profiles.id"), nullable=False),
        sa.Column("support_request_id", sa.Integer(), sa.ForeignKey("support_requests.id"), nullable=False),
        sa.Column("notification_type", sa.String(50), nullable=False),
        sa.Column("title", sa.Unicode(150), nullable=False),
        sa.Column("message", sa.Unicode(500), nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime()),
        sa.CheckConstraint("(is_read = 0 AND read_at IS NULL) OR (is_read = 1 AND read_at IS NOT NULL)", name="ck_notification_read"))
    op.create_index("ix_notification_student_read_id", "student_notifications", ["student_profile_id", "is_read", "id"])
    op.create_index("ix_notification_request", "student_notifications", ["support_request_id"])

def downgrade():
    raise RuntimeError("Restore the pre-migration backup; downgrade would delete notifications.")
