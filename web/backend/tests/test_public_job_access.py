import hashlib
from types import SimpleNamespace

from app.api import _job_access_allowed


def test_anonymous_job_access_requires_matching_capability():
    token = "test-public-capability-token"
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    job = SimpleNamespace(user_id=None, public_access_token_hash=digest)

    assert _job_access_allowed(job, None, token) is True
    assert _job_access_allowed(job, None, "wrong-token") is False
    assert _job_access_allowed(job, None, None) is False


def test_authenticated_owner_can_access_owned_job_without_public_token():
    owner_id = "owner-id"
    job = SimpleNamespace(user_id=owner_id, public_access_token_hash=None)
    user = SimpleNamespace(id=owner_id)

    assert _job_access_allowed(job, user, None) is True
    assert _job_access_allowed(job, SimpleNamespace(id="other-user"), None) is False
