"""لوحة التمريض — مرحلة 2.

بروفايل بمناطق خدمة وتواصل وبيانات مهنية، خدمات تمريض بتصنيفات
وأسعار من المزود نفسه تظهر مفعّلة فقط، طلب موجّه لممرض/خدمة يخضع
لساعات العمل ولا يراه ممرض آخر، خصوصية الطلبات العامة، وتقييمات
برد/إبلاغ/مراجعة إدارة من دون بيانات مريض حساسة.
"""
import datetime
import uuid

from werkzeug.security import generate_password_hash

from src.models.patient import Patient
from src.models.professional import NurseProfile, NursingServiceRequest
from src.models.provider_foundation import ProviderReview
from src.models.user import User, db


def _make_user(user_type):
    email = f"n2-{user_type}-{uuid.uuid4().hex}@test.com"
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
        national_id=f"N2{uuid.uuid4().hex[:12]}", phone="01000000003",
        email=user.email)
    db.session.add(patient)
    db.session.commit()
    return user


def _make_nurse(published=True):
    user = _make_user("nurse")
    nurse = NurseProfile(
        user_id=user.id, full_name="ممرضة اختبار",
        qualification="بكالوريوس تمريض",
        license_number=f"N2-{uuid.uuid4().hex[:8]}",
        credentials={"published": published}, is_active=True)
    db.session.add(nurse)
    db.session.commit()
    return user, nurse


def test_nurse_profile_areas_contact_and_professional(client):
    user, nurse = _make_nurse()
    token = _login(client, user)
    response = client.put("/api/provider/profile", headers=_h(token), json={
        "display_name": "ممرضة اختبار",
        "specialty": "بكالوريوس تمريض — رعاية منزلية",
        "service_areas": ["مدينة نصر", "مصر الجديدة"],
        "contact_methods": {"whatsapp": "01012345678",
                            "email": "nurse@test.com"},
        "professional_details": {"experience_years": 6,
                                 "languages": "العربية والإنجليزية",
                                 "gender": "ممرضة"},
        "phones": ["01012345678"]})
    assert response.status_code == 200, response.get_json()
    profile = response.get_json()["profile"]
    assert profile["service_areas"] == ["مدينة نصر", "مصر الجديدة"]
    assert profile["contact_methods"]["whatsapp"] == "01012345678"
    assert profile["professional_details"]["experience_years"] == 6
    assert profile["license_number"] == ""  # مخفي؛ الاعتماد بالمستند
    # سنوات خبرة غير صالحة تُرفض
    bad = client.put("/api/provider/profile", headers=_h(token), json={
        "professional_details": {"experience_years": 500}})
    assert bad.status_code == 400
    # العرض العام: بلا رقم ترخيص
    public = client.get(f"/api/provider/public/nurse/{user.id}")
    assert public.status_code == 200, public.get_json()
    assert "license_number" not in public.get_json()["profile"]
    assert public.get_json()["profile"]["service_areas"]


def test_nursing_services_categories_and_public_visibility(client):
    user, _nurse = _make_nurse()
    token = _login(client, user)
    created = client.post("/api/provider/services", headers=_h(token), json={
        "name": "رعاية منزلية — إقامة يوم كامل",
        "category": "home_care_stay", "price": 800,
        "duration_minutes": 24 * 60, "requirements": "سرير طبي",
        "delivery_places": ["home"], "is_active": True})
    assert created.status_code == 201, created.get_json()
    hidden = client.post("/api/provider/services", headers=_h(token), json={
        "name": "زيارة تمريضية", "category": "home_visit",
        "delivery_places": ["home", "other"], "is_active": False})
    assert hidden.status_code == 201
    assert hidden.get_json()["service"]["price"] is None
    assert hidden.get_json()["service"]["price_label"] == \
        "السعر يحدد عند الطلب"
    bad = client.post("/api/provider/services", headers=_h(token), json={
        "name": "خدمة", "category": "not_a_category"})
    assert bad.status_code == 400

    nurses = client.get("/api/nursing/nurses").get_json()["nurses"]
    mine = [n for n in nurses if n["user_id"] == user.id]
    assert len(mine) == 1
    names = [s["name"] for s in mine[0]["services"]]
    assert names == ["رعاية منزلية — إقامة يوم كامل"]  # المفعّلة فقط
    assert "license_number" not in mine[0]


