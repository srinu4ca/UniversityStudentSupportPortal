"""Encrypt existing confidential fields in place; preserve schema and timestamps."""
import os
from alembic import op, context
from flask import current_app
from sqlalchemy import text
from services.encryption import encrypt_text, decrypt_text, PREFIX

revision = '30ad001a2026'
down_revision = '28ad001a2026'
branch_labels = None
depends_on = None


def upgrade():
    if context.is_offline_mode():
        raise RuntimeError('Encryption migration requires an online connection.')
    conn = op.get_bind()
    if conn.dialect.name != 'mssql':
        raise RuntimeError('SQL Server required.')
    database, server = conn.execute(text("SELECT DB_NAME(), CAST(SERVERPROPERTY('ServerName') AS NVARCHAR(128))")).one()
    allowed = {'UniversityStudentSupportPortal', 'UniversityStudentSupportPortal_Test'}
    expected = current_app.config.get('ENCRYPTION_DATABASE_NAME')
    expected_server = current_app.config.get('ENCRYPTION_DATABASE_SERVER')
    if database not in allowed or database != expected or not expected_server or server.casefold() != expected_server.casefold():
        raise RuntimeError('Unexpected database identity; migration blocked.')
    test_bootstrap = (current_app.testing and database == 'UniversityStudentSupportPortal_Test' and os.getenv('ALLOW_TEST_DB_MIGRATIONS') == '1')
    if not test_bootstrap and os.getenv('ALLOW_DATA_ENCRYPTION_MIGRATION') != '1':
        raise RuntimeError('Explicit encryption migration permission required.')
    for table, column in [('support_requests', 'description'), ('case_notes', 'note')]:
        field = f'{table}.{column}'
        # Fixed identifiers only. Exclusive locks retained until transaction ends.
        rows = conn.execute(text(f'SELECT id, CAST([{column}] AS NVARCHAR(MAX)) FROM dbo.[{table}] WITH (TABLOCKX, HOLDLOCK) ORDER BY id')).all()
        for row_id, plain in rows:
            if not isinstance(plain, str) or plain.startswith(PREFIX):
                raise RuntimeError('Unexpected existing confidential field; migration blocked.')
            encrypted = encrypt_text(plain, field)
            conn.execute(text(f'UPDATE dbo.[{table}] SET [{column}] = :cipher WHERE id = :id'), {'cipher': encrypted, 'id': row_id})
            stored = conn.execute(text(f'SELECT CAST([{column}] AS NVARCHAR(MAX)) FROM dbo.[{table}] WHERE id = :id'), {'id': row_id}).scalar_one()
            if decrypt_text(stored, field) != plain:
                raise RuntimeError('Confidential field migration verification failed.')


def downgrade():
    raise RuntimeError('Restore verified pre-encryption backup with matching source; automatic plaintext downgrade is disabled.')
