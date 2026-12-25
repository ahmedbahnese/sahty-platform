"""لوحة الطبيب — مرحلة 3.

بروفايل بحالة تحقق ومؤهلات، عيادات متعددة بساعات وخدمات، أنواع
خدمة (كشف عيادة/فيديو/زيارة منزلية) بأسعار الطبيب والمفعّلة فقط،
حجز يخضع لساعات العيادة والإغلاقات، مرضى مرتبطون فقط بخصوصية
صارمة، وقواعد فيديو: لا جلسة إلا مقبولة وفي وقتها، مع إلغاء
وإعادة دخول بعد انقطاع الاتصال.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.appointment import Appointment
from src.models.consultation import Consultation
from src.models.doctor import Doctor, DoctorAvailability
from src.models.patient import Patient
from src.models.provider_foundation import ProviderClosure
from src.models.user import User, db


def _make_user(user_type):
    email = f"d3-{user_type}-{uuid.uuid4().hex}@test.com"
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


def _make_patient():
    user = _make_user("patient")
    patient = Patient(
        user_id=user.id, first_name="سارة", last_name="محمود",
        date_of_birth=datetime.date(1992, 3, 4), gender="female",
        national_id=f"D3{uuid.uuid4().hex[:12]}", phone="01000000009",
        email=user.email, address="عنوان سري لا يظهر للطبيب")
    db.session.add(patient)
    db.session.commit()
    return user, patient


def _make_doctor(verified=True):
    user = _make_user("doctor")
    doctor = Doctor(
        user_id=user.id, first_name="أحمد", last_name="طبيب",
        phone="01000000008", email=user.email,
        license_number=f"D3-{uuid.uuid4().hex[:8]}",
        specialization="باطنة", sub_specialization="جهاز هضمي",
        years_of_experience=10, clinic_name="عيادة أولى",
        clinic_address="شارع التحرير", consultation_fee=300,
        consultation_duration=30, is_verified=verified, is_active=True)
    db.session.add(doctor)
    db.session.flush()
    for day in range(7):
        db.session.add(DoctorAvailability(
            doctor_id=doctor.id, day_of_week=day,
            start_time=datetime.time(8, 0), end_time=datetime.time(20, 0),
            is_available=True))
    db.session.commit()
    return user, doctor


def _future(days=2, hour=10):
    day = datetime.datetime.utcnow() + datetime.timedelta(days=days)
    return day.replace(hour=hour, minute=0, second=0, microsecond=0)


def test_doctor_profile_verification_and_qualifications(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    profile = client.get(
        "/api/provider/profile", headers=_h(token)).get_json()["profile"]
    assert profile["verification"]["is_verified"] is True
    assert profile["verification"]["license_present"] is False  # لا رقم يدوي
    assert profile["license_number"] == ""  # مخفي؛ الاعتماد بالمستند
    assert profile["professional_details"]["experience_years"] == 10

    response = client.put("/api/provider/profile", headers=_h(token), json={
        "specialty": "باطنة عامة",
        "professional_details": {
            "experience_years": 12, "languages": "العربية",
            "qualifications": "ماجستير باطنة — جامعة القاهرة",
            "sub_specializations": "جهاز هضمي وكبد",
            "memberships": "نقابة الأطباء"}})
    assert response.status_code == 200, response.get_json()
    details = response.get_json()["profile"]["professional_details"]
    assert details["qualifications"].startswith("ماجستير")
    db.session.refresh(doctor)
    assert doctor.years_of_experience == 12

    # العرض العام: شارة تحقق بلا رقم ترخيص
    public = client.get(f"/api/provider/public/doctor/{user.id}")
    assert public.status_code == 200, public.get_json()
    assert public.get_json()["profile"]["is_verified"] is True
    assert "license_number" not in public.get_json()["profile"]


def test_doctor_clinics_crud_and_public(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    service = client.post("/api/provider/services", headers=_h(token), json={
        "name": "كشف باطنة", "category": "clinic_visit", "price": 300,
        "duration_minutes": 30, "is_active": True}).get_json()["service"]

    created = client.post("/api/provider/clinics", headers=_h(token), json={
        "name": "عيادة مدينة نصر", "address": "شارع مصطفى النحاس",
        "city": "القاهرة", "phones": ["01000000008"],
        "latitude": 30.05, "longitude": 31.34,
        "working_hours": [{
            "day_of_week": _future().weekday(), "start_time": "09:00",
            "end_time": "13:00", "is_open": True}],
        "service_ids": [service["id"], 999999], "is_active": True})
    assert created.status_code == 200, created.get_json()
    clinics = created.get_json()["clinics"]
    assert len(clinics) == 1
    clinic_id = clinics[0]["id"]
    assert clinics[0]["service_ids"] == [service["id"]]  # الغريب يُستبعد
    db.session.refresh(doctor)
    assert doctor.clinic_name == "عيادة مدينة نصر"  # انعكاس على السجل

    second = client.post("/api/provider/clinics", headers=_h(token), json={
        "name": "عيادة المعادي", "address": "شارع 9", "is_active": False})
    assert len(second.get_json()["clinics"]) == 2

    public = client.get(f"/api/provider/public/doctor/{user.id}").get_json()
    names = [c["name"] for c in public["profile"]["clinics"]]
    assert names == ["عيادة مدينة نصر"]  # المفعّلة فقط

    # مريض لا يدير عيادات، وطبيب آخر لا يعدّل عيادات غيره
    patient_user, _ = _make_patient()
    assert client.post(
        "/api/provider/clinics", headers=_h(_login(client, patient_user)),
        json={"name": "x"}).status_code in (403, 404)
    other_user, _ = _make_doctor()
    assert client.put(
        f"/api/provider/clinics/{clinic_id}",
        headers=_h(_login(client, other_user)),
        json={"name": "مخترقة"}).status_code == 404

    updated = client.put(
        f"/api/provider/clinics/{clinic_id}", headers=_h(token),
        json={"name": "عيادة مدينة نصر — برج الأطباء"})
    assert updated.get_json()["clinics"][0]["name"].endswith("برج الأطباء")
    deleted = client.delete(
        f"/api/provider/clinics/{clinic_id}", headers=_h(token))
    assert len(deleted.get_json()["clinics"]) == 1


def test_doctor_service_types_prices_and_booking_rules(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    patient_user, _patient = _make_patient()
    patient_token = _login(client, patient_user)

    bad = client.post("/api/provider/services", headers=_h(token), json={
        "name": "خدمة", "category": "not_a_type"})
    assert bad.status_code == 400

    video = client.post("/api/provider/services", headers=_h(token), json={
        "name": "استشارة فيديو", "category": "video_consultation",
        "price": 200, "duration_minutes": 20, "is_active": True,
    }).get_json()["service"]
    assert video["delivery_places"] == ["online"]
    home = client.post("/api/provider/services", headers=_h(token), json={
        "name": "زيارة منزلية", "category": "home_visit", "price": 400,
        "is_active": True}).get_json()["service"]
    unpriced = client.post("/api/provider/services", headers=_h(token), json={
        "name": "خدمة بلا سعر", "category": "other",
        "is_active": True}).get_json()["service"]
    assert unpriced["price"] is None
    assert unpriced["price_label"] == "السعر يحدد عند الطلب"
    hidden = client.post("/api/provider/services", headers=_h(token), json={
        "name": "كشف مخفي", "category": "clinic_visit", "price": 100,
        "is_active": False}).get_json()["service"]

    public = client.get(f"/api/provider/public/doctor/{user.id}").get_json()
    assert {s["name"] for s in public["services"]} == {
        "استشارة فيديو", "زيارة منزلية", "خدمة بلا سعر"}  # المفعّلة فقط

    when = _future()
    # خدمة غير مفعّلة لا يُحجز بها، ونوع لا يناسب الخدمة يُرفض
    assert client.post("/api/appointments", headers=_h(patient_token), json={
        "doctor_id": doctor.id, "appointment_date": when.isoformat(),
        "appointment_type": "in_person",
        "provider_service_id": hidden["id"]}).status_code == 400
    assert client.post("/api/appointments", headers=_h(patient_token), json={
        "doctor_id": doctor.id, "appointment_date": when.isoformat(),
        "appointment_type": "in_person",
        "provider_service_id": video["id"]}).status_code == 400

    # زيارة منزلية بسعر الطبيب المعلن
    booked = client.post("/api/appointments", headers=_h(patient_token), json={
        "doctor_id": doctor.id, "appointment_date": when.isoformat(),
        "appointment_type": "home_visit",
        "provider_service_id": home["id"]})
    assert booked.status_code == 201, booked.get_json()
    appt = booked.get_json()["appointment"]
    assert appt["fee"] == 400
    assert appt["provider_service_id"] == home["id"]

    # صندوق الطبيب الموحّد يعرض الزيارة المنزلية بعنوانها
    inbox = client.get(
        "/api/provider/inbox", headers=_h(token)).get_json()["items"]
    mine = [i for i in inbox if i["entity_id"] == appt["id"]]
    assert mine and mine[0]["title"] == "زيارة منزلية"


def test_clinic_hours_and_closure_block_booking(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    patient_user, _ = _make_patient()
    patient_token = _login(client, patient_user)
    when = _future(hour=18)  # خارج ساعات العيادة 9-13
    clinic = client.post("/api/provider/clinics", headers=_h(token), json={
        "name": "عيادة صباحية", "address": "شارع 1",
        "working_hours": [{
            "day_of_week": when.weekday(), "start_time": "09:00",
            "end_time": "13:00", "is_open": True}],
        "is_active": True}).get_json()["clinics"][0]

    blocked = client.post("/api/appointments", headers=_h(patient_token),
                          json={
                              "doctor_id": doctor.id,
                              "appointment_date": when.isoformat(),
                              "appointment_type": "in_person",
                              "clinic_id": clinic["id"]})
    assert blocked.status_code == 400
    assert "خارج أيام/ساعات" in blocked.get_json()["message"]

    inside = when.replace(hour=10)
    ok = client.post("/api/appointments", headers=_h(patient_token), json={
        "doctor_id": doctor.id, "appointment_date": inside.isoformat(),
        "appointment_type": "in_person", "clinic_id": clinic["id"]})
    assert ok.status_code == 201, ok.get_json()
    assert ok.get_json()["appointment"]["clinic_id"] == clinic["id"]

    # إغلاق/إجازة يمنع الحجز خادميًا
    closure_day = _future(days=5)
    db.session.add(ProviderClosure(
        user_id=user.id, role="doctor",
        start_date=closure_day.date(), end_date=closure_day.date(),
        reason="إجازة"))
    db.session.commit()
    blocked2 = client.post("/api/appointments", headers=_h(patient_token),
                           json={
                               "doctor_id": doctor.id,
                               "appointment_date": closure_day.isoformat(),
                               "appointment_type": "in_person"})
    assert blocked2.status_code == 400


def test_doctor_patients_linked_only_and_privacy(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    linked_user, linked = _make_patient()
    _stranger_user, stranger = _make_patient()
    db.session.add(Appointment(
        patient_id=linked.id, doctor_id=doctor.id,
        appointment_date=_future(), appointment_type="in_person",
        status="confirmed"))
    # موعد ملغي وحده لا ينشئ علاقة
    db.session.add(Appointment(
        patient_id=stranger.id, doctor_id=doctor.id,
        appointment_date=_future(), appointment_type="in_person",
        status="cancelled"))
    db.session.commit()

    patients = client.get(
        "/api/doctors/me/patients", headers=_h(token)).get_json()["patients"]
    assert [p["id"] for p in patients] == [linked.id]
    summary = patients[0]
    for forbidden in ("national_id", "address", "insurance_number",
                      "email", "emergency_contact_phone", "date_of_birth"):
        assert forbidden not in summary
    assert summary["age_years"] is not None
    assert summary["relation"] == ["appointment"]

    # بحث برقم قومي الغريب أو اسمه لا يصل إليه
    search = client.get(
        f"/api/doctors/me/patients?search={stranger.national_id}",
        headers=_h(token)).get_json()["patients"]
    assert search == []
    assert client.get(
        f"/api/doctors/me/patients/{stranger.id}/medical-record",
        headers=_h(token)).status_code == 403
    assert client.get(
        f"/api/doctors/me/patients/{linked.id}/medical-record",
        headers=_h(token)).status_code == 200

    # استشارة مقبولة تنشئ علاقة علاجية؛ المطلوبة فقط لا
    consult_user, consult_patient = _make_patient()
    db.session.add(Consultation(
        patient_id=consult_user.id, doctor_id=user.id, status="requested",
        scheduled_at=_future(), meeting_room=f"r-{uuid.uuid4().hex}",
        meeting_url="https://meet.jit.si/x"))
    db.session.commit()
    ids = [p["id"] for p in client.get(
        "/api/doctors/me/patients", headers=_h(token)
    ).get_json()["patients"]]
    assert consult_patient.id not in ids
    row = Consultation.query.filter_by(patient_id=consult_user.id).first()
    row.status = "accepted"
    db.session.commit()
    ids = [p["id"] for p in client.get(
        "/api/doctors/me/patients", headers=_h(token)
    ).get_json()["patients"]]
    assert consult_patient.id in ids


def test_video_consultation_rules_join_cancel_rejoin(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    patient_user, _ = _make_patient()
    patient_token = _login(client, patient_user)
    stranger_user, _ = _make_patient()
    stranger_token = _login(client, stranger_user)

    when = _future(days=1)
    created = client.post("/api/consultations", headers=_h(patient_token),
                          json={"doctor_id": user.id,
                                "scheduled_at": when.isoformat()})
    assert created.status_code == 201, created.get_json()
    consult = created.get_json()["consultation"]
    # لا رابط قبل القبول ولا في غير الوقت
    assert consult["meeting_url"] is None
    assert consult["join_available"] is False
    assert client.post(
        f"/api/consultations/{consult['id']}/join",
        headers=_h(patient_token)).status_code == 403

    accepted = client.patch(
        f"/api/consultations/{consult['id']}/accept", headers=_h(token))
    assert accepted.status_code == 200
    assert accepted.get_json()["consultation"]["meeting_url"] is None
    early = client.post(f"/api/consultations/{consult['id']}/join",
                        headers=_h(patient_token))
    assert early.status_code == 403
    assert early.get_json()["join_reason"] == "too_early"

    # حان الوقت: الطرفان يدخلان، والغريب لا، وإعادة الدخول مسموحة
    row = db.session.get(Consultation, consult["id"])
    row.scheduled_at = datetime.datetime.utcnow()
    db.session.commit()
    joined = client.post(f"/api/consultations/{consult['id']}/join",
                         headers=_h(patient_token))
    assert joined.status_code == 200, joined.get_json()
    assert joined.get_json()["meeting_url"]
    rejoin = client.post(f"/api/consultations/{consult['id']}/join",
                         headers=_h(token))
    assert rejoin.status_code == 200  # انقطاع اتصال → نفس الرابط
    assert client.post(
        f"/api/consultations/{consult['id']}/join",
        headers=_h(stranger_token)).status_code == 404

    # إلغاء بعد القبول يغلق الجلسة ويُشعر الطرف الآخر
    cancelled = client.post(
        f"/api/consultations/{consult['id']}/cancel",
        headers=_h(patient_token), json={"reason": "ظرف طارئ"})
    assert cancelled.status_code == 200
    assert cancelled.get_json()["consultation"]["status"] == "cancelled"
    assert client.post(
        f"/api/consultations/{consult['id']}/join",
        headers=_h(token)).status_code == 403
    # توثيق ملغاة/غير مقبولة مرفوض
    assert client.post(
        f"/api/consultations/{consult['id']}/complete",
        headers=_h(token), json={"diagnosis": "x"}).status_code == 400


def test_telemedicine_appointment_video_gate(client):
    user, doctor = _make_doctor()
    token = _login(client, user)
    patient_user, _ = _make_patient()
    patient_token = _login(client, patient_user)
    when = _future(days=1)
    booked = client.post("/api/appointments", headers=_h(patient_token), json={
        "doctor_id": doctor.id, "appointment_date": when.isoformat(),
        "appointment_type": "telemedicine"})
    assert booked.status_code == 201, booked.get_json()
    appt = booked.get_json()["appointment"]
    assert appt["meeting_link"] is None
    assert client.post(
        f"/api/appointments/{appt['id']}/video-join",
        headers=_h(patient_token)).status_code == 403

    confirmed = client.post(
        f"/api/appointments/{appt['id']}/confirm", headers=_h(token), json={})
    assert confirmed.status_code == 200
    # مؤكد لكن قبل وقته: الرابط مخفي والدخول مرفوض
    assert confirmed.get_json()["appointment"]["meeting_link"] is None
    early = client.post(f"/api/appointments/{appt['id']}/video-join",
                        headers=_h(patient_token))
    assert early.status_code == 403
    assert early.get_json()["join_reason"] == "too_early"

    row = db.session.get(Appointment, appt["id"])
    row.appointment_date = datetime.datetime.utcnow()
    db.session.commit()
    joined = client.post(f"/api/appointments/{appt['id']}/video-join",
                         headers=_h(patient_token))
    assert joined.status_code == 200, joined.get_json()
    assert joined.get_json()["meeting_url"]
