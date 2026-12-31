import asyncio
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.main import app
from app.models import IngestionJob


def test_authentication_and_user_scoped_job_access():
    email_one = "routecraft-" + uuid.uuid4().hex + "@example.com"
    email_two = "routecraft-" + uuid.uuid4().hex + "@example.com"
    password = "unit-test-password-1234"
    job_id = uuid.uuid4()

    with TestClient(app) as client:
        anonymous = client.get("/api/v1/jobs/" + str(uuid.uuid4()))
        assert anonymous.status_code == 401

        registered_one = client.post(
            "/api/v1/auth/register",
            json={"email": email_one, "password": password},
        )
        assert registered_one.status_code == 201
        user_one = registered_one.json()["user"]
        headers_one = {"Authorization": "Bearer " + registered_one.json()["access_token"]}

        registered_two = client.post(
            "/api/v1/auth/register",
            json={"email": email_two, "password": password},
        )
        assert registered_two.status_code == 201
        headers_two = {"Authorization": "Bearer " + registered_two.json()["access_token"]}

        profile = client.get("/api/v1/auth/me", headers=headers_one)
        assert profile.status_code == 200
        assert profile.json()["email"] == email_one

        login = client.post(
            "/api/v1/auth/login",
            json={"email": email_one, "password": password},
        )
        assert login.status_code == 200
        assert login.json()["user"]["id"] == user_one["id"]

        invalid_login = client.post(
            "/api/v1/auth/login",
            json={"email": email_one, "password": "incorrect-test-password"},
        )
        assert invalid_login.status_code == 401

        async def insert_private_job():
            engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            async with sessions() as session:
                session.add(
                    IngestionJob(
                        id=job_id,
                        user_id=uuid.UUID(user_one["id"]),
                        request_hash=uuid.uuid4().hex,
                        request_payload={"test": True},
                    )
                )
                await session.commit()
            await engine.dispose()

        asyncio.run(insert_private_job())

        owner_result = client.get("/api/v1/jobs/" + str(job_id), headers=headers_one)
        other_user_result = client.get("/api/v1/jobs/" + str(job_id), headers=headers_two)
        assert owner_result.status_code == 200
        assert other_user_result.status_code == 404
