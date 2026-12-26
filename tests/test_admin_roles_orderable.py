"""أدوار المدير مرحلتا 1-2 (خيار ب): تعريف «قابل للطلب» واحد.

اختبار ثلاثي لكل بند: صحيح (المسار المقبول ينجح) / مرفوض
(قفل برسالة واحدة والدليل تواصل فقط) / API مباشر (تجاوز الواجهة
يرفضه الخادم بنفس القاعدة ولا صف يُنشأ).
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.doctor import Doctor, DoctorAvailability
from src.models.drugs import Drug, PharmacyDrug, ensure_drug_tables
from src.models.lab_imaging import LabTestCatalog
from src.models.lab_radiology import LabRequest
from src.models.medication import PharmacyOrder
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.provider_foundation import (
    HospitalProviderDepartment, ProviderAuditLog, ProviderService,
    ensure_provider_foundation_tables)
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.orderable import (
    DIRECTORY_CONTACT_ONLY_AR, LOCK_MESSAGE_AR, orderable_providers,
    orderable_state)


def _user(user_type):
    email = f"ord-{uuid.uuid4().hex}@test.com"
    user = User(username=email.split("@")[0], email=email,
                password_hash=generate_password_hash("Secure123!"),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {"Authorization": f"Bearer {token}"}


def _patient():
    user, headers = _user("patient")
    patient = Patient(
        user_id=user.id, first_name="مريض", last_name="اختبار",
        gender="male", national_id="2" + uuid.uuid4().hex[:13],
        phone="01000000002", email=user.email)
    db.session.add(patient)
    db.session.commit()
    return user, patient, headers


def _reg(user, provider_type, name, details=None, status="approved",
         phone="01000000001", city="القاهرة", address="شارع حقيقي 1"):
    reg = ProviderRegistration(
        user_id=user.id, provider_type=provider_type, legal_name=name,
        license_number="LIC-" + uuid.uuid4().hex[:8], phone=phone,
        address=address, city=city, status=status,
        details=details or {})
    db.session.add(reg)
    db.session.commit()
    return reg


def _drug_for(reg, price=50):
    ensure_drug_tables()
    drug = Drug(name_ar="دواء قابل للطلب", name_en="OrderableDrug",
                dedupe_key="ord-" + uuid.uuid4().hex)
    db.session.add(drug)
    db.session.flush()
    db.session.add(PharmacyDrug(
        pharmacy_user_id=reg.user_id, provider_registration_id=reg.id,
        drug_id=drug.id, price_egp=price, is_available=True))
    db.session.commit()
    return drug


def _admin_with_role(client, role):
    admin, _ = _user("super_admin")
    login = client.post("/api/auth/login", json={
        "identifier": admin.email, "password": "Secure123!"})
    assert login.status_code == 200, login.get_json()
    token = login.get_json()["token"]
    switched = client.post(
        "/api/auth/switch-role", json={"role": role},
        headers={"Authorization": f"Bearer {token}"})
    assert switched.status_code == 200, switched.get_json()
    return admin, {"Authorization": f"Bearer {switched.get_json()['token']}"}


# ── صحيح: جهة مؤهلة تظهر ويصلها الطلب في صندوقها ─────────────
def test_orderable_pharmacy_appears_and_receives_order(client):
    _, _, headers = _patient()
    pharm_user, pharm_headers = _user("pharmacy")
    reg = _reg(pharm_user, "pharmacy", "صيدلية قابلة للطلب")
    drug = _drug_for(reg)

    assert orderable_state(pharm_user.id, "pharmacy")["orderable"]
    listed = client.get(
        f"/api/orders/providers/pharmacy?item_ids={drug.id}",
        headers=headers)
    assert listed.status_code == 200
    body = listed.get_json()
    assert any(p["registration_id"] == reg.id
               for p in body["providers"])
    assert body["directory_note_ar"] == DIRECTORY_CONTACT_ONLY_AR
    assert body["registered_label_ar"]

    availability = client.get(
        "/api/orders/availability", headers=headers).get_json()
    assert availability["services"]["pharmacy"]["available"] is True
    assert availability["services"]["pharmacy"][
        "providers_count"] == len(
            orderable_providers("pharmacy")["providers"])

    created = client.post("/api/orders/pharmacy", headers=headers, json={
        "confirmed": True, "provider_registration_id": reg.id,
        "fulfillment": "pickup",
        "items": [{"item_id": drug.id, "quantity": 1}]})
    assert created.status_code == 201, created.get_json()
    inbox = client.get("/api/provider/orders", headers=pharm_headers)
    assert any(o["id"] == created.get_json()["order"]["id"]
               for o in inbox.get_json()["orders"])


# ── مرفوض: صفر مؤهل لعنصر = رسالة قفل واحدة + دليل تواصل فقط ──
def test_no_orderable_provider_lock_message_and_directory(client):
    _, _, headers = _patient()
    orphan = LabTestCatalog(
        code="ORPHAN-" + uuid.uuid4().hex[:8],
        name_ar="تحليل بلا جهة " + uuid.uuid4().hex[:6],
        name_en="Orphan " + uuid.uuid4().hex[:6])
    db.session.add(orphan)
    db.session.commit()
    listed = client.get(
        f"/api/orders/providers/lab?item_ids={orphan.id}",
        headers=headers).get_json()
    assert listed["available"] is False
    assert listed["providers"] == []
    assert listed["message"] == LOCK_MESSAGE_AR
    assert listed["directory_note_ar"] == DIRECTORY_CONTACT_ONLY_AR

    # جهة معتمدة بلا عناصر/موقوفة/غير منشورة لا تظهر في النموذج
    stopped_user, _ = _user("lab")
    stopped = _reg(stopped_user, "lab", "معمل موقوف الاستقبال",
                   details={"accepting_orders": False})
    state = orderable_state(stopped_user.id, "lab")
    assert not state["orderable"]
    assert state["reason_code"] == "accepting_stopped"
    providers = client.get(
        "/api/orders/providers/lab", headers=headers).get_json()
    assert all(p["registration_id"] != stopped.id
               for p in providers["providers"])


# ── API مباشر: طلب لغير منشور/دليل = 409 ولا صف ──────────────
def test_direct_api_to_unpublished_or_directory_rejected(client):
    _, _, headers = _patient()
    admin, _role_headers = _admin_with_role(client, "pharmacy")
    reg = ProviderRegistration.query.filter_by(
        user_id=admin.id, provider_type="pharmacy").first()
    assert reg.details["published"] is False
    drug = _drug_for(reg)
    before = PharmacyOrder.query.count()
    denied = client.post("/api/orders/pharmacy", headers=headers, json={
        "confirmed": True, "provider_registration_id": reg.id,
        "fulfillment": "pickup",
        "items": [{"item_id": drug.id, "quantity": 1}]})
    assert denied.status_code == 409
    assert denied.get_json()["code"] == "ORDER_NO_PROVIDER"
    assert PharmacyOrder.query.count() == before

    # اسم جهة دليل بلا حساب معتمد: لا طلب في الفراغ
    before_lab = LabRequest.query.count()
    denied_lab = client.post("/api/lab-requests", headers=headers, json={
        "test_name": "صورة دم",
        "lab_center_name": "معمل دليل بلا حساب " + uuid.uuid4().hex[:6]})
    assert denied_lab.status_code == 409
    assert denied_lab.get_json()["code"] == "ORDER_NO_PROVIDER"
    assert LabRequest.query.count() == before_lab


# ── نشر صريح: ناقص = 400 بنواقص، مكتمل = نشر/إيقاف + تدقيق ───
def test_admin_role_publish_gate_missing_then_publish_unpublish(client):
    admin, role_headers = _admin_with_role(client, "pharmacy")
    reg = ProviderRegistration.query.filter_by(
        user_id=admin.id, provider_type="pharmacy").first()

    state = client.get(
        "/api/auth/role-profile/publish-state?role=pharmacy",
        headers=role_headers).get_json()["role_state"]
    assert state["published"] is False
    assert state["state_label_ar"] == "معتمد غير منشور (دور مدير)"
    missing_codes = {m["code"] for m in state["missing"]}
    assert {"phone", "city", "address", "offering"} <= missing_codes

    denied = client.put(
        "/api/auth/role-profile/publish",
        json={"published": True, "role": "pharmacy"},
        headers=role_headers)
    assert denied.status_code == 400
    assert denied.get_json()["missing"]
    db.session.refresh(reg)
    assert reg.details["published"] is False  # لا نشر ناقص صامت

    reg.phone, reg.city, reg.address = (
        "01000000003", "القاهرة", "شارع حقيقي 1")
    db.session.commit()
    drug = _drug_for(reg)
    published = client.put(
        "/api/auth/role-profile/publish",
        json={"published": True, "role": "pharmacy"},
        headers=role_headers)
    assert published.status_code == 200, published.get_json()
    assert published.get_json()["role_state"]["orderable"] is True
    # علامة دور المدير باقية بعد النشر (منفصل عن الخارجي)
    assert orderable_state(admin.id, "pharmacy")["is_admin_role"]

    _, _, headers = _patient()
    listed = client.get(
        f"/api/orders/providers/pharmacy?item_ids={drug.id}",
        headers=headers).get_json()
    assert any(p["registration_id"] == reg.id
               for p in listed["providers"])

    unpublished = client.put(
        "/api/auth/role-profile/publish",
        json={"published": False, "role": "pharmacy"},
        headers=role_headers)
    assert unpublished.status_code == 200
    listed = client.get(
        f"/api/orders/providers/pharmacy?item_ids={drug.id}",
        headers=headers).get_json()
    assert all(p["registration_id"] != reg.id
               for p in listed["providers"])

    actions = [row.action for row in ProviderAuditLog.query.filter_by(
        owner_user_id=admin.id, role="pharmacy").all()]
    assert "admin_role_published" in actions
    assert "admin_role_unpublished" in actions


# ── أرقام الإدارة: تفصيل يطابق تعريف النماذج ومجموعه المعتمدة ─
def test_admin_stats_breakdown_matches_orderable_definition(client):
    admin, admin_headers = _user("super_admin")

    def totals():
        body = client.get("/api/admin/stats",
                          headers=admin_headers).get_json()
        return body, body["orderable_breakdown"]["totals"]

    _, before = totals()
    # خارجية قابلة للطلب + خارجية موقوفة + خارجية بلا عناصر
    ok_user, _ = _user("pharmacy")
    _drug_for(_reg(ok_user, "pharmacy", "صيدلية خارجية مؤهلة"))
    stopped_user, _ = _user("pharmacy")
    stopped = _reg(stopped_user, "pharmacy", "صيدلية خارجية موقوفة",
                   details={"accepting_orders": False})
    _drug_for(stopped)
    bare_user, _ = _user("pharmacy")
    _reg(bare_user, "pharmacy", "صيدلية خارجية بلا عناصر")
    # دور مدير غير منشور
    role_admin, _ = _admin_with_role(client, "lab")

    body, after = totals()
    assert after["approved_total"] - before["approved_total"] == 4
    assert after["external"] - before["external"] == 3
    assert (after["admin_role_unpublished"]
            - before["admin_role_unpublished"]) == 1
    # المؤهلة + بلا عناصر (طلب روشتة/يدوي قائم لا يُكسر)؛
    # «بلا عناصر» تُحسب منفصلة للإدارة رغم قابليتها اليدوية
    assert after["orderable_now"] - before["orderable_now"] == 2
    assert (after["accepting_stopped"]
            - before["accepting_stopped"]) == 1
    assert after["no_offering"] - before["no_offering"] >= 2
    # التقسيم مجموعه إجمالي المعتمدة، وقابل للطلب = عدد النماذج
    assert (after["external"] + after["admin_role_published"]
            + after["admin_role_unpublished"]
            == after["approved_total"])
    by_type = body["orderable_breakdown"]["by_provider_type"]
    assert by_type["pharmacy"]["orderable_now"] == len(
        orderable_providers("pharmacy")["providers"])
    # حالة كل دور من أدوار المدير الحالي في نفس الرد
    roles = {r["provider_type"]: r for r in body["admin_roles"]}
    assert set(roles) == {
        "doctor", "nurse", "pharmacy", "lab", "radiology_center",
        "hospital", "blood_bank"}
    assert roles["pharmacy"]["exists"] is False
    assert role_admin.id != admin.id


# ── طبيب/مستشفى بنفس المصدر: دليل لا يحجز، مكتمل يحجز/يستقبل ─
def test_doctor_and_hospital_same_orderable_source(client):
    _, _, headers = _patient()
    # طبيب دليل: ظاهر تواصل فقط، غير قابل للحجز
    dir_user, _ = _user("patient")
    directory_doctor = Doctor(
        user_id=dir_user.id, first_name="طبيب", last_name="دليل",
        phone="01000000005", email="doc@sahty.directory",
        license_number="DIR-" + uuid.uuid4().hex[:8],
        specialization="باطنة", is_verified=False, is_active=True)
    db.session.add(directory_doctor)
    db.session.commit()
    assert not orderable_state(dir_user.id, "doctor")["orderable"]
    denied = client.post("/api/appointments", headers=headers, json={
        "doctor_id": directory_doctor.id,
        "appointment_date": "2027-03-01T10:00:00",
        "appointment_type": "in_person"})
    assert denied.status_code in (400, 404, 409)

    # طبيب مكتمل: جدول + رسوم = قابل للحجز
    doc_user, _ = _user("doctor")
    doctor = Doctor(
        user_id=doc_user.id, first_name="طبيب", last_name="مكتمل",
        phone="01000000006", email=doc_user.email,
        license_number="LIC-" + uuid.uuid4().hex[:8],
        specialization="باطنة", clinic_address="عيادة — القاهرة",
        consultation_fee=200, is_verified=True, is_active=True)
    db.session.add(doctor)
    db.session.flush()
    db.session.add(DoctorAvailability(
        doctor_id=doctor.id, day_of_week=0,
        start_time=datetime.time(10, 0),
        end_time=datetime.time(14, 0), is_available=True))
    db.session.commit()
    assert orderable_state(doc_user.id, "doctor")["orderable"]

    # مستشفى دور مدير غير منشور: طلب مباشر = 409؛ بعد الاستكمال
    # والنشر الصريح يستقبل
    admin, role_headers = _admin_with_role(client, "hospital")
    payload = {"request_type": "lab", "hospital_user_id": admin.id,
               "patient_name": "مريض اختبار",
               "contact_phone": "01000000002"}
    denied_h = client.post(
        "/api/provider/hospital/requests", headers=headers,
        json=payload)
    assert denied_h.status_code == 409, denied_h.get_json()
    assert denied_h.get_json()["code"] == "ORDER_NO_PROVIDER"

    reg = ProviderRegistration.query.filter_by(
        user_id=admin.id, provider_type="hospital").first()
    reg.phone, reg.city, reg.address = (
        "01000000007", "القاهرة", "شارع المستشفى 1")
    ensure_provider_foundation_tables()
    db.session.add(ProviderService(
        user_id=admin.id, role="hospital", name="معمل المستشفى",
        category="lab", is_active=True))
    dept = HospitalProviderDepartment(
        hospital_user_id=admin.id, provider_registration_id=reg.id,
        department_type="lab", name="معمل المستشفى", accepting_orders=True)
    db.session.add(dept); db.session.commit()
    payload["department_id"] = dept.id
    published = client.put(
        "/api/auth/role-profile/publish",
        json={"published": True, "role": "hospital"},
        headers=role_headers)
    assert published.status_code == 200, published.get_json()
    created = client.post(
        "/api/provider/hospital/requests", headers=headers,
        json=payload)
    assert created.status_code == 201, created.get_json()