def test_unpublished_flag_alone_does_not_hide_approved_nurse(client):
    # بند 1: نفس بوابة الأطباء — نشط + معتمد، وpublished ليس شرطًا
    # مستقلًا. سجل دور المدير غير المنشور وحده يبقى مخفيًا.
    user, _nurse = _make_nurse(published=False)
    nurses = client.get("/api/nursing/nurses").get_json()["nurses"]
    assert any(n["user_id"] == user.id for n in nurses)
    assert client.get(
        f"/api/provider/public/nurse/{user.id}").status_code == 200

    admin_user = _make_user("admin")
    db.session.add(NurseProfile(
        user_id=admin_user.id, full_name="مدير المنصة",
        qualification="", license_number=f"ADMIN-ROLE-{admin_user.id}",
        credentials={"admin_role_account": True, "published": False},
        is_active=True))
    db.session.commit()
    nurses = client.get("/api/nursing/nurses").get_json()["nurses"]
    assert all(n["user_id"] != admin_user.id for n in nurses)
    assert client.get(
        f"/api/provider/public/nurse/{admin_user.id}").status_code == 404


def _nurse_with_service(client):
    user, _nurse = _make_nurse()
    token = _login(client, user)
    service = client.post("/api/provider/services", headers=_h(token), json={
        "name": "زيارة تمريض منزلية", "category": "home_visit",
        "price": 300, "duration_minutes": 60,
        "delivery_places": ["home"], "is_active": True}).get_json()["service"]
    return user, token, service


def test_targeted_request_hours_privacy_and_inbox(client):
    nurse_user, nurse_token, service = _nurse_with_service(client)
    other_user, _ = _make_nurse()
    other_token = _login(client, other_user)
    patient = _make_patient()
    patient_token = _login(client, patient)

    # ساعات عمل: الاثنين فقط 9-17
    client.put("/api/provider/working-hours", headers=_h(nurse_token), json={
        "working_hours": [{
            "day_of_week": 0, "start_time": "09:00",
            "end_time": "17:00", "is_open": True}]})
    monday = datetime.date(2027, 1, 4)  # اثنين
    assert monday.weekday() == 0
    # خارج الساعات (الثلاثاء) يُرفض خادميًا
    bad = client.post("/api/nursing/requests", headers=_h(patient_token),
                      json={
                          "service_type": "زيارة", "address": "عنوان سري",
                          "nurse_id": nurse_user.id,
                          "provider_service_id": service["id"],
                          "scheduled_at": "2027-01-05T10:00"})
    assert bad.status_code == 400, bad.get_json()

    created = client.post(
        "/api/nursing/requests", headers=_h(patient_token), json={
            "service_type": "زيارة", "address": "12 شارع سري",
            "description": "تفاصيل حالة حساسة",
            "nurse_id": nurse_user.id,
            "provider_service_id": service["id"],
            "scheduled_at": "2027-01-04T10:00"})
    assert created.status_code == 201, created.get_json()
    item = created.get_json()["request"]
    assert item["service_type"] == "زيارة تمريض منزلية"
    assert item["price_snapshot"] == 300
    assert item["requested_nurse_id"] == nurse_user.id

    # ممرض آخر: لا يراه في قائمته ولا صندوقه ولا يقبله
    other_list = client.get(
        "/api/nursing/requests", headers=_h(other_token)).get_json()
    assert all(r["id"] != item["id"] for r in other_list["requests"])
    other_inbox = client.get(
        "/api/provider/inbox", headers=_h(other_token)).get_json()
    assert all(i["entity_id"] != item["id"] for i in other_inbox["items"])
    assert client.post(
        f"/api/nursing/requests/{item['id']}/accept",
        headers=_h(other_token), json={}).status_code == 404

    # الممرض الموجَّه له يراه في الصندوق مع إمكانية الرفض
    inbox = client.get(
        "/api/provider/inbox", headers=_h(nurse_token)).get_json()
    mine = [i for i in inbox["items"] if i["entity_id"] == item["id"]]
    assert len(mine) == 1
    assert "rejected" in mine[0]["allowed_transitions"]


