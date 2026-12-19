"""المخزون والفصائل — مرحلة 8.

وحدات بفصيلة ومكون ورقم كيس فريد وتبرع وانتهاء وحالة، فحص
وتوافق بنتيجة ووقت ومن أجراه وبروتوكول — لا تشابه فصيلة فقط —
منع صرف منتهية/محجوزة، طلبات بتحقق وتوافق وقبول/رفض بسبب
وتدقيق، تنبيهات قرب انتهاء وانخفاض، وطلبات متبرعين بخصوصية.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.blood_bank import BloodRequest
from src.models.provider import ProviderRegistration
from src.models.user import User, db


def _make_user(user_type):
    email = f"b8-{user_type}-{uuid.uuid4().hex}@test.com"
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


def _make_bank():
    user = _make_user("blood_bank")
    reg = ProviderRegistration(
        user_id=user.id, provider_type="blood_bank",
        legal_name="بنك دم الاختبار", license_number="B8-1",
        phone="01000000000", address="شارع البنك", city="القاهرة",
        status="approved", details={})
    db.session.add(reg)
    db.session.commit()
    return user, reg


def _future(days=20):
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


def _add_unit(client, token, bag="BAG-1", expiry=None, status="available"):
    return client.post("/api/provider/blood/units", headers=_h(token), json={
        "bag_number": bag, "blood_type": "O+", "component": "red_cells",
        "donation_date": datetime.date.today().isoformat(),
        "expiry_date": expiry or _future(), "storage_location": "ثلاجة 1",
        "status": status})


def _make_request():
    req = BloodRequest(
        blood_type="O+", units_needed=1, component_type="red_cells",
        urgency_level="urgent", patient_name="مريض", hospital_name="مستشفى",
        contact_phone="0100", document_status="forwarded",
        needed_by_date=datetime.datetime.utcnow() + datetime.timedelta(days=1),
        status="active")
    db.session.add(req)
    db.session.commit()
    return req


def test_units_unique_bag_expiry_and_alerts(client):
    bank, _ = _make_bank()
    token = _login(client, bank)
    assert _add_unit(client, token).status_code == 201
    assert _add_unit(client, token).status_code == 409  # رقم كيس مكرر
    # وحدة منتهية لا تُتاح
    past = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    assert _add_unit(client, token, bag="BAG-OLD",
                     expiry=past).status_code == 400
    # قرب انتهاء يظهر في التنبيهات
    _add_unit(client, token, bag="BAG-SOON", expiry=_future(3))
    listing = client.get("/api/provider/blood/units",
                         headers=_h(token)).get_json()
    bags = [u["bag_number"] for u in listing["alerts"]["expiring_soon"]]
    assert "BAG-SOON" in bags
    # غريب (مريض) لا يصل للمخزون
    patient = _make_user("patient")
    assert client.get("/api/provider/blood/units",
                      headers=_h(_login(client, patient))).status_code == 403


def test_compatibility_required_before_accept_and_dispense(client):
    bank, _ = _make_bank()
    token = _login(client, bank)
    unit = _add_unit(client, token).get_json()["unit"]
    req = _make_request()
    # قبول بلا توافق ممنوع، وتوافق بلا بروتوكول ممنوع
    assert client.post(
        f"/api/provider/blood/requests/{req.id}/decision",
        headers=_h(token), json={"action": "accept",
                                 "blood_unit_id": unit["id"]}).status_code == 400
    assert client.post(
        f"/api/provider/blood/requests/{req.id}/compatibility",
        headers=_h(token), json={"blood_unit_id": unit["id"],
                                 "result": "compatible"}).status_code == 400
    response = client.post(
        f"/api/provider/blood/requests/{req.id}/compatibility",
        headers=_h(token), json={
            "blood_unit_id": unit["id"], "result": "compatible",
            "protocol": "توافق متقاطع مخبري معتمد"})
    assert response.status_code == 201, response.get_json()
    check = response.get_json()["check"]
    assert check["performed_by_name"] and check["performed_at"]

    response = client.post(
        f"/api/provider/blood/requests/{req.id}/decision",
        headers=_h(token), json={"action": "accept",
                                 "blood_unit_id": unit["id"]})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["unit"]["status"] == "reserved"
    # محجوزة لطلب آخر لا تُصرف له
    other = _make_request()
    assert client.put(f"/api/provider/blood/units/{unit['id']}",
                      headers=_h(token), json={
                          "action": "dispense",
                          "blood_request_id": other.id}).status_code == 409
    # صرف لطلبها بعد التوافق ينجح
    response = client.put(f"/api/provider/blood/units/{unit['id']}",
                          headers=_h(token), json={
                              "action": "dispense",
                              "blood_request_id": req.id})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["unit"]["status"] == "dispensed"


def test_expired_unit_cannot_dispense_and_reject_reason(client):
    bank, _ = _make_bank()
    token = _login(client, bank)
    unit = _add_unit(client, token, bag="BAG-EXP",
                     expiry=_future(1)).get_json()["unit"]
    req = _make_request()
    client.post(f"/api/provider/blood/requests/{req.id}/compatibility",
                headers=_h(token), json={
                    "blood_unit_id": unit["id"], "result": "compatible",
                    "protocol": "بروتوكول معتمد"})
    from src.models.provider_foundation import BloodUnit
    row = BloodUnit.query.get(unit["id"])
    row.expiry_date = datetime.date.today() - datetime.timedelta(days=1)
    db.session.commit()
    assert client.put(f"/api/provider/blood/units/{unit['id']}",
                      headers=_h(token), json={
                          "action": "dispense",
                          "blood_request_id": req.id}).status_code == 400
    # رفض طلب بلا سبب ممنوع
    assert client.post(f"/api/provider/blood/requests/{req.id}/decision",
                       headers=_h(token),
                       json={"action": "reject"}).status_code == 400
    assert client.post(f"/api/provider/blood/requests/{req.id}/decision",
                       headers=_h(token), json={
                           "action": "reject",
                           "note": "لا وحدات متوافقة حاليًا"}).status_code == 200


def test_donor_offers_privacy_and_services(client):
    bank, _ = _make_bank()
    token = _login(client, bank)
    donor = _make_user("patient")
    dtoken = _login(client, donor)
    # بلا موافقة: لا رقم اتصال للبنك
    response = client.post("/api/provider/blood/donation-offers",
                           headers=_h(dtoken), json={
                               "blood_bank_user_id": bank.id,
                               "blood_type": "A+", "city": "القاهرة",
                               "contact_phone": "01111111111",
                               "consent_contact": False})
    assert response.status_code == 201, response.get_json()
    offers = client.get("/api/provider/blood/donation-offers",
                        headers=_h(token)).get_json()["offers"]
    assert offers and "contact_phone" not in offers[0]
    # بموافقة: يظهر الرقم
    client.post("/api/provider/blood/donation-offers", headers=_h(dtoken),
                json={"blood_bank_user_id": bank.id, "blood_type": "A+",
                      "city": "القاهرة", "contact_phone": "01222222222",
                      "consent_contact": True})
    offers = client.get("/api/provider/blood/donation-offers",
                        headers=_h(token)).get_json()["offers"]
    assert any(o.get("contact_phone") == "01222222222" for o in offers)
    # خدمات = أنواع دم ومكونات بسعر واشتراطات من البنك
    response = client.post("/api/provider/services", headers=_h(token), json={
        "name": "كريات دم حمراء O+", "category": "red_cells", "price": 800,
        "is_active": True,
        "details": {"blood_type": "O+", "component": "red_cells",
                    "conditions": "طلب رسمي مختوم من المستشفى"}})
    assert response.status_code == 201, response.get_json()
    assert client.post("/api/provider/services", headers=_h(token), json={
        "name": "x", "category": "xray"}).status_code == 400
