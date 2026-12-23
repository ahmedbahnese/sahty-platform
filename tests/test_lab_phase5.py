"""لوحة المعمل — مرحلة 5.

أنواع تحاليل مقسمة حسب فئاتها والمزارع بأنواعها بسعر ومتطلبات
(صيام/عينة/مدة نتيجة/قيود) من المعمل نفسه، سحب منزلي أو بالمعمل
بمناطق ورسوم زيارة منفصلة، صندوق بفلترة سحب منزلي وتحديد ميعاد
سحب، وحالات حتى نتيجة محمية لمخوّل فقط.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.lab_radiology import LabRequest
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db


def _make_user(user_type):
    email = f"l5-{user_type}-{uuid.uuid4().hex}@test.com"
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


def _make_lab(name="معمل الاختبار"):
    user = _make_user("lab")
    reg = ProviderRegistration(
        user_id=user.id, provider_type="lab", legal_name=name,
        license_number="L5-1", phone="01000000006",
        address="شارع المعمل", city="القاهرة", status="approved",
        details={})
    db.session.add(reg)
    db.session.commit()
    return user, reg


def _make_patient():
    user = _make_user("patient")
    patient = Patient(
        user_id=user.id, first_name="منى", last_name="علي",
        date_of_birth=datetime.date(1995, 1, 1), gender="female",
        national_id=f"L5{uuid.uuid4().hex[:12]}", phone="01000000005",
        email=user.email, address="عنوان")
    db.session.add(patient)
    db.session.commit()
    return user, patient


def test_lab_services_categories_cultures_and_home_fee(client):
    lab, lab_reg = _make_lab()
    token = _login(client, lab)
    response = client.post("/api/provider/services", headers=_h(token), json={
        "name": "مزرعة بول وحساسية", "category": "microbiology_cultures",
        "price": 450, "requirements": "عينة بول صباحية",
        "delivery_places": ["facility", "home"], "is_active": True,
        "details": {"culture_type": "مزرعة بول", "sample_type": "بول",
                    "fasting_hours": 0, "result_duration": "3 أيام",
                    "restrictions": "لا مضاد حيوي قبل العينة بـ48 ساعة",
                    "home_collection": True, "home_fee": 80,
                    "service_areas": ["مدينة نصر", "مصر الجديدة"]}})
    assert response.status_code == 201, response.get_json()
    service = response.get_json()["service"]
    assert service["price"] == 450
    assert service["details"]["home_fee"] == 80  # رسوم زيارة منفصلة
    assert service["details"]["culture_type"] == "مزرعة بول"

    # فئة غير صالحة للمعمل تُرفض، وسعر فارغ = يحدد عند الطلب
    assert client.post("/api/provider/services", headers=_h(token), json={
        "name": "x", "category": "clinic_visit"}).status_code == 400
    response = client.post("/api/provider/services", headers=_h(token), json={
        "name": "صورة دم كاملة", "category": "hematology",
        "details": {"sample_type": "دم", "fasting_hours": 8}})
    assert response.get_json()["service"]["price"] is None
    assert response.get_json()["service"]["price_label"] == "السعر يحدد عند الطلب"


def test_lab_inbox_home_filter_schedule_and_statuses(client):
    lab, lab_reg = _make_lab()
    token = _login(client, lab)
    patient_user, patient = _make_patient()
    home_req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="سكر صائم", lab_center_name="معمل الاختبار",
        provider_registration_id=lab_reg.id, home_collection=True, collection_address="مدينة نصر",
        status="requested")
    center_req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="صورة دم", lab_center_name="معمل الاختبار",
        provider_registration_id=lab_reg.id, home_collection=False, status="requested")
    other_req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="سكر", lab_center_name="معمل آخر",
        home_collection=True, status="requested")
    db.session.add_all([home_req, center_req, other_req])
    db.session.commit()

    inbox = client.get("/api/provider/inbox?home=1",
                       headers=_h(token)).get_json()
    ids = [i["entity_id"] for i in inbox["items"]
           if i["entity_type"] == "lab_request"]
    assert home_req.id in ids
    assert center_req.id not in ids
    assert other_req.id not in ids  # معمل آخر لا يظهر

    # تحديد ميعاد سحب منزلي مستقبلي + إشعار، وماضٍ يُرفض
    when = (datetime.datetime.utcnow() + datetime.timedelta(days=1)) \
        .replace(hour=9, minute=0, second=0, microsecond=0)
    response = client.post(
        f"/api/provider/lab/requests/{home_req.id}/schedule",
        headers=_h(token), json={"scheduled_datetime": when.isoformat(),
                                 "home_collection": True})
    assert response.status_code == 200, response.get_json()
    past = (datetime.datetime.utcnow() - datetime.timedelta(days=1)).isoformat()
    assert client.post(f"/api/provider/lab/requests/{home_req.id}/schedule",
                       headers=_h(token),
                       json={"scheduled_datetime": past}).status_code == 400

    # قبول ثم تم سحب العينة من الصندوق
    for target in ("accepted", "under_review"):
        response = client.post(
            f"/api/provider/inbox/lab_request/{home_req.id}/transition",
            headers=_h(token), json={"to_status": target})
        assert response.status_code == 200, response.get_json()
    db.session.refresh(home_req)
    assert home_req.status == "sample_collected"

    # رفض بلا سبب ممنوع
    response = client.post(
        f"/api/provider/inbox/lab_request/{center_req.id}/transition",
        headers=_h(token), json={"to_status": "rejected"})
    assert response.status_code == 400


def test_lab_result_protected_for_authorized_only(client):
    lab, lab_reg = _make_lab()
    token = _login(client, lab)
    patient_user, patient = _make_patient()
    stranger = _make_user("patient")
    req = LabRequest(
        patient_id=patient.id, requesting_user_id=patient_user.id,
        test_name="سكر صائم", lab_center_name="معمل الاختبار",
        provider_registration_id=lab_reg.id, status="approved")
    db.session.add(req)
    db.session.commit()
    # المعمل المختار يرفع النتيجة
    response = client.post(f"/api/lab-requests/{req.id}/results",
                           headers=_h(token),
                           json={"result_value": "95", "result_unit": "mg/dL"})
    assert response.status_code == 200, response.get_json()
    # غريب لا يرى الطلب/النتيجة، وصاحبه يراه
    stoken = _login(client, stranger)
    assert client.get(f"/api/lab-requests/{req.id}",
                      headers=_h(stoken)).status_code in (403, 404)
    ptoken = _login(client, patient_user)
    assert client.get(f"/api/lab-requests/{req.id}",
                      headers=_h(ptoken)).status_code == 200
