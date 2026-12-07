"""Versioned authenticated encryption for selected confidential fields."""
import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

PREFIX = 'v1:'
FIELDS = frozenset({'support_requests.description', 'case_notes.note'})


class EncryptionError(SQLAlchemyError):
    """Generic failure; never include plaintext, ciphertext or keys."""


def decode_key(value):
    try:
        key = base64.b64decode(value, validate=True)
        if len(key) != 32:
            raise ValueError()
        return key
    except (TypeError, ValueError, binascii.Error):
        raise EncryptionError('Invalid data encryption key configuration.') from None


def _cipher(field):
    key = current_app.config.get('DATA_ENCRYPTION_KEY_BYTES')
    if field not in FIELDS or not isinstance(key, bytes) or len(key) != 32:
        raise EncryptionError('Data encryption configuration unavailable.')
    return AESGCM(key), ('USSP:v1:' + field).encode('ascii')


def encrypt_text(value, field):
    cipher, aad = _cipher(field)
    if not isinstance(value, str):
        raise EncryptionError('Invalid confidential field.')
    try:
        nonce = os.urandom(12)
        encrypted = cipher.encrypt(nonce, value.encode('utf-8'), aad)
        return PREFIX + base64.b64encode(nonce + encrypted).decode('ascii')
    except (ValueError, UnicodeError, OverflowError):
        raise EncryptionError('Confidential field encryption failed.') from None


def decrypt_text(value, field):
    cipher, aad = _cipher(field)
    try:
        if not isinstance(value, str) or not value.startswith(PREFIX):
            raise ValueError()
        raw = base64.b64decode(value[len(PREFIX):], validate=True)
        if len(raw) < 28:
            raise ValueError()
        return cipher.decrypt(raw[:12], raw[12:], aad).decode('utf-8')
    except (ValueError, UnicodeError, InvalidTag, binascii.Error):
        raise EncryptionError('Confidential field authentication failed.') from None
