"""تقييمات الطبيب والمعمل والصيدلية والأشعة — بنظام التمريض الموحّد.

بعد خدمة مكتملة مرتبطة بالمريض فقط، مرة واحدة، خصوصية الاسم الأول
وحرف من الأخير، عرض عام ولوحة مزود برد وإبلاغ ومراجعة إدارة،
ولا تقييمات مخترعة.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.appointment import Appointment, AppointmentRating
from src.models.doctor import Doctor
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.models.medication import PharmacyOrder
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db


def _make_user(user_type):
    email = f"pr-{user_type}-{uuid.uuid4().hex}@test.com"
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
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def _make_patient():
    user = _make_user("patient")
    patient = Patient(
        user_id=user.id, first_name="سارة", last_name="محمود",
        date_of_birth=datetime.date(1992, 3, 4), gender="female",
        national_id=f"PR{uuid.uuid4().hex[:12]}", phone="01000000003",
        email=user.email, address="عنوان سري")
    db.session.add(patient)
    db.session.commit()
    return user, patient


def _make_facility(provider_type, name):
    user = _make_user(provider_type)
    reg = ProviderRegistration(
        user_id=user.id, provider_type=provider_type, legal_name=name,
        license_number=f"PR-{uuid.uuid4().hex[:8]}", phone="01000000006",
        address="شارع المنشأة", city="القاهرة", status="approved",
        details={})
    db.session.add(reg)
    db.session.commit()
    return user, reg


def _make_doctor():
    user = _make_user("doctor")
    doctor = Doctor(
        user_id=user.id, first_name="أحمد", last_name="علي",
        phone="01000000007", email=user.email,
        license_number=f"PR-D{uuid.uuid4().hex[:8]}",
        specialization="باطنة", is_verified=True, is_active=True)
    db.session.add(doctor)
    db.session.commit()
    return user, doctor


def _review(client, headers, entity_type, entity_id, rating=5,
            comment="خدمة ممتازة"):
    return client.post("/api/provider/reviews", headers=headers, json={
        "entity_type": entity_type, "entity_id": entity_id,
        "rating": rating, "comment": comment})


def test_doctor_review_after_completed_appointment_only(client):
    patient_user, patient = _make_patient()
    headers = _login(client, patient_user)
    doctor_user, doctor = _make_doctor()
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=datetime.datetime(2026, 12, 1, 10, 0),
        appointment_type="in_person", status="confirmed")
    db.session.add(appt)
    db.session.commit()

    # لا تقييم قبل الاكتمال
    assert _review(client, headers, "appointment", appt.id).status_code == 400
    appt.status = "completed"
    db.session.commit()

    # مريض آخر لا يقيّم موعدي
    other_user, _ = _make_patient()
    assert _review(client, _login(client, other_user),
                   "appointment", appt.id).status_code == 404

    review = _review(client, headers, "appointment", appt.id, rating=4)
    assert review.status_code == 201, review.get_json()
    assert review.get_json()["review"]["reviewer_name"] == "سارة م."
    assert "عنوان سري" not in str(review.get_json())
    # مرة واحدة فقط
    assert _review(client, headers, "appointment",
                   appt.id).status_code == 409
    # قائمة ما قيّمته
    reviewed = client.get(
        "/api/provider/reviews/reviewed?entity_type=appointment",
        headers=headers).get_json()
    assert appt.id in reviewed["reviewed_ids"]

    # صفحة الطبيب العامة: متوسط حقيقي والتقييم ظاهر
    public = client.get(f"/api/doctors/{doctor.id}").get_json()["doctor"]
    assert public["rating"] == 4.0 and public["total_reviews"] == 1
    assert public["reviews"][0]["comment"] == "خدمة ممتازة"

    # لوحة الطبيب: يراه ويرد ثم يبلّغ فيختفي من العام
    doctor_headers = _login(client, doctor_user)
    mine = client.get("/api/provider/reviews",
                      headers=doctor_headers).get_json()
    assert mine["rating_summary"] == {"average": 4.0, "count": 1}
    review_id = mine["reviews"][0]["id"]
    assert client.post(f"/api/provider/reviews/{review_id}/reply",
                       headers=doctor_headers,
                       json={"reply": "شكرًا لثقتك"}).status_code == 200
    public = client.get(f"/api/doctors/{doctor.id}").get_json()["doctor"]
    assert public["reviews"][0]["reply"] == "شكرًا لثقتك"
    assert client.post(f"/api/provider/reviews/{review_id}/report",
                       headers=doctor_headers,
                       json={"reason": "مخالف"}).status_code == 200
    public = client.get(f"/api/doctors/{doctor.id}").get_json()["doctor"]
    assert public["reviews"] == [] and public["total_reviews"] == 0

    # الإدارة تراجعه وتعيده
    admin_headers = _login(client, _make_user("admin"))
    reported = client.get("/api/provider/reviews/reported",
                          headers=admin_headers).get_json()
    assert any(r["id"] == review_id for r in reported["reviews"])
    assert client.post(f"/api/provider/reviews/{review_id}/moderate",
                       headers=admin_headers,
                       json={"action": "restore"}).status_code == 200
    public = client.get(f"/api/doctors/{doctor.id}").get_json()["doctor"]
    assert public["total_reviews"] == 1


def test_doctor_legacy_rating_merged_once(client):
    patient_user, patient = _make_patient()
    _doctor_user, doctor = _make_doctor()
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=datetime.datetime(2026, 11, 1, 10, 0),
        appointment_type="in_person", status="completed")
    db.session.add(appt)
    db.session.flush()
    db.session.add(AppointmentRating(
        appointment_id=appt.id, patient_id=patient.id,
        doctor_id=doctor.id, rating=3, review="تقييم قديم"))
    db.session.commit()
    public = client.get(f"/api/doctors/{doctor.id}").get_json()["doctor"]
    assert public["rating"] == 3.0 and public["total_reviews"] == 1
    assert public["reviews"][0]["review"] == "تقييم قديم"
    assert public["reviews"][0]["patient_name"] == "سارة م."


def test_lab_and_radiology_reviews(client):
    patient_user, patient = _make_patient()
    headers = _login(client, patient_user)
    lab_user, _ = _make_facility("lab", "معمل التقييم")
    lab_req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="صورة دم", lab_center_name="معمل التقييم",
        status="approved", approved_by_user_id=lab_user.id)
    db.session.add(lab_req)
    db.session.commit()
    assert _review(client, headers, "lab_request",
                   lab_req.id).status_code == 400
    lab_req.status = "completed"
    db.session.commit()
    assert _review(client, headers, "lab_request",
                   lab_req.id).status_code == 201
    public = client.get(f"/api/provider/public/lab/{lab_user.id}")
    assert public.status_code == 200, public.get_json()
    assert public.get_json()["rating_summary"] == {
        "average": 5.0, "count": 1}
    mine = client.get("/api/provider/reviews",
                      headers=_login(client, lab_user)).get_json()
    assert mine["reviews"][0]["service_name"] == "صورة دم"

    rad_user, _ = _make_facility("radiology_center", "مركز أشعة التقييم")
    rad_req = RadiologyRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        scan_type="xray", body_part="صدر",
        radiology_center_name="مركز أشعة التقييم", status="report_uploaded",
        approved_by_user_id=rad_user.id)
    db.session.add(rad_req)
    db.session.commit()
    # قبل مشاركة التقرير لا تقييم
    assert _review(client, headers, "radiology_request",
                   rad_req.id).status_code == 400
    rad_req.status = "shared"
    db.session.commit()
    assert _review(client, headers, "radiology_request", rad_req.id,
                   rating=2).status_code == 201
    public = client.get(
        f"/api/provider/public/radiology_center/{rad_user.id}").get_json()
    assert public["rating_summary"] == {"average": 2.0, "count": 1}
    assert public["reviews"][0]["reviewer_name"] == "سارة م."


def test_pharmacy_review_and_no_invented_ratings(client):
    patient_user, patient = _make_patient()
    headers = _login(client, patient_user)
    pharmacy_user, reg = _make_facility("pharmacy", "صيدلية التقييم")
    # بلا تقييمات: ملخص فارغ صادق
    public = client.get(
        f"/api/provider/public/pharmacy/{pharmacy_user.id}").get_json()
    assert public["rating_summary"] == {"average": None, "count": 0}
    assert public["reviews"] == []

    order = PharmacyOrder(
        patient_id=patient.id, preferred_pharmacy_id=reg.id,
        preferred_pharmacy_name=reg.legal_name, status="confirmed")
    db.session.add(order)
    db.session.commit()
    assert _review(client, headers, "pharmacy_order",
                   order.id).status_code == 400
    order.status = "dispensed"
    db.session.commit()
    assert _review(client, headers, "pharmacy_order", order.id,
                   rating=5).status_code == 201
    assert _review(client, headers, "pharmacy_order",
                   order.id).status_code == 409
    mine = client.get("/api/provider/reviews",
                      headers=_login(client, pharmacy_user)).get_json()
    assert mine["rating_summary"] == {"average": 5.0, "count": 1}
    # قائمة الصيدليات المشتركة تعرض المتوسط الحقيقي
    providers = client.get("/api/pharmacies/providers",
                           headers=headers).get_json()
    mine_row = [p for p in providers if p["id"] == reg.id][0]
    assert mine_row["rating_summary"] == {"average": 5.0, "count": 1}
    assert mine_row["user_id"] == pharmacy_user.id
