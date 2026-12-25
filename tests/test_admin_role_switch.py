"""Admin full role switching (تبديل الأدوار لمدير المنصة كحساب كامل).

Not a preview: each switched role is the admin's own approved role record
with that role's permissions. Unpublished facility/doctor records never
show publicly; platform administration still requires the admin role.
"""

import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.admin import AuditLog
from src.models.doctor import Doctor, DoctorAvailability
from src.models.drugs import Drug, PharmacyDrug, ensure_drug_tables
from src.models.lab_radiology import LabRequest
from src.models.patient import Patient
from src.models.professional import NurseProfile
from src.models.provider import ProviderRegistration
from src.models.user import User, db

SWITCH_ROLES = [
    "patient", "doctor", "nurse", "hospital", "lab",
    "radiology_center", "blood_bank", "pharmacy",
]


def _make_user(user_type):
    email = f"switch-{user_type}-{uuid.uuid4().hex}@test.com"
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


def test_admin_switches_to_full_role_accounts_and_back(client):
    admin = _make_user("super_admin")
    body = _login(client, admin)
    assert body["user"]["switchable_roles"] == ["super_admin", *SWITCH_ROLES]
    assert body["user"]["is_role_switched"] is False
    token = body["token"]

    for role in SWITCH_ROLES:
        response = _switch(client, token, role)
        assert response.status_code == 200, (role, response.get_json())
        payload = response.get_json()
        assert payload["user"]["user_type"] == role
        assert payload["user"]["real_role"] == "super_admin"
        assert payload["user"]["is_role_switched"] is True
        assert payload["user"]["switched_role"] == role
        assert payload["user"]["id"] == admin.id  # own account, no impersonation
        token = payload["token"]
        profile = client.get("/api/auth/profile", headers=_headers(token))
        assert profile.status_code == 200
        assert profile.get_json()["user"]["user_type"] == role

    # Own approved record per role was created/linked.
    patient_record = Patient.query.filter_by(user_id=admin.id).first()
    assert patient_record
    # Postgres patients.gender is VARCHAR(10); SQLite ignores the length,
    # so pin it here — 'unspecified' broke admin->patient in production.
    assert len(patient_record.gender) <= 10
    doctor = Doctor.query.filter_by(user_id=admin.id).first()
    assert doctor and doctor.is_verified and doctor.is_active
    nurse = NurseProfile.query.filter_by(user_id=admin.id).first()
    assert nurse and nurse.is_active
    for provider_type in ("hospital", "lab", "radiology_center", "blood_bank", "pharmacy"):
        reg = ProviderRegistration.query.filter_by(
            user_id=admin.id, provider_type=provider_type).first()
        assert reg and reg.status == "approved", provider_type
        assert reg.details["admin_role_account"] is True
        assert reg.details["published"] is False

    back = _switch(client, token, "super_admin")
    assert back.status_code == 200
    assert back.get_json()["user"]["is_role_switched"] is False
    assert back.get_json()["user"]["user_type"] == "super_admin"

    actions = [
        row.action
        for row in AuditLog.query.filter_by(user_id=admin.id)
        .order_by(AuditLog.id)
        .all()
    ]
    assert actions.count("admin_role_switch_start") == len(SWITCH_ROLES)
    assert actions.count("admin_role_switch_end") == 1


def test_non_admin_cannot_switch_and_sees_no_switcher_roles(client):
    patient = _make_user("patient")
    body = _login(client, patient)
    assert body["user"]["switchable_roles"] == ["patient"]
    assert body["user"]["is_role_switched"] is False
    for role in ["doctor", "admin", "super_admin", "blood_bank", "lab"]:
        response = _switch(client, body["token"], role)
        assert response.status_code == 403, role


def test_switched_lab_acts_fully_but_platform_admin_stays_admin_only(client):
    admin = _make_user("admin")
    token = _login(client, admin)["token"]
    lab_token = _switch(client, token, "lab").get_json()["token"]
    reg = ProviderRegistration.query.filter_by(
        user_id=admin.id, provider_type="lab").first()

    # A patient request addressed to the admin's own lab center.
    patient_user = _make_user("patient")
    patient = Patient(
        user_id=patient_user.id, first_name="مريض", last_name="تجريبي",
        date_of_birth=datetime.date(1990, 1, 1), gender="male",
        national_id=f"NID-{uuid.uuid4().hex[:12]}", phone="01000000002",
        email=patient_user.email,
    )
    db.session.add(patient)
    db.session.flush()
    lab_req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="صورة دم", lab_center_name=reg.legal_name, status="requested",
        provider_registration_id=reg.id,
    )
    db.session.add(lab_req)
    db.session.commit()

    listed = client.get("/api/lab-requests", headers=_headers(lab_token))
    assert listed.status_code == 200
    assert any(item["id"] == lab_req.id for item in listed.get_json())

    # Role action previously blocked in preview: approve works now.
    approved = client.put(
        f"/api/lab-requests/{lab_req.id}/approve", json={},
        headers=_headers(lab_token))
    assert approved.status_code == 200, approved.get_json()
    db.session.refresh(lab_req)
    assert lab_req.status == "approved"

    # Platform administration still requires returning to the admin role.
    assert client.get("/api/admin/providers", headers=_headers(lab_token)).status_code == 403
    assert client.get("/api/users", headers=_headers(lab_token)).status_code == 403
    admin_token = _switch(client, lab_token, "admin").get_json()["token"]
    assert client.get("/api/admin/providers", headers=_headers(admin_token)).status_code == 200


