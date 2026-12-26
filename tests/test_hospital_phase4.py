"""لوحة المستشفى — مرحلة 4.

استقبال طلبات منفصلة (إسعاف/طوارئ بحد أدنى بيانات وليست بديل
طوارئ رسمية، تحاليل، أشعة، صيدلية) بقبول/رفض بسبب وسجل زمني
وتصعيد، ضبط أولوية ومسار إشعار قبل تفعيل الإسعاف، ومستخدمون
فرعيون لنفس حساب المستشفى بصلاحيات خادمية (مدير/ريسبشن/معمل/
صيدلية/أشعة) وكلمة سر مؤقتة وإجبار تغيير أول دخول وتدقيق.
"""
import uuid

from werkzeug.security import generate_password_hash

from src.models.provider import ProviderRegistration
from src.models.provider_foundation import HospitalProviderDepartment
DEPTS={}
from src.models.user import User, db


def _make_user(user_type, password="Secure123!"):
    email = f"h4-{user_type}-{uuid.uuid4().hex}@test.com"
    user = User(username=email.split("@")[0], email=email,
                password_hash=generate_password_hash(password),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, user, password="Secure123!"):
    response = client.post("/api/auth/login", json={
        "identifier": user.email, "password": password})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _make_hospital():
    user = _make_user("hospital")
    reg = ProviderRegistration(
        user_id=user.id, provider_type="hospital",
        legal_name="مستشفى الاختبار", license_number="H4-1",
        phone="01000000007", address="شارع المستشفى", city="القاهرة",
        status="approved", details={})
    db.session.add(reg)
    db.session.commit()
    for dtype in ("lab", "radiology", "pharmacy"):
        dept = HospitalProviderDepartment(
            hospital_user_id=user.id, provider_registration_id=reg.id,
            department_type=dtype, name=f"قسم {dtype}",
            accepting_orders=True)
        db.session.add(dept); db.session.commit()
        DEPTS[(user.id, dtype)] = dept.id
    return user, reg


def test_ambulance_requires_priority_and_notification_setup(client):
    hospital, _ = _make_hospital()
    token = _login(client, hospital)
    patient = _make_user("patient")
    ptoken = _login(client, patient)

    # قبل الضبط: لا تفعيل، وطلب الإسعاف مرفوض مع إرشاد 123
    response = client.put("/api/provider/hospital/settings",
                          headers=_h(token), json={"ambulance_enabled": True})
    assert response.status_code == 400
    response = client.post("/api/provider/hospital/requests",
                           headers=_h(ptoken), json={
                               "hospital_user_id": hospital.id,
                               "request_type": "ambulance",
                               "patient_name": "مريض", "contact_phone": "0100",
                               "priority": "urgent"})
    assert response.status_code == 409
    assert "123" in response.get_json()["message"]

    # ضبط الأولوية ومسار الإشعار ثم التفعيل
    response = client.put("/api/provider/hospital/settings",
                          headers=_h(token), json={
                              "priority_levels": ["critical", "urgent"],
                              "notification_path": "both",
                              "escalation_minutes": 15,
                              "ambulance_enabled": True,
                              "emergency_enabled": True})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["settings"]["configured"] is True

    # أولوية غير مضبوطة تُرفض، والمضبوطة تُقبل بحد أدنى بيانات
    response = client.post("/api/provider/hospital/requests",
                           headers=_h(ptoken), json={
                               "hospital_user_id": hospital.id,
                               "request_type": "ambulance",
                               "patient_name": "مريض", "contact_phone": "0100",
                               "priority": "routine"})
    assert response.status_code == 400
    response = client.post("/api/provider/hospital/requests",
                           headers=_h(ptoken), json={
                               "hospital_user_id": hospital.id,
                               "request_type": "ambulance",
                               "patient_name": "مريض", "contact_phone": "0100",
                               "priority": "urgent",
                               "description": "ألم صدر"})
    assert response.status_code == 201, response.get_json()
    assert "123" in response.get_json()["disclaimer"]
    assert "national_id" not in response.get_json()["request"]


def test_hospital_requests_separated_accept_reject_escalate(client):
    hospital, _ = _make_hospital()
    token = _login(client, hospital)
    patient = _make_user("patient")
    ptoken = _login(client, patient)
    ids = {}
    for rtype in ("lab", "radiology", "pharmacy"):
        response = client.post("/api/provider/hospital/requests",
                               headers=_h(ptoken), json={
                                   "hospital_user_id": hospital.id,
                                   "request_type": rtype,
                                   "department_id": DEPTS[(hospital.id, rtype)],
                                   "patient_name": "مريض",
                                   "contact_phone": "0100"})
        assert response.status_code == 201, response.get_json()
        ids[rtype] = response.get_json()["request"]["id"]

    listing = client.get("/api/provider/hospital/requests?type=lab",
                         headers=_h(token)).get_json()
    assert [r["request_type"] for r in listing["requests"]] == ["lab"]
    assert listing["counts"]["radiology"] == 1

    # رفض بلا سبب ممنوع، وبسبب ينجح ويُسجَّل
    response = client.post(
        f"/api/provider/hospital/requests/{ids['lab']}/transition",
        headers=_h(token), json={"action": "rejected"})
    assert response.status_code == 400
    response = client.post(
        f"/api/provider/hospital/requests/{ids['lab']}/transition",
        headers=_h(token),
        json={"action": "rejected", "note": "التحليل غير متاح اليوم"})
    assert response.status_code == 200
    assert response.get_json()["request"]["rejection_reason"]

    # تصعيد ثم قبول ثم إتمام، والسجل الزمني في الصندوق
    for action in ("escalated", "accepted", "completed"):
        response = client.post(
            f"/api/provider/hospital/requests/{ids['radiology']}/transition",
            headers=_h(token), json={"action": action})
        assert response.status_code == 200, response.get_json()
    assert response.get_json()["request"]["escalation_level"] == 1
    history = client.get(
        f"/api/provider/inbox/hospital_request/{ids['radiology']}/history",
        headers=_h(token))
    assert history.status_code == 200, history.get_json()
    assert len(history.get_json()["history"]) >= 3


