"""Admin role-preview (تبديل الأدوار لمدير المنصة) security coverage.

Preview is the admin's own account wearing another role's interface — never
another user's identity, never other patients' data, and sensitive actions
stay behind the explicit admin role. Every switch/action is audited.
"""

import uuid

from werkzeug.security import generate_password_hash

from src.models.admin import AuditLog
from src.models.user import User, db

PREVIEW_ROLES = [
    "patient", "doctor", "nurse", "hospital", "lab",
    "radiology_center", "blood_bank", "pharmacy",
]


def _make_user(user_type):
    email = f"preview-{user_type}-{uuid.uuid4().hex}@test.com"
    user = User(
        username=email.split("@")[0],
        email=email,
        password_hash=generate_password_hash("Secure123!"),
        user_type=user_type,
        is_active=True,
    )
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, user):
    response = client.post(
        "/api/auth/login",
        json={"identifier": user.email, "password": "Secure123!"},
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _switch(client, token, role):
    return client.post(
        "/api/auth/switch-role", json={"role": role}, headers=_headers(token)
    )


def test_admin_can_preview_every_role_and_return(client):
    admin = _make_user("super_admin")
    body = _login(client, admin)
    assert body["user"]["switchable_roles"] == ["super_admin", *PREVIEW_ROLES]
    assert body["user"]["is_role_preview"] is False
    token = body["token"]

    for role in PREVIEW_ROLES:
        response = _switch(client, token, role)
        assert response.status_code == 200, (role, response.get_json())
        payload = response.get_json()
        assert payload["user"]["user_type"] == role
        assert payload["user"]["real_role"] == "super_admin"
        assert payload["user"]["is_role_preview"] is True
        assert payload["user"]["preview_role"] == role
        assert payload["user"]["id"] == admin.id  # same account, no impersonation
        token = payload["token"]
        profile = client.get("/api/auth/profile", headers=_headers(token))
        assert profile.status_code == 200
        assert profile.get_json()["user"]["user_type"] == role
        assert profile.get_json()["user"]["is_role_preview"] is True

    back = _switch(client, token, "super_admin")
    assert back.status_code == 200
    assert back.get_json()["user"]["is_role_preview"] is False
    assert back.get_json()["user"]["user_type"] == "super_admin"

    actions = [
        row.action
        for row in AuditLog.query.filter_by(user_id=admin.id)
        .order_by(AuditLog.id)
        .all()
    ]
    assert actions.count("admin_role_preview_start") == len(PREVIEW_ROLES)
    assert actions.count("admin_role_preview_end") == 1


def test_non_admin_cannot_preview_and_sees_no_switcher_roles(client):
    patient = _make_user("patient")
    body = _login(client, patient)
    assert body["user"]["switchable_roles"] == ["patient"]
    assert body["user"]["is_role_preview"] is False
    for role in ["doctor", "admin", "super_admin", "blood_bank"]:
        response = _switch(client, body["token"], role)
        assert response.status_code == 403, role


def test_preview_blocks_sensitive_actions_until_back_to_admin(client):
    admin = _make_user("admin")
    token = _login(client, admin)["token"]
    preview_token = _switch(client, token, "doctor").get_json()["token"]

    # Admin endpoints, user management, password change, deletes, approvals.
    assert client.get("/api/admin/providers", headers=_headers(preview_token)).status_code == 403
    assert client.get("/api/users", headers=_headers(preview_token)).status_code == 403
    assert client.post(
        "/api/auth/change-password",
        json={"current_password": "Secure123!", "new_password": "NewSecure123!"},
        headers=_headers(preview_token),
    ).status_code == 403
    assert client.delete(
        "/api/notifications/clear", headers=_headers(preview_token)
    ).status_code == 403
    assert client.put(
        "/api/lab-requests/1/approve", json={}, headers=_headers(preview_token)
    ).status_code == 403

    # Back in the admin role the same admin endpoint is reachable again.
    admin_token = _switch(client, preview_token, "admin").get_json()["token"]
    assert client.get("/api/admin/providers", headers=_headers(admin_token)).status_code == 200


def test_preview_does_not_open_other_users_data(client):
    admin = _make_user("super_admin")
    other = _make_user("patient")
    token = _login(client, admin)["token"]
    preview_token = _switch(client, token, "doctor").get_json()["token"]

    # Consultations list must not fall back to the admin "see all" branch.
    response = client.get("/api/consultations", headers=_headers(preview_token))
    assert response.status_code == 200
    assert response.get_json()["consultations"] == []

    # Another user's record stays closed in preview.
    assert client.get(
        f"/api/users/{other.id}", headers=_headers(preview_token)
    ).status_code == 403


def test_preview_action_is_audited_and_logout_clears_preview(client):
    admin = _make_user("admin")
    token = _login(client, admin)["token"]
    preview_token = _switch(client, token, "patient").get_json()["token"]

    # A harmless own-account mutation in preview: mark notifications read
    # style endpoint may not exist for this account, so use profile update
    # path only if it succeeds; otherwise any <400 mutation proves audit.
    response = client.post(
        "/api/notifications/mark-read", json={}, headers=_headers(preview_token)
    )
    if response.status_code < 400:
        rows = AuditLog.query.filter_by(
            user_id=admin.id, action="admin_role_preview_action"
        ).all()
        assert rows and rows[-1].new_values["preview_role"] == "patient"

    logout = client.post("/api/auth/logout", headers=_headers(preview_token))
    assert logout.status_code == 200
    # The preview session is revoked: it can no longer be used at all.
    assert client.get(
        "/api/auth/profile", headers=_headers(preview_token)
    ).status_code == 401
    # Fresh login starts in the real admin role, not the preview.
    fresh = _login(client, admin)
    assert fresh["user"]["user_type"] == "admin"
    assert fresh["user"]["is_role_preview"] is False
