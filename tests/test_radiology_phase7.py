"""لوحة الأشعة — مرحلة 7.

أنواع أشعة مقسمة حسب فئاتها بسعر ومتطلبات وتحضير من المركز نفسه،
أشعة منزلية أو بالمركز بمناطق ورسوم، صندوق بفلترة منزلية وتحديد
ميعاد، وحالات حتى تقرير لمصرحين فقط.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.lab_radiology import RadiologyRequest
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db


def _make_user(user_type):
    email = f"r7-{user_type}-{uuid.uuid4().hex}@test.com"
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


def _make_center():
    user = _make_user("radiology_center")
    reg = ProviderRegistration(
        user_id=user.id, provider_type="radiology_center",
        legal_name="مركز أشعة الاختبار", license_number="R7-1",
        phone="01000000002", address="شارع المركز", city="القاهرة",
        status="approved", details={})
    db.session.add(reg)
    db.session.commit()
    return user, reg


def _make_patient():
    user = _make_user("patient")
    patient = Patient(
        user_id=user.id, first_name="ليلى", last_name="حسن",
        date_of_birth=datetime.date(1988, 3, 3), gender="female",
        national_id=f"R7{uuid.uuid4().hex[:12]}", phone="01000000001",
        email=user.email, address="عنوان")
    db.session.add(patient)
    db.session.commit()
    return user, patient


def test_radiology_services_categories_preparation_home(client):
    center, center_reg = _make_center()
    token = _login(client, center)
    response = client.post("/api/provider/services", headers=_h(token), json={
        "name": "أشعة سينية على الصدر", "category": "xray", "price": 300,
        "requirements": "إزالة المعادن", "is_active": True,
        "delivery_places": ["facility", "home"],
        "details": {"preparation": "لا تحضير خاص", "contrast": False,
                    "result_duration": "نفس اليوم",
                    "home_service": True, "home_fee": 150,
                    "service_areas": ["مدينة نصر"]}})
    assert response.status_code == 201, response.get_json()
    details = response.get_json()["service"]["details"]
    assert details["home_service"] is True
    assert details["home_fee"] == 150
    assert client.post("/api/provider/services", headers=_h(token), json={
        "name": "x", "category": "medicines"}).status_code == 400
    response = client.post("/api/provider/services", headers=_h(token), json={
        "name": "رنين مغناطيسي", "category": "mri",
        "details": {"preparation": "صيام 4 ساعات عند الصبغة",
                    "contrast": True,
                    "restrictions": "يُمنع مع منظم ضربات القلب"}})
    assert response.get_json()["service"]["price"] is None


def test_radiology_inbox_home_filter_schedule_report_protected(client):
    center, center_reg = _make_center()
    token = _login(client, center)
    patient_user, patient = _make_patient()
    home_req = RadiologyRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        scan_type="xray", body_part="صدر",
        radiology_center_name="مركز أشعة الاختبار",
        provider_registration_id=center_reg.id, home_service=True, home_address="مدينة نصر", status="requested")
    center_req = RadiologyRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        scan_type="ct", body_part="بطن",
        radiology_center_name="مركز أشعة الاختبار",
        provider_registration_id=center_reg.id, home_service=False, status="requested")
    db.session.add_all([home_req, center_req])
    db.session.commit()

    inbox = client.get("/api/provider/inbox?home=1",
                       headers=_h(token)).get_json()
    ids = [i["entity_id"] for i in inbox["items"]
           if i["entity_type"] == "radiology_request"]
    assert home_req.id in ids and center_req.id not in ids

    when = (datetime.datetime.utcnow() + datetime.timedelta(days=2)) \
        .replace(hour=11, minute=0, second=0, microsecond=0)
    response = client.post(
        f"/api/provider/radiology/requests/{home_req.id}/schedule",
        headers=_h(token), json={"scheduled_datetime": when.isoformat(),
                                 "home_service": True})
    assert response.status_code == 200, response.get_json()

    # قبول من الصندوق، ورفض بلا سبب ممنوع
    response = client.post(
        f"/api/provider/inbox/radiology_request/{home_req.id}/transition",
        headers=_h(token), json={"to_status": "accepted"})
    assert response.status_code == 200, response.get_json()
    assert client.post(
        f"/api/provider/inbox/radiology_request/{center_req.id}/transition",
        headers=_h(token), json={"to_status": "rejected"}).status_code == 400

    # تقرير لمصرحين فقط: غريب لا يرى الطلب
    stranger = _make_user("patient")
    stoken = _login(client, stranger)
    assert client.get(f"/api/radiology-requests/{home_req.id}",
                      headers=_h(stoken)).status_code in (403, 404)
    ptoken = _login(client, patient_user)
    assert client.get(f"/api/radiology-requests/{home_req.id}",
                      headers=_h(ptoken)).status_code == 200
