from app.worker import CLAIM_SQL, RECOVER_SQL


def test_worker_claims_only_optimization_jobs():
    sql = str(CLAIM_SQL)
    assert "job_type = 'optimize'" in sql
    assert "FOR UPDATE SKIP LOCKED" in sql


def test_expired_leases_are_recovered_with_bounded_attempts():
    sql = str(RECOVER_SQL)
    assert "lease_expires_at < now()" in sql
    assert "attempts >= max_attempts" in sql
