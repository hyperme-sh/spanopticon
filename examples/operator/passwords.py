"""Password verifiers shared by the local TEST issuer and its fixture tools."""

import hashlib
import hmac
import re
import secrets

VERIFIER = re.compile(r"pbkdf2-sha256\$([a-f0-9]{32})\$([a-f0-9]{64})")


def _derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password, salt, 600_000)


def hash_password(password):
    password = password.encode()
    if not 1 <= len(password) <= 1024:
        raise ValueError("Expected a bounded password")
    salt = secrets.token_bytes(16)
    return f"pbkdf2-sha256${salt.hex()}${_derive(password, salt).hex()}"


def verify_password(password, encoded):
    match = VERIFIER.fullmatch(encoded) if isinstance(encoded, str) else None
    if match is None or not 1 <= len(password) <= 1024:
        return False
    try:
        password = password.encode()
    except UnicodeError:
        return False
    if len(password) > 1024:
        return False
    salt, expected = (bytes.fromhex(value) for value in match.groups())
    return hmac.compare_digest(_derive(password, salt), expected)
