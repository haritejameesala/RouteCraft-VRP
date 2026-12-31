import uuid

import jwt
from pwdlib import PasswordHash

from app.auth import _issue_token
from app.core.config import get_settings
from app.models import User
from app.schemas import AuthRegisterRequest


def test_password_hash_verifies_without_storing_plaintext():
    hasher = PasswordHash.recommended()
    encoded = hasher.hash("routecraft-strong-password")
    assert encoded != "routecraft-strong-password"
    assert hasher.verify("routecraft-strong-password", encoded)
    assert not hasher.verify("wrong-password", encoded)


def test_access_token_contains_user_subject_and_expiration():
    user = User(id=uuid.uuid4(), email="planner@example.com", password_hash="not-used")
    token = _issue_token(user)
    payload = jwt.decode(token, get_settings().jwt_secret_key, algorithms=["HS256"])
    assert payload["sub"] == str(user.id)
    assert "exp" in payload


def test_registration_requires_a_long_password():
    try:
        AuthRegisterRequest(email="planner@example.com", password="short")
    except Exception as exc:
        assert "12" in str(exc)
    else:
        raise AssertionError("Expected a short password to be rejected")