def test_hospital_staff_permissions_server_side(client):
    hospital, _ = _make_hospital()
    token = _login(client, hospital)
    patient = _make_user("patient")
    ptoken = _login(client, patient)
    for rtype in ("lab", "pharmacy"):
        client.post("/api/provider/hospital/requests", headers=_h(ptoken),
                    json={"hospital_user_id": hospital.id,
                          "request_type": rtype,
                          "department_id": DEPTS[(hospital.id, rtype)],
                                   "department_id": DEPTS[(hospital.id, rtype)], "patient_name": "مريض",
                          "contact_phone": "0100"})

    # المدير يضيف مستخدم معمل بكلمة سر مؤقتة مولّدة تظهر مرة واحدة
    email = f"lab-{uuid.uuid4().hex}@test.com"
    response = client.post("/api/provider/hospital/staff",
                           headers=_h(token), json={
                               "email": email, "display_name": "فني المعمل",
                               "permission": "lab"})
    assert response.status_code == 201, response.get_json()
    temp = response.get_json()["temp_password"]
    assert response.get_json()["staff"]["must_change_password"] is True

    # أول دخول: مجبر على تغيير كلمة السر قبل أي استخدام
    member = User.query.filter_by(email=email).first()
    mtoken = _login(client, member, password=temp)
    blocked = client.get("/api/provider/hospital/requests",
                         headers=_h(mtoken))
    assert blocked.status_code == 403
    assert blocked.get_json().get("must_change_password") is True
    changed = client.post("/api/auth/change-password", headers=_h(mtoken),
                          json={"current_password": temp,
                                "new_password": "NewSecure123!"})
    assert changed.status_code == 200, changed.get_json()
    mtoken = _login(client, member, password="NewSecure123!")

    # صلاحية المعمل: طلبات التحاليل فقط، ولا إدارة مستخدمين/بروفايل
    listing = client.get("/api/provider/hospital/requests",
                         headers=_h(mtoken)).get_json()
    assert listing["permission"] == "lab"
    assert {r["request_type"] for r in listing["requests"]} == {"lab"}
    assert client.post("/api/provider/hospital/staff", headers=_h(mtoken),
                       json={"email": f"x-{uuid.uuid4().hex}@test.com",
                             "permission": "reception"}).status_code == 403
    assert client.put("/api/provider/profile", headers=_h(mtoken),
                      json={"display_name": "تعديل ممنوع"}).status_code == 403
    assert client.get("/api/provider/hospital/audit",
                      headers=_h(mtoken)).status_code == 403
    # لكنه يرى بروفايل مستشفاه (حساب المالك) لا بروفايلًا فارغًا
    profile = client.get("/api/provider/profile",
                         headers=_h(mtoken)).get_json()["profile"]
    assert profile["display_name"] == "مستشفى الاختبار"

    # تدقيق المدير يحمل إنشاء المستخدم
    audit = client.get("/api/provider/hospital/audit",
                       headers=_h(token)).get_json()["audit"]
    assert any(a["action"] == "staff_created" for a in audit)


def test_reception_sees_all_and_other_hospital_isolated(client):
    hospital, _ = _make_hospital()
    other, _ = _make_hospital()
    token = _login(client, hospital)
    patient = _make_user("patient")
    ptoken = _login(client, patient)
    client.post("/api/provider/hospital/requests", headers=_h(ptoken),
                json={"hospital_user_id": hospital.id, "request_type": "lab",
                      "department_id": DEPTS[(hospital.id, "lab")],
                      "patient_name": "مريض", "contact_phone": "0100"})
    email = f"rec-{uuid.uuid4().hex}@test.com"
    client.post("/api/provider/hospital/staff", headers=_h(token), json={
        "email": email, "permission": "reception",
        "temp_password": "TempPass123!"})
    member = User.query.filter_by(email=email).first()
    mtoken = _login(client, member, password="TempPass123!")
    client.post("/api/auth/change-password", headers=_h(mtoken), json={
        "current_password": "TempPass123!", "new_password": "NewSecure123!"})
    mtoken = _login(client, member, password="NewSecure123!")
    listing = client.get("/api/provider/hospital/requests",
                         headers=_h(mtoken)).get_json()
    assert len(listing["requests"]) == 1
    # مستشفى آخر لا يرى الطلب
    otoken = _login(client, other)
    listing = client.get("/api/provider/hospital/requests",
                         headers=_h(otoken)).get_json()
    assert listing["requests"] == []
