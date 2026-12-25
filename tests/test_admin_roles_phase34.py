"""أدوار المدير مرحلتا 3-4: زيارة منزلية + حالات/سجل/بيانات.

اختبار ثلاثي لكل بند: صحيح / مرفوض برسالة عربية ومدخلات باقية /
API مباشر يرفضه الخادم بنفس القاعدة.
"""
import pathlib
import uuid

from werkzeug.security import generate_password_hash

from src.models.notification import Notification
from src.models.patient import Patient
from src.models.professional import NursingServiceRequest
from src.models.provider import ProviderRegistration
from src.models.provider_foundation import (
    UNIFIED_STATUS_LABELS_AR, actor_label_of, record_request_event)
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.routes.provider_foundation import normalize_clinics
from src.services.home_care import (
    description_without_contact, home_care_receiving_reason,
    short_patient_name)
from tests.test_home_care_phase1 import _nurse, _open_payload, _patient

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _user(user_type, username=None):
    email = f"p34-{uuid.uuid4().hex}@test.com"
    user = User(username=username or email.split("@")[0], email=email,
                password_hash=generate_password_hash("Secure123!"),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {"Authorization": f"Bearer {token}"}


def _order(client, headers, **over):
    payload = _open_payload(
        patient_price_amount=200,
        description="حقنة عضل — كلمني على 01012345678 أو a@b.com",
        **over)
    res = client.post("/api/orders/home_care", headers=headers,
                      json=payload)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["order"]


# ── مرحلة 3: سبب تغطية واحد ──────────────────────────────────
def test_coverage_single_reason_nurse_and_admin(client):
    nurse, _, _, nurse_h = _nurse(coverage=False)
    mine = client.get("/api/provider/home-care-coverage",
                      headers=nurse_h).get_json()
    assert mine["reason_code"] == "coverage_incomplete"
    assert mine["message_ar"] == mine["reason_ar"]
    assert mine["receiving"] is False
    # نفس السبب حرفيًا في الإدارة
    db.session.add(ProviderRegistration(
        user_id=nurse.id, provider_type="nurse",
        legal_name="ممرضة رعاية", license_number="LIC-1",
        phone="01000000001", address="", city="", status="approved",
        details={}))
    db.session.commit()
    _, admin_h = _user("super_admin")
    rows = client.get("/api/admin/providers?provider_type=nurse",
                      headers=admin_h).get_json()
    row = next(r for r in rows if r["user_id"] == nurse.id)
    assert row["home_care_receiving"]["reason_ar"] == mine["reason_ar"]
    # خارج المنطقة سبب واحد آخر، وعرض API مباشر من خارجه مرفوض
    _, _, headers = _patient()
    inside, _, _, _ = _nurse()
    order = _order(client, headers)
    outside = home_care_receiving_reason(
        inside.id, governorate="الجيزة", city="الدقي")
    assert outside["code"] == "outside_coverage"
    outsider, _, _, outsider_h = _nurse(area="المعادي")
    res = client.post(f"/api/orders/home_care/{order['id']}/offers",
                      headers=outsider_h, json={
                          "accept_patient_price": True,
                          "duration_minutes": 60})
    assert res.status_code in (403, 404)


# ── مرحلة 3: كارت صندوق + تفاصيل برقمها + سعر مريض ───────────
def test_inbox_card_detail_url_and_patient_price(client):
    _, _, headers = _patient()
    nurse, _, _, nurse_h = _nurse()
    order = _order(client, headers)
    oid = order["id"]
    # سعر مريض مكتوب لا «يحدد عند الطلب» في أي سطح
    assert "200" in order["price"]["total_label"]
    assert "يحدد عند الطلب" not in order["price"]["total_label"]
    item = db.session.get(NursingServiceRequest, oid)
    assert "يحدد عند الطلب" not in item.to_dict()["price_label"]
    assert item.to_dict()["detail_url"] == f"/orders/home_care/{oid}"

    inbox = client.get("/api/provider/orders?kind=home_care",
                       headers=nurse_h).get_json()["orders"]
    card = next(o for o in inbox if o["id"] == oid)["inbox_card"]
    assert card["patient_name"] == "مريض ر."
    assert card["area_label"] == "مدينة نصر"
    assert card["approx_time"] or card["scheduled_at"]
    assert "01012345678" not in card["description"]
    assert "a@b.com" not in card["description"]
    assert "حقنة عضل" in card["description"]
    assert "200" in card["patient_price_label_ar"]
    assert card["service_type"]
    assert card["detail_url"] == f"/orders/home_care/{oid}"
    # صندوق المزود الموحد بنفس الكارت والرابط
    unified = client.get("/api/provider/inbox",
                         headers=nurse_h).get_json()["items"]
    entry = next(i for i in unified if i["entity_id"] == oid)
    assert entry["detail_path"] == f"/orders/home_care/{oid}"
    assert entry["inbox_card"]["patient_name"] == "مريض ر."
    assert "completed" not in entry["allowed_transitions"]
    # إشعار يفتح الطلب برقمه لا /nursing
    note = Notification(user_id=nurse.id, title="طلب", message="x",
                        type="nursing", reference_id=oid,
                        reference_type="nursing_request")
    note.user = nurse
    assert note.target_url == f"/orders/home_care/{oid}"
    # API: غير مستلم لا يفتح التفاصيل
    _, _, _, stranger_h = _nurse(area="المعادي")
    assert client.get(f"/api/orders/home_care/{oid}",
                      headers=stranger_h).status_code == 404
    assert short_patient_name("أحمد محمد علي") == "أحمد ع."
    assert "010" not in description_without_contact(
        "اتصل 01012345678 ضروري")


# ── مرحلة 3: قبول/اقتراح بسبب + اعتذار بسبب بلا اسم ──────────
def test_offer_accept_counter_reason_and_decline_reason(client):
    _, _, headers = _patient()
    nurse1, _, _, nurse1_h = _nurse()
    nurse2, _, _, nurse2_h = _nurse()
    order = _order(client, headers)
    oid = order["id"]
    # اقتراح مختلف بلا سبب: مرفوض ولا عرض يُحفظ
    bad = client.post(f"/api/orders/home_care/{oid}/offers",
                      headers=nurse1_h, json={
                          "counter": True, "price_egp": 250,
                          "duration_minutes": 60})
    assert bad.status_code == 400
    assert "سبب" in bad.get_json()["message"]
    good = client.post(f"/api/orders/home_care/{oid}/offers",
                       headers=nurse1_h, json={
                           "counter": True, "price_egp": 250,
                           "duration_minutes": 60,
                           "price_change_reason": "مسافة أطول"})
    assert good.status_code == 201, good.get_json()
    # قبول سعر المريض كما هو
    accepted_price = client.post(
        f"/api/orders/home_care/{oid}/offers", headers=nurse2_h,
        json={"accept_patient_price": True, "duration_minutes": 45})
    assert accepted_price.status_code == 201
    assert accepted_price.get_json()["offer"]["price_egp"] == 200
    # اعتذار: السبب للمريض، الاسم لا
    nurse3, _, _, nurse3_h = _nurse()
    declined = client.post(f"/api/orders/home_care/{oid}/decline",
                           headers=nurse3_h, json={
                               "reason_code": "other",
                               "note": "عندي وردية ليلية"})
    assert declined.status_code == 200, declined.get_json()
    detail = client.get(f"/api/orders/home_care/{oid}",
                        headers=headers).get_json()["order"]
    assert detail["provider_rejections"]["count"] == 1
    assert "وردية ليلية" in detail["provider_rejections"]["reason_ar"]
    assert "ممرضة رعاية" not in str(
        detail["provider_rejections"])


# ── مرحلة 3/4: إتمام لا قبل قبول + رفض حرفي بلا ثابت ─────────
def test_no_complete_before_accept_and_literal_reject(client):
    patient_user, _, headers = _patient()
    nurse, _, _, nurse_h = _nurse()
    legacy = NursingServiceRequest(
        patient_id=patient_user.id, requested_nurse_id=nurse.id,
        service_type="زيارة تمريض منزلية", description="وصف",
        address="عنوان", status="PENDING")
    db.session.add(legacy)
    db.session.commit()
    # إتمام قبل قبول مرفوض API مباشر
    res = client.post(f"/api/nursing/requests/{legacy.id}/complete",
                      headers=nurse_h, json={})
    assert res.status_code == 404
    # رفض بلا سبب مرفوض والحالة لا تتغير
    res = client.post(f"/api/nursing/requests/{legacy.id}/reject",
                      headers=nurse_h, json={})
    assert res.status_code == 400
    db.session.expire_all()
    assert db.session.get(
        NursingServiceRequest, legacy.id).status == "PENDING"
    # سبب فعلي حرفي يصل للمريض كما هو — لا ثابت
    reason = "الموعد يتعارض مع ورديتي في المستشفى"
    res = client.post(f"/api/nursing/requests/{legacy.id}/reject",
                      headers=nurse_h, json={"reason": reason})
    assert res.status_code == 200, res.get_json()
    mine = client.get("/api/nursing/requests",
                      headers=headers).get_json()["requests"]
    row = next(r for r in mine if r["id"] == legacy.id)
    assert row["rejection_reason"] == reason
    assert row["status_label_ar"] == "مرفوض"
    # طلب عروض: لا إتمام مباشر حتى بعد الإسناد
    order = _order(client, headers)
    res = client.post(
        f"/api/nursing/requests/{order['id']}/complete",
        headers=nurse_h, json={})
    assert res.status_code == 409
    # صندوق موحد: رفض بلا سبب مرفوض
    legacy2 = NursingServiceRequest(
        patient_id=patient_user.id, requested_nurse_id=nurse.id,
        service_type="زيارة", address="عنوان", status="PENDING")
    db.session.add(legacy2)
    db.session.commit()
    res = client.post(
        f"/api/provider/inbox/nursing_request/{legacy2.id}/transition",
        headers=nurse_h, json={"to_status": "rejected", "note": ""})
    assert res.status_code == 400


# ── مرحلة 4: فاعل فعلي ودوره + تسميات واحدة ──────────────────
def test_actor_actual_name_role_and_labels(client):
    patient_user, _, headers = _patient()
    nurse, _, _, nurse_h = _nurse()
    order = _order(client, headers)
    detail = client.get(f"/api/orders/home_care/{order['id']}",
                        headers=headers).get_json()["order"]
    labels = [e.get("actor_label_ar") for e in detail["timeline"]]
    assert any(label and "مريض رعاية" in label and "مريض" in label
               for label in labels), labels
    assert all("admin" not in (label or "") for label in labels)
    assert all(e["to_status_label_ar"] for e in detail["timeline"])
    # اسم مخزن «admin» قديم لا يظهر؛ بلا اسم حقيقي = غير مسجل
    ghost, _ = _user("super_admin", username="admin")
    assert actor_label_of(ghost, "pharmacy", "admin") == \
        "غير مسجل — صيدلية"
    record_request_event(
        "nursing_request", order["id"], "PENDING",
        changed_by=patient_user, provider_role="nurse",
        unified_to_status="submitted")
    db.session.commit()
    # تسمية مجهولة عربية لا كود
    assert UNIFIED_STATUS_LABELS_AR.get(
        "weird", "حالة غير معروفة") == "حالة غير معروفة"
    # قاموس واحد: لا قواميس حالة محلية في الصفحات المعنية
    for rel in ("src/pages/ConsultationsPage.jsx",
                "src/pages/NursingDashboardPage.jsx",
                "src/pages/ProviderWorkspacePage.jsx",
                "src/pages/VaccinationPage.jsx"):
        text = (ROOT / rel).read_text()
        assert "lib/statusLabels" in text, rel
        assert "غير متاح حاليًا' })" not in text
    labels_js = (ROOT / "src/lib/statusLabels.js").read_text()
    assert "حالة غير معروفة" in labels_js


# ── مرحلة 4: بروفايل/بانر/إحداثيات ───────────────────────────
def test_profile_banner_missing_and_location_states(client):
    pharm, pharm_h = _user("pharmacy")
    reg = ProviderRegistration(
        user_id=pharm.id, provider_type="pharmacy",
        legal_name="صيدلية النور", license_number="ADMIN-ROLE-9",
        phone="01000000001", address="", city="", status="approved",
        details={})
    db.session.add(reg)
    db.session.commit()
    assert reg.to_dict()["license_number"] == ""
    profile = client.get("/api/provider/profile",
                         headers=pharm_h).get_json()["profile"]
    assert profile["entity_display_name"] == "صيدلية النور"
    assert profile["license_number"] == ""
    assert {m["field"] for m in profile["missing_fields"]} == \
        {"city", "address"}
    assert profile["location_state"] == "none"
    public = client.get(
        f"/api/provider/public/pharmacy/{pharm.id}").get_json()
    assert public["profile"]["entity_display_name"] == "صيدلية النور"
    assert "license_number" not in public["profile"]
    assert "missing_fields" not in public["profile"]
    assert "city" not in public["profile"]  # فارغ يُخفى لا «غير متاح»
    # عنوان بلا إحداثي
    res = client.put("/api/provider/profile", headers=pharm_h, json={
        "display_name": "صيدلية النور", "address": "شارع 9",
        "city": "القاهرة", "latitude": None, "longitude": None})
    assert res.status_code == 200, res.get_json()
    profile = res.get_json()["profile"]
    assert profile["location_state"] == "address_only"
    assert profile["map_url"] is None
    # إحداثي خارج مصر: 400 ولا يُحفظ
    res = client.put("/api/provider/profile", headers=pharm_h, json={
        "latitude": 48.85, "longitude": 2.35})
    assert res.status_code == 400
    profile = client.get("/api/provider/profile",
                         headers=pharm_h).get_json()["profile"]
    assert profile["location_state"] == "address_only"
    # موقع دقيق
    res = client.put("/api/provider/profile", headers=pharm_h, json={
        "latitude": 30.05, "longitude": 31.25})
    assert res.status_code == 200
    profile = res.get_json()["profile"]
    assert profile["location_state"] == "precise"
    assert "30.05,31.25" in profile["map_url"]
    # حذف الإحداثي يزيل الخريطة فورًا
    res = client.put("/api/provider/profile", headers=pharm_h, json={
        "latitude": None, "longitude": None})
    assert res.get_json()["profile"]["map_url"] is None
    # عيادات طبيب: الحالات الثلاث نفسها
    clinics = normalize_clinics([
        {"name": "أ", "address": "شارع", "city": "القاهرة",
         "latitude": 30.05, "longitude": 31.25},
        {"name": "ب", "address": "شارع", "city": "القاهرة"},
        {"name": "ج"},
        {"name": "د", "latitude": 48.85, "longitude": 2.35},
    ])
    assert [c["location_state"] for c in clinics] == [
        "precise", "address_only", "none", "none"]
    assert clinics[0]["map_url"] and clinics[1]["map_url"] is None
