"""الأساس المشترك لمقدّمي الخدمات — مرحلة 1.

ملف مهني لكل دور، خدمات لا تظهر إلا مفعّلة، ساعات عمل وإغلاقات
تمنع الحجز خادميًا، صندوق طلبات موحّد بحالات وسجل من غيّر ومتى،
ولا اطلاع عام على المرضى.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.lab_radiology import LabRequest
from src.models.patient import Patient
from src.models.egypt_healthcare import HealthcareDirectoryRecord
from src.models.provider import ProviderRegistration
from src.models.user import User, db


def _make_user(user_type):
    email = f"pf-{user_type}-{uuid.uuid4().hex}@test.com"
    user = User(username=email.split("@")[0], email=email,
                password_hash=generate_password_hash("Secure123!"),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, user):
    response = client.post("/api/auth/login", json={
        "identifier": user.email, "password": "Secure123!"})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _make_patient_user():
    user = _make_user("patient")
    patient = Patient(
        user_id=user.id, first_name="مريض", last_name="اختبار",
        date_of_birth=datetime.date(1990, 1, 1), gender="male",
        national_id=f"PF{uuid.uuid4().hex[:12]}", phone="01000000002",
        email=user.email)
    db.session.add(patient)
    db.session.commit()
    return user, patient


def _make_doctor():
    user = _make_user("doctor")
    doctor = Doctor(
        user_id=user.id, first_name="طبيب", last_name="اختبار",
        phone="01099999999", email=user.email,
        license_number=f"PF-{uuid.uuid4().hex[:8]}",
        specialization="باطنة", is_verified=True, is_active=True,
        consultation_fee=250, consultation_duration=30)
    db.session.add(doctor)
    db.session.commit()
    return user, doctor


def _make_lab():
    user = _make_user("lab")
    reg = ProviderRegistration(
        user_id=user.id, provider_type="lab",
        legal_name=f"معمل اختبار {uuid.uuid4().hex[:6]}",
        license_number=f"PF-LAB-{uuid.uuid4().hex[:6]}",
        phone="01088888888", address="شارع الاختبار", city="القاهرة",
        status="approved")
    db.session.add(reg)
    db.session.commit()
    return user, reg


def test_profile_merges_existing_and_syncs_back(client):
    user, reg = _make_lab()
    token = _login(client, user)
    body = client.get("/api/provider/profile", headers=_h(token)).get_json()
    assert body["profile"]["display_name"] == reg.legal_name
    assert body["profile"]["approved"] is True

    response = client.put("/api/provider/profile", headers=_h(token), json={
        "display_name": "معمل النور الجديد", "description": "تحاليل دقيقة",
        "specialty": "معمل تحاليل", "address": "12 شارع التحرير",
        "city": "الجيزة", "phones": ["01011112222", "0233334444"],
        "latitude": 30.0444, "longitude": 31.2357,
        "location_accuracy_m": 12})
    assert response.status_code == 200, response.get_json()
    profile = response.get_json()["profile"]
    assert profile["has_precise_location"] is True
    assert profile["phones"] == ["01011112222", "0233334444"]
    db.session.refresh(reg)
    assert reg.legal_name == "معمل النور الجديد"
    assert reg.phone == "01011112222"
    assert abs(reg.latitude - 30.0444) < 1e-9

    # إحداثيات خارج مصر تُرفض
    bad = client.put("/api/provider/profile", headers=_h(token), json={
        "latitude": 48.85, "longitude": 2.35})
    assert bad.status_code == 400


def test_patient_has_no_provider_workspace(client):
    user, _patient = _make_patient_user()
    token = _login(client, user)
    for path in ("/api/provider/profile", "/api/provider/services",
                 "/api/provider/inbox", "/api/provider/working-hours"):
        assert client.get(path, headers=_h(token)).status_code == 403, path


def test_services_hidden_until_activated_and_price_never_invented(client):
    user, reg = _make_lab()
    token = _login(client, user)
    created = client.post("/api/provider/services", headers=_h(token), json={
        "name": "تحليل صورة دم كاملة", "requirements": "لا صيام",
        "duration_minutes": 15, "delivery_places": ["facility", "home"]})
    assert created.status_code == 201, created.get_json()
    service = created.get_json()["service"]
    assert service["is_active"] is False
    assert service["price"] is None
    assert service["price_label"] == "السعر يحدد عند الطلب"

    public = client.get(f"/api/provider/public/lab/{user.id}")
    assert public.status_code == 200
    assert public.get_json()["services"] == []  # غير مفعّلة لا تظهر

    updated = client.put(
        f"/api/provider/services/{service['id']}", headers=_h(token),
        json={"is_active": True, "price": 250})
    assert updated.status_code == 200
    public = client.get(f"/api/provider/public/lab/{user.id}").get_json()
    assert len(public["services"]) == 1
    assert public["services"][0]["price"] == 250
    assert public["services"][0]["delivery_places"] == ["facility", "home"]

    # خدمة غيري لا تُعدَّل
    other, _reg2 = _make_lab()
    other_token = _login(client, other)
    assert client.put(
        f"/api/provider/services/{service['id']}", headers=_h(other_token),
        json={"price": 1}).status_code == 404


def test_unpublished_admin_role_services_stay_private(client):
    admin = _make_user("super_admin")
    token = _login(client, admin)
    switched = client.post("/api/auth/switch-role", headers=_h(token),
                           json={"role": "lab"})
    assert switched.status_code == 200
    lab_token = switched.get_json()["token"]
    created = client.post("/api/provider/services", headers=_h(lab_token),
                          json={"name": "خدمة دور المدير", "is_active": True})
    assert created.status_code == 201, created.get_json()
    # سجل دور غير منشور: لا يظهر للعامة ولو فعّل الخدمة
    assert client.get(
        f"/api/provider/public/lab/{admin.id}").status_code == 404
    inbox = client.get("/api/provider/inbox", headers=_h(lab_token))
    assert inbox.status_code == 200
    assert inbox.get_json()["role"] == "lab"


def _next_weekday(day_of_week, hour=10):
    day = datetime.date.today() + datetime.timedelta(days=1)
    while day.weekday() != day_of_week:
        day += datetime.timedelta(days=1)
    return datetime.datetime.combine(day, datetime.time(hour, 0))


def test_working_hours_and_closure_block_doctor_booking(client):
    doc_user, doctor = _make_doctor()
    doc_token = _login(client, doc_user)
    # الاثنين فقط 09:00–12:00
    response = client.put("/api/provider/working-hours",
                          headers=_h(doc_token), json={"working_hours": [
                              {"day_of_week": 0, "start_time": "09:00",
                               "end_time": "12:00", "is_open": True}]})
    assert response.status_code == 200, response.get_json()

    patient_user, _patient = _make_patient_user()
    patient_token = _login(client, patient_user)

    def book(when):
        return client.post("/api/appointments", headers=_h(patient_token),
                           json={"doctor_id": doctor.id,
                                 "appointment_date": when.isoformat(),
                                 "appointment_type": "in_person"})

    monday_10 = _next_weekday(0, 10)
    assert book(monday_10).status_code == 201
    # خارج الساعات (13:00) ويوم مغلق (الثلاثاء) يُرفضان خادميًا
    assert book(_next_weekday(0, 13)).status_code == 400
    assert book(_next_weekday(1, 10)).status_code == 400

    # إغلاق/إجازة تشمل الاثنين التالي تمنع الحجز ولو داخل الساعات
    closure_day = (monday_10 + datetime.timedelta(days=7)).date()
    created = client.post("/api/provider/closures", headers=_h(doc_token),
                          json={"start_date": closure_day.isoformat(),
                                "end_date": closure_day.isoformat(),
                                "reason": "إجازة سنوية"})
    assert created.status_code == 201, created.get_json()
    blocked = book(monday_10 + datetime.timedelta(days=7))
    assert blocked.status_code == 400
    assert "إجازة" in blocked.get_json()["message"]

    # المواعيد المتاحة تستبعد يوم الإغلاق
    slots = client.get(
        f"/api/doctors/{doctor.id}/available-slots?days=30").get_json()
    assert all(s["date"] != closure_day.isoformat() for s in slots["slots"])
    assert any(s["date"] == monday_10.date().isoformat()
               for s in slots["slots"])


def test_lab_closure_blocks_scheduled_request(client):
    lab_user, reg = _make_lab()
    lab_token = _login(client, lab_user)
    day = datetime.date.today() + datetime.timedelta(days=3)
    assert client.post("/api/provider/closures", headers=_h(lab_token), json={
        "start_date": day.isoformat(), "end_date": day.isoformat(),
        "reason": "صيانة"}).status_code == 201

    # سجل دليل بنفس الاسم حتى لا يرفض التحقق القائم المركز
    # عندما تكون بيانات الدليل مزروعة من اختبارات سابقة.
    db.session.add(HealthcareDirectoryRecord(
        name_ar=reg.legal_name, name_en="Test Lab",
        facility_type="Laboratory", governorate="القاهرة", city="القاهرة"))
    db.session.commit()
    patient_user, _patient = _make_patient_user()
    patient_token = _login(client, patient_user)
    when = datetime.datetime.combine(day, datetime.time(10, 0))
    response = client.post("/api/lab-requests", headers=_h(patient_token),
                           json={"test_name": "CBC",
                                 "lab_center_name": reg.legal_name,
                                 "scheduled_datetime": when.isoformat()})
    assert response.status_code == 400, response.get_json()
    assert "إغلاق" in response.get_json()["message"]


def test_unified_inbox_statuses_transition_and_history(client):
    doc_user, doctor = _make_doctor()
    patient_user, patient = _make_patient_user()
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=_next_weekday(2, 11), duration=30,
        appointment_type="in_person", status="scheduled")
    db.session.add(appt)
    db.session.commit()

    doc_token = _login(client, doc_user)
    inbox = client.get("/api/provider/inbox", headers=_h(doc_token)).get_json()
    mine = [i for i in inbox["items"] if i["entity_type"] == "appointment"
            and i["entity_id"] == appt.id]
    assert len(mine) == 1
    assert mine[0]["unified_status"] == "new"
    assert "accepted" in mine[0]["allowed_transitions"]
    assert inbox["counts"]["new"] >= 1

    # طبيب آخر لا يرى الموعد ولا يغيّر حالته
    other_user, _other_doc = _make_doctor()
    other_token = _login(client, other_user)
    assert client.post(
        f"/api/provider/inbox/appointment/{appt.id}/transition",
        headers=_h(other_token), json={"to_status": "accepted"}
    ).status_code == 404

    accepted = client.post(
        f"/api/provider/inbox/appointment/{appt.id}/transition",
        headers=_h(doc_token), json={"to_status": "accepted"})
    assert accepted.status_code == 200, accepted.get_json()
    assert accepted.get_json()["item"]["unified_status"] == "accepted"
    db.session.refresh(appt)
    assert appt.status == "confirmed"  # الحالة الأصلية كما هي

    # انتقال غير مسموح من الحالة الحالية
    assert client.post(
        f"/api/provider/inbox/appointment/{appt.id}/transition",
        headers=_h(doc_token), json={"to_status": "rejected"}
    ).status_code == 400

    history = client.get(
        f"/api/provider/inbox/appointment/{appt.id}/history",
        headers=_h(doc_token)).get_json()["history"]
    assert history[-1]["to_status"] == "confirmed"
    assert history[-1]["unified_status"] == "accepted"
    assert history[-1]["changed_by_user_id"] == doc_user.id
    assert history[-1]["created_at"]


def test_lab_inbox_only_chosen_center(client):
    lab_user, reg = _make_lab()
    other_user, _other_reg = _make_lab()
    patient_user, patient = _make_patient_user()
    req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="سكر صيام", lab_center_name=reg.legal_name,
        provider_registration_id=reg.id, status="requested")
    db.session.add(req)
    db.session.commit()

    lab_token = _login(client, lab_user)
    items = client.get("/api/provider/inbox",
                       headers=_h(lab_token)).get_json()["items"]
    assert any(i["entity_id"] == req.id for i in items)

    other_token = _login(client, other_user)
    other_items = client.get("/api/provider/inbox",
                             headers=_h(other_token)).get_json()["items"]
    assert not any(i["entity_id"] == req.id for i in other_items)
    assert client.get(
        f"/api/provider/inbox/lab_request/{req.id}/history",
        headers=_h(other_token)).status_code == 404

    accepted = client.post(
        f"/api/provider/inbox/lab_request/{req.id}/transition",
        headers=_h(lab_token), json={"to_status": "accepted"})
    assert accepted.status_code == 200, accepted.get_json()
    db.session.refresh(req)
    assert req.status == "approved"
    assert req.approved_by_user_id == lab_user.id


def test_switched_doctor_sees_only_own_patients(client):
    admin = _make_user("super_admin")
    token = _login(client, admin)
    switched = client.post("/api/auth/switch-role", headers=_h(token),
                           json={"role": "doctor"})
    assert switched.status_code == 200
    doc_token = switched.get_json()["token"]
    _patient_user, _patient = _make_patient_user()
    response = client.get("/api/auth/patients", headers=_h(doc_token))
    assert response.status_code == 200
    # لا اطلاع عام: مرضى حساب دور المدير فقط (لا مواعيد له بعد)
    assert response.get_json()["patients"] == []
