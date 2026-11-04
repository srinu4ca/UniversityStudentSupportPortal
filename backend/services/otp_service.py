import hashlib
import hmac
import os
import secrets


def generate_otp():
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(user_id, otp_id, otp_code):
    secret_key = os.environ["OTP_SECRET_KEY"].encode("utf-8")

    message = f"{user_id}:{otp_id}:{otp_code}".encode("utf-8")

    return hmac.new(
        secret_key,
        message,
        hashlib.sha256
    ).hexdigest()


def verify_otp_hash(user_id, otp_id, otp_code, stored_hash):
    expected_hash = hash_otp(user_id, otp_id, otp_code)

    return hmac.compare_digest(expected_hash, stored_hash)