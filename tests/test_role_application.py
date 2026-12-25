"""Regression coverage for professional role applications."""

import io
import uuid

import pytest

from src.models.notification import Notification
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.professional import ProfessionalRoleRequest, Role, UserRole
from src.models.provider import ProviderRegistration
from src.models.user import User


def _register_patient(client):
    email = f"role-application-{uuid.uuid4().hex}@test.com"
    response = client.post(
        "/api/auth/register",
        json={
            "first_name": "Role",
            "last_name": "Applicant",
            "email": email,
            "password": "Secure123!",
            "date_of_birth": "1990-01-01",
            "gender": "other",
            "national_id": f"9{uuid.uuid4().int % 10**13:013d}",
            "user_type": "patient", "terms_version": CURRENT_TERMS_VERSION,
        },
    )
    assert response.status_code == 201
    return response.get_json()["token"], User.query.filter_by(email=email).one()


class _FakeStorage:
    is_configured = True

    def upload_file(self, data, filename=None, content_type=None,
                    prefix="uploads"):
        return {"key": f"{prefix}/{uuid.uuid4().hex}", "size": len(data),
                "content_type": content_type, "sha256": "a" * 64}


@pytest.fixture(autouse=True)
def _fake_storage(monkeypatch):
    fake = _FakeStorage()
    monkeypatch.setattr(
        "src.services.provider_documents.get_storage_service", lambda: fake)
    monkeypatch.setattr(
        "src.services.storage_service.get_storage_service", lambda: fake)


def _role_application_payload():
    # مستندات اعتماد إلزامية (بند 4): ترخيص + وجه/ظهر بطاقة
    return {
        "role": "doctor",
        "full_name": "Role Applicant",
        "qualification": "MBBS",
        "specialization": "Internal Medicine",
        "address": "1 Test Street",
        "city": "Cairo",
        "doc_license": (io.BytesIO(b"\xff\xd8\xff" + b"x" * 50), "l.jpg"),
        "doc_id_front": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"x" * 50), "f.png"),
        "doc_id_back": (io.BytesIO(b"%PDF-1.4\n" + b"x" * 50), "b.pdf"),
    }


def test_apply_role_creates_pending_workflow_and_system_notification(client):
    token, user = _register_patient(client)

    response = client.post(
        "/api/auth/apply-role",
        data=_role_application_payload(),
        content_type="multipart/form-data",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    body = response.get_json()
    assert body["message"] == "تم إرسال طلبك بنجاح. سيظل حساب المريض متاحاً حتى اعتماد الدور."
    assert body["request"]["requested_role"] == "doctor"
    assert body["request"]["status"] == "PENDING_APPROVAL"

    role = Role.query.filter_by(name="doctor").one()
    user_role = UserRole.query.filter_by(user_id=user.id, role_id=role.id).one()
    assert user_role.status == "PENDING_APPROVAL"

    request_row = ProfessionalRoleRequest.query.filter_by(
        user_id=user.id, requested_role="doctor"
    ).one()
    assert "license_number" not in request_row.credentials
    assert request_row.documents == {"provider_documents": True}

    provider = ProviderRegistration.query.filter_by(user_id=user.id).one()
    assert provider.provider_type == "doctor"
    assert provider.status == "pending"

    notification = Notification.query.filter_by(user_id=user.id).one()
    assert notification.title == "تم استلام طلب الدور المهني"
    assert notification.type == "system"
    assert notification.reference_id is None
    assert notification.reference_type is None

    notifications_response = client.get(
        "/api/notifications",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert notifications_response.status_code == 200
    assert notifications_response.get_json()["notifications"] == [notification.to_dict()]


def test_apply_role_rejects_duplicate_pending_request(client):
    token, user = _register_patient(client)
    headers = {"Authorization": f"Bearer {token}"}

    first_response = client.post(
        "/api/auth/apply-role",
        data=_role_application_payload(),
        content_type="multipart/form-data",
        headers=headers,
    )
    assert first_response.status_code == 201

    duplicate_response = client.post(
        "/api/auth/apply-role",
        data=_role_application_payload(),
        content_type="multipart/form-data",
        headers=headers,
    )

    assert duplicate_response.status_code == 409
    assert "يوجد طلب قيد المراجعة لهذا الدور" in duplicate_response.get_json()["message"]
    assert ProfessionalRoleRequest.query.filter_by(
        user_id=user.id, requested_role="doctor"
    ).count() == 1
    assert Notification.query.filter_by(user_id=user.id).count() == 1