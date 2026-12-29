import uuid

from fastapi.testclient import TestClient

from app.main import app


def test_authentication_registers_logs_in_and_protects_planning_endpoints():
    email = "routecraft-" + uuid.uuid4().hex + "@example.com"
    password = "correct-horse-battery-staple"

    with TestClient(app) as client:
        anonymous = client.get("/api/v1/jobs/" + str(uuid.uuid4()))
        assert anonymous.status_code == 401

        registered = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password},
        )
        assert registered.status_code == 201
        token = registered.json()["access_token"]
        headers = {"Authorization": "Bearer " + token}

        profile = client.get("/api/v1/auth/me", headers=headers)
        assert profile.status_code == 200
        assert profile.json()["email"] == email

        login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert login.status_code == 200
        assert login.json()["user"]["id"] == profile.json()["id"]

        invalid_login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "incorrect-password"},
        )
        assert invalid_login.status_code == 401
