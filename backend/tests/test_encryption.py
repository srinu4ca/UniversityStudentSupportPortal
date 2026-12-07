"""Synthetic cryptographic unit checks; no database connection required."""
import os
import base64
import pytest
from flask import Flask
from services.encryption import encrypt_text, decrypt_text, decode_key, EncryptionError

FIELD = 'support_requests.description'


def test_authenticated_encryption():
    app = Flask(__name__)
    app.config['DATA_ENCRYPTION_KEY_BYTES'] = os.urandom(32)
    with app.app_context():
        plain = 'Synthetic confidential text — café 🔒' * 100
        first = encrypt_text(plain, FIELD)
        second = encrypt_text(plain, FIELD)
        assert first != second and plain not in first
        assert decrypt_text(first, FIELD) == plain
        raw = bytearray(base64.b64decode(first[3:]))
        raw[-1] ^= 1
        with pytest.raises(EncryptionError):
            decrypt_text('v1:' + base64.b64encode(raw).decode(), FIELD)
        with pytest.raises(EncryptionError):
            decrypt_text(first, 'case_notes.note')
        with pytest.raises(EncryptionError):
            decrypt_text(plain, FIELD)
        app.config['DATA_ENCRYPTION_KEY_BYTES'] = os.urandom(32)
        with pytest.raises(EncryptionError):
            decrypt_text(first, FIELD)
        app.config.pop('DATA_ENCRYPTION_KEY_BYTES')
        with pytest.raises(EncryptionError):
            encrypt_text(plain, FIELD)


def test_key_validation():
    key = os.urandom(32)
    assert decode_key(base64.b64encode(key).decode()) == key
    for invalid in (None, '', 'not base64', base64.b64encode(b'short').decode()):
        with pytest.raises(EncryptionError):
            decode_key(invalid)