def test_pool_request_privacy_before_accept(client):
    patient = _make_patient()
    patient_token = _login(client, patient)
    created = client.post(
        "/api/nursing/requests", headers=_h(patient_token), json={
            "service_type": "زيارة تمريض منزلية", "address": "عنوان خاص",
            "description": "حالة حساسة جدًا"})
    assert created.status_code == 201
    item_id = created.get_json()["request"]["id"]

    nurse_user, _ = _make_nurse()
    nurse_token = _login(client, nurse_user)
    rows = client.get(
        "/api/nursing/requests", headers=_h(nurse_token)).get_json()
    row = [r for r in rows["requests"] if r["id"] == item_id][0]
    assert row["description"] is None
    assert row["address"] == ""
    inbox = client.get(
        "/api/provider/inbox", headers=_h(nurse_token)).get_json()
    entry = [i for i in inbox["items"] if i["entity_id"] == item_id][0]
    assert entry["subtitle"] == ""
    assert entry["patient_name"] == "سارة"  # الاسم الأول فقط قبل القبول


def test_review_lifecycle_reply_report_moderation(client):
    nurse_user, nurse_token, service = _nurse_with_service(client)
    patient = _make_patient()
    patient_token = _login(client, patient)
    created = client.post(
        "/api/nursing/requests", headers=_h(patient_token), json={
            "service_type": "زيارة", "address": "عنوان",
            "nurse_id": nurse_user.id,
            "provider_service_id": service["id"]})
    item_id = created.get_json()["request"]["id"]

    # لا تقييم قبل الاكتمال
    early = client.post(f"/api/nursing/requests/{item_id}/review",
                        headers=_h(patient_token), json={"rating": 5})
    assert early.status_code == 400

    assert client.post(f"/api/nursing/requests/{item_id}/accept",
                       headers=_h(nurse_token), json={}).status_code == 200
    assert client.post(f"/api/nursing/requests/{item_id}/complete",
                       headers=_h(nurse_token),
                       json={"visit_notes": "تمت"}).status_code == 200
    # إتمام ثانٍ مرفوض
    assert client.post(f"/api/nursing/requests/{item_id}/complete",
                       headers=_h(nurse_token), json={}).status_code == 404

    review = client.post(f"/api/nursing/requests/{item_id}/review",
                         headers=_h(patient_token),
                         json={"rating": 5, "comment": "رعاية ممتازة"})
    assert review.status_code == 201, review.get_json()
    review_id = review.get_json()["review"]["id"]
    # خصوصية: الاسم الأول وحرف من الأخير فقط
    assert review.get_json()["review"]["reviewer_name"] == "سارة م."
    # مرة واحدة فقط
    assert client.post(f"/api/nursing/requests/{item_id}/review",
                       headers=_h(patient_token),
                       json={"rating": 1}).status_code == 409

    # يظهر للعامة مع متوسط التقييم
    nurses = client.get("/api/nursing/nurses").get_json()["nurses"]
    mine = [n for n in nurses if n["user_id"] == nurse_user.id][0]
    assert mine["rating_summary"] == {"average": 5.0, "count": 1}
    assert mine["reviews"][0]["comment"] == "رعاية ممتازة"

    # رد الممرض
    reply = client.post(f"/api/provider/reviews/{review_id}/reply",
                        headers=_h(nurse_token),
                        json={"reply": "شكرًا لثقتك"})
    assert reply.status_code == 200, reply.get_json()

    # إبلاغ: يختفي من العام حتى مراجعة الإدارة
    report = client.post(f"/api/provider/reviews/{review_id}/report",
                         headers=_h(nurse_token),
                         json={"reason": "تعليق مخالف"})
    assert report.status_code == 200
    nurses = client.get("/api/nursing/nurses").get_json()["nurses"]
    mine = [n for n in nurses if n["user_id"] == nurse_user.id][0]
    assert mine["reviews"] == []
    assert mine["rating_summary"]["count"] == 0
    # الممرض نفسه ما زال يراه بحالته
    own = client.get("/api/provider/reviews",
                     headers=_h(nurse_token)).get_json()
    assert own["reviews"][0]["status"] == "reported"

    # مريض لا يراجع التقييمات المُبلَّغة
    assert client.get("/api/provider/reviews/reported",
                      headers=_h(patient_token)).status_code == 403
    admin = _make_user("admin")
    admin_token = _login(client, admin)
    reported = client.get("/api/provider/reviews/reported",
                          headers=_h(admin_token)).get_json()
    assert any(r["id"] == review_id for r in reported["reviews"])
    restored = client.post(
        f"/api/provider/reviews/{review_id}/moderate",
        headers=_h(admin_token), json={"action": "restore"})
    assert restored.status_code == 200
    assert db.session.get(ProviderReview, review_id).status == "visible"