def test_unpublished_admin_records_hidden_publicly_until_published(client):
    admin = _make_user("super_admin")
    token = _login(client, admin)["token"]

    pharmacy_token = _switch(client, token, "pharmacy").get_json()["token"]
    reg = ProviderRegistration.query.filter_by(
        user_id=admin.id, provider_type="pharmacy").first()
    listed = client.get(
        "/api/pharmacies/providers", headers=_headers(pharmacy_token))
    assert listed.status_code == 200
    assert all(item["id"] != reg.id for item in listed.get_json())

    # Publishing requires real contact data first.
    denied = client.put(
        "/api/auth/role-profile/publish", json={"published": True},
        headers=_headers(pharmacy_token))
    assert denied.status_code == 400
    # بوابة الاستكمال (خيار ب): مدينة + عنصر متاح فوق الهاتف/العنوان
    reg.phone = "01000000003"
    reg.address = "شارع حقيقي 1"
    reg.city = "القاهرة"
    ensure_drug_tables()
    drug = Drug(name_ar="دواء اختبار", name_en="TestDrug",
                dedupe_key="switch-" + uuid.uuid4().hex)
    db.session.add(drug)
    db.session.flush()
    db.session.add(PharmacyDrug(
        pharmacy_user_id=admin.id, provider_registration_id=reg.id,
        drug_id=drug.id, price_egp=10, is_available=True))
    db.session.commit()
    published = client.put(
        "/api/auth/role-profile/publish", json={"published": True},
        headers=_headers(pharmacy_token))
    assert published.status_code == 200, published.get_json()
    listed = client.get(
        "/api/pharmacies/providers", headers=_headers(pharmacy_token))
    assert any(item["id"] == reg.id for item in listed.get_json())

    # Doctor record hidden from public list until real license published.
    doctor_token = _switch(client, pharmacy_token, "doctor").get_json()["token"]
    doctor = Doctor.query.filter_by(user_id=admin.id).first()
    public = client.get("/api/doctors?per_page=50")
    assert all(item["id"] != doctor.id for item in public.get_json()["doctors"])
    denied = client.put(
        "/api/auth/role-profile/publish", json={"published": True},
        headers=_headers(doctor_token))
    assert denied.status_code == 400
    assert denied.get_json()["missing"]
    # استكمال بيانات الطبيب: هاتف/عنوان/جدول/رسوم فوق الترخيص
    import datetime as _dt
    doctor.phone = "01000000004"
    doctor.clinic_address = "عيادة حقيقية — القاهرة"
    doctor.consultation_fee = 200
    db.session.add(DoctorAvailability(
        doctor_id=doctor.id, day_of_week=0,
        start_time=_dt.time(10, 0), end_time=_dt.time(14, 0),
        is_available=True))
    db.session.commit()
    published = client.put(
        "/api/auth/role-profile/publish",
        json={"published": True, "license_number": f"LIC-{uuid.uuid4().hex[:8]}"},
        headers=_headers(doctor_token))
    assert published.status_code == 200, published.get_json()
    public = client.get("/api/doctors?per_page=50")
    assert any(item["id"] == doctor.id for item in public.get_json()["doctors"])


def test_switched_action_audited_and_logout_clears_role(client):
    admin = _make_user("admin")
    token = _login(client, admin)["token"]
    switched_token = _switch(client, token, "patient").get_json()["token"]

    response = client.post(
        "/api/notifications/mark-read", json={}, headers=_headers(switched_token)
    )
    if response.status_code < 400:
        rows = AuditLog.query.filter_by(
            user_id=admin.id, action="admin_role_switch_action"
        ).all()
        assert rows and rows[-1].new_values["switched_role"] == "patient"

    logout = client.post("/api/auth/logout", headers=_headers(switched_token))
    assert logout.status_code == 200
    assert client.get(
        "/api/auth/profile", headers=_headers(switched_token)
    ).status_code == 401
    fresh = _login(client, admin)
    assert fresh["user"]["user_type"] == "admin"
    assert fresh["user"]["is_role_switched"] is False
