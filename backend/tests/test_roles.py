"""Roles must come from metadata that users cannot edit themselves."""

import pytest
from fastapi.security import HTTPAuthorizationCredentials

from app.core import security


def _signed_in_as(monkeypatch, **metadata):
    async def fake_verify(_token: str) -> dict:
        return {"id": "11111111-1111-1111-1111-111111111111", "email": "s@example.com", **metadata}

    monkeypatch.setattr(security, "verify_supabase_token", fake_verify)


CREDENTIALS = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")


@pytest.mark.parametrize(
    ("metadata", "role"),
    [
        ({"app_metadata": {"app_role": "admin"}}, "admin"),
        ({"user_metadata": {"app_role": "super_admin"}}, "student"),
        ({"app_metadata": {}, "user_metadata": {"app_role": "admin"}}, "student"),
        ({"app_metadata": None}, "student"),
    ],
)
async def test_role_comes_from_app_metadata_only(monkeypatch, metadata, role):
    _signed_in_as(monkeypatch, **metadata)
    assert (await security.get_current_user(CREDENTIALS)).app_role == role


async def test_self_assigned_admin_is_refused(monkeypatch, client):
    _signed_in_as(monkeypatch, user_metadata={"app_role": "admin"})
    response = await client.get("/api/v1/admin/jobs", headers={"Authorization": "Bearer token"})
    assert response.status_code == 403
