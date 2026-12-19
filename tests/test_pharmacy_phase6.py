"""لوحة الصيدلية — مرحلة 6.

منتجات بفئات (أدوية/عناية شخصية/أطفال/مستلزمات) بسعر وتوفر
ومخزون محدث من الصيدلية نفسها — مخزون صفر أو قديم لا يظهر
متوفرًا — توصيل بمناطق ورسوم وأوقات أو عدم إتاحته، تحضير/صرف
بمراجعة وصفة عند اللزوم لا صرف آلي، وطلبات موحدة برفض بسبب.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.medication import PharmacyOrder
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.provider_foundation import ProviderService
from src.models.user import User, db


def _make_user(user_type):
    email = f"p6-{user_type}-{uuid.uuid4().hex}@test.com"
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


def _make_pharmacy():
    user = _make_user("pharmacy")
    reg = ProviderRegistration(
        user_id=user.id, provider_type="pharmacy",
        legal_name="صيدلية الاختبار", license_number="P6-1",
        phone="01000000004", address="شارع الصيدلية", city="القاهرة",
        status="approved", details={})
    db.session.add(reg)
    db.session.commit()
    return user, reg


def test_pharmacy_categories_stock_and_delivery(client):
    pharmacy, _ = _make_pharmacy()
    token = _login(client, pharmacy)
    for category, name in (("medicines", "باراسيتامول 500"),
                           ("personal_care", "شامبو طبي"),
                           ("baby", "حفاضات أطفال"),
                           ("supplies", "شاش معقم")):
        response = client.post("/api/provider/services",
                               headers=_h(token), json={
                                   "name": name, "category": category,
                                   "price": 50, "is_active": True,
                                   "delivery_places": ["pickup", "delivery"],
                                   "details": {
                                       "stock_quantity": 10,
                                       "stock_unit": "علبة",
                                       "delivery_enabled": True,
                                       "delivery_zones": ["مدينة نصر"],
                                       "delivery_fee": 25,
                                       "delivery_times": ["10ص-10م"],
                                       "requires_prescription":
                                           category == "medicines"}})
        assert response.status_code == 201, response.get_json()
        details = response.get_json()["service"]["details"]
        assert details["stock_updated_at"]  # ختم خادمي لحداثة المخزون
    assert client.post("/api/provider/services", headers=_h(token), json={
        "name": "x", "category": "hematology"}).status_code == 400

    # العرض العام بفلترة فئة
    public = client.get(
        f"/api/provider/public/pharmacy/{pharmacy.id}?category=baby")
    assert public.status_code == 200, public.get_json()
    services = public.get_json()["services"]
    assert [s["name"] for s in services] == ["حفاضات أطفال"]
    assert services[0]["available"] is True


def test_stale_or_zero_stock_not_shown_available(client):
    pharmacy, _ = _make_pharmacy()
    token = _login(client, pharmacy)
    zero = client.post("/api/provider/services", headers=_h(token), json={
        "name": "دواء نافد", "category": "medicines", "is_active": True,
        "details": {"stock_quantity": 0}}).get_json()["service"]
    stale = client.post("/api/provider/services", headers=_h(token), json={
        "name": "دواء قديم المخزون", "category": "medicines",
        "is_active": True,
        "details": {"stock_quantity": 5}}).get_json()["service"]
    row = ProviderService.query.get(stale["id"])
    details = dict(row.details)
    details["stock_updated_at"] = (
        datetime.datetime.utcnow() - datetime.timedelta(days=30)).isoformat()
    row.details = details
    db.session.commit()
    public = client.get(f"/api/provider/public/pharmacy/{pharmacy.id}")
    by_name = {s["name"]: s for s in public.get_json()["services"]}
    assert by_name["دواء نافد"]["available"] is False
    assert by_name["دواء قديم المخزون"]["available"] is False
    assert by_name["دواء قديم المخزون"]["stock_stale"] is True
    assert zero["details"]["stock_quantity"] == 0


def test_pharmacy_order_reject_reason_and_no_auto_dispense(client):
    pharmacy, reg = _make_pharmacy()
    token = _login(client, pharmacy)
    patient_user = _make_user("patient")
    patient = Patient(
        user_id=patient_user.id, first_name="عمر", last_name="سامي",
        date_of_birth=datetime.date(1990, 5, 5), gender="male",
        national_id=f"P6{uuid.uuid4().hex[:12]}", phone="01000000003",
        email=patient_user.email, address="عنوان")
    db.session.add(patient)
    db.session.commit()
    order = PharmacyOrder(
        patient_id=patient.id, order_type="manual",
        medications_json='[{"name":"دواء","quantity":"1"}]',
        preferred_pharmacy_id=reg.id, fulfillment_method="pickup",
        status="pending")
    db.session.add(order)
    db.session.commit()
    # رفض بلا سبب ممنوع؛ بسبب عدم توفر/مراجعة ينجح
    response = client.post(
        f"/api/provider/inbox/pharmacy_order/{order.id}/transition",
        headers=_h(token), json={"to_status": "rejected"})
    assert response.status_code == 400
    response = client.post(
        f"/api/provider/inbox/pharmacy_order/{order.id}/transition",
        headers=_h(token),
        json={"to_status": "rejected", "note": "غير متوفر حاليًا"})
    assert response.status_code == 200, response.get_json()
    db.session.refresh(order)
    assert order.status == "cancelled"
    assert order.cancelled_reason == "غير متوفر حاليًا"
    assert order.dispensed_at is None  # لا صرف آلي
