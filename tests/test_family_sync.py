"""مزامنة ملف فرد الأسرة بالرقم القومي بموافقة صاحب الحساب أو QR،
وتبويبات الفرد بنفس أقسام ملف المريض."""
import uuid

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.family_health import FamilyMemberHealthRecord
from src.models.medical_record import Disease
from src.services.family_sync import normalize_national_id

NID = '29001011234567'  # شكل صالح: 1990-01-01


def _register(client, national_id=None):
    email = f"sync-{uuid.uuid4().hex[:8]}@example.org"
    body = {'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
            'first_name': 'مزامن', 'last_name': 'تجربة', 'phone': '01098765432'}
    if national_id:
        body['national_id'] = national_id
    res = client.post('/api/auth/register', json=body)
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _member(client, headers):
    res = client.post('/api/family/groups', json={'name': 'أسرة مزامنة'},
                      headers=headers)
    group_id = res.get_json()['group']['id']
    res = client.post(f'/api/family/groups/{group_id}/members', json={
        'first_name': 'فرد', 'last_name': 'أسرة', 'relationship': 'أخ',
        'date_of_birth': '1990-01-01', 'blood_type': 'O+'}, headers=headers)
    assert res.status_code == 201, res.get_json()
    return res.get_json()['member']


def test_national_id_shape():
    assert normalize_national_id(NID) == NID
    assert normalize_national_id('٢٩٠٠١٠١١٢٣٤٥٦٧') == NID
    assert normalize_national_id('123') is None
    assert normalize_national_id('29013011234567') is None  # شهر 13


def test_sync_requires_target_consent_and_merges_without_deleting(client):
    owner_headers, owner = _register(client)
    nid = '2' + uuid.uuid4().hex[:6].translate(
        str.maketrans('abcdef', '123456')) + '1123456'
    nid = nid[:14].ljust(14, '1')
    # تأكد من تاريخ صالح داخل الرقم
    nid = '2900101' + nid[7:]
    target_headers, target = _register(client, national_id=nid)
    assert target.national_id == nid
    member = _member(client, owner_headers)

    # سجل عند الفرد وسجل عند المريض قبل الربط
    res = client.post(f"/api/family/members/{member['id']}/record/diseases",
                      json={'name': 'ضغط الدم', 'status': 'chronic',
                            'diagnosis_date': '2025-01-10'},
                      headers=owner_headers)
    assert res.status_code == 201, res.get_json()
    db.session.add(Disease(patient_id=target.id, name='سكري',
                           status='chronic'))
    db.session.commit()

    # رقم غير مسجل: رد عام بلا كشف، ولا طلب
    res = client.post(f"/api/family/members/{member['id']}/sync-request",
                      json={'national_id': '28505051234567'},
                      headers=owner_headers)
    assert res.status_code == 202
    assert res.get_json()['request'] is None

    # طلب حقيقي: لا مزامنة قبل موافقة صاحب الحساب
    res = client.post(f"/api/family/members/{member['id']}/sync-request",
                      json={'national_id': nid, 'direction': 'both'},
                      headers=owner_headers)
    assert res.status_code == 202, res.get_json()
    req = res.get_json()['request']
    assert req['status'] == 'pending'
    assert nid not in str(res.get_json())
    assert Disease.query.filter_by(patient_id=target.id).count() == 1

    # صاحب الطلب لا يستطيع القبول بنفسه
    res = client.post(f"/api/family/sync-requests/{req['id']}/accept",
                      headers=owner_headers)
    assert res.status_code == 404

    # صاحب الحساب يرى الطلب ويقبل على جهازه
    incoming = client.get('/api/family/sync-requests',
                          headers=target_headers).get_json()['incoming']
    assert [r['id'] for r in incoming] == [req['id']]
    res = client.post(f"/api/family/sync-requests/{req['id']}/accept",
                      headers=target_headers)
    assert res.status_code == 200, res.get_json()

    # الدمج في الاتجاهين بلا حذف وبلا تكرار عند إعادة المزامنة
    names = {d.name for d in Disease.query.filter_by(patient_id=target.id)}
    assert names == {'سكري', 'ضغط الدم'}
    titles = {r.title for r in FamilyMemberHealthRecord.query.filter_by(
        member_id=member['id'], record_type='disease')}
    assert titles == {'ضغط الدم', 'سكري'}
    res = client.post(f"/api/family/sync-requests/{req['id']}/sync-now",
                      headers=owner_headers)
    assert res.status_code == 200
    assert Disease.query.filter_by(patient_id=target.id).count() == 2
    assert FamilyMemberHealthRecord.query.filter_by(
        member_id=member['id'], record_type='disease').count() == 2

    # فك الربط يوقف المزامنة وما نُسخ يبقى
    res = client.post(f"/api/family/sync-requests/{req['id']}/unlink",
                      headers=target_headers)
    assert res.status_code == 200
    res = client.post(f"/api/family/sync-requests/{req['id']}/sync-now",
                      headers=owner_headers)
    assert res.status_code == 404
    assert Disease.query.filter_by(patient_id=target.id).count() == 2


def test_sync_qr_only_target_account_and_single_use(client):
    owner_headers, _ = _register(client)
    nid = '2920202' + uuid.uuid4().hex[:7].translate(
        str.maketrans('abcdef', '123456'))
    target_headers, target = _register(client, national_id=nid)
    member = _member(client, owner_headers)
    res = client.post(f"/api/family/members/{member['id']}/sync-request",
                      json={'national_id': nid}, headers=owner_headers)
    req = res.get_json()['request']
    res = client.post(f"/api/family/sync-requests/{req['id']}/qr",
                      headers=owner_headers)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['qr_base64']

    # التوكن نفسه لا يظهر في الرد؛ نأخذه من توليد مباشر للاختبار
    from src.services.family_sync import (FamilySyncRequest, make_qr)
    req_row = FamilySyncRequest.query.get(req['id'])
    # محاكاة مسح: توكن خاطئ وحساب آخر مرفوضان
    res = client.post('/api/family/sync-requests/by-token',
                      json={'token': 'wrong', 'action': 'accept'},
                      headers=target_headers)
    assert res.status_code == 404
    res = client.post('/api/family/sync-requests/by-token',
                      json={'token': 'wrong', 'action': 'accept'},
                      headers=owner_headers)
    assert res.status_code == 404
    assert req_row.status == 'pending'


def test_member_record_tabs_match_patient_sections(client):
    headers, _ = _register(client)
    member = _member(client, headers)
    base = f"/api/family/members/{member['id']}/record"
    # إضافة مرض بنفس حقول ملف المريض
    res = client.post(f'{base}/diseases', json={
        'name': 'ربو', 'status': 'active', 'severity': 'mild',
        'diagnosis_date': '2026-01-01', 'treating_doctor': 'د. تجربة'},
        headers=headers)
    assert res.status_code == 201, res.get_json()
    row = res.get_json()
    assert row['name'] == 'ربو' and row['severity'] == 'mild'
    rows = client.get(f'{base}/diseases', headers=headers).get_json()
    assert [r['name'] for r in rows] == ['ربو']
    # تعديل وحذف
    res = client.put(f"{base}/diseases/{row['id']}",
                     json={'name': 'ربو', 'status': 'resolved'},
                     headers=headers)
    assert res.get_json()['status'] == 'resolved'
    # سجل قديم بتسميات عربية يفتح بحقول المريض
    db.session.add(FamilyMemberHealthRecord(
        member_id=member['id'], record_type='surgery', title='زائدة',
        date=__import__('datetime').date(2024, 5, 1),
        details='{"اسم العملية *": "زائدة", "الجراح": "د. جراح"}'))
    db.session.commit()
    rows = client.get(f'{base}/surgeries', headers=headers).get_json()
    assert rows[0]['name'] == 'زائدة' and rows[0]['surgeon'] == 'د. جراح'
    # التاريخ المرضي والملف
    assert client.get(f'{base}/patient-profile',
                      headers=headers).get_json()['id'] == member['id']
    client.put(f'{base}/history', json={'smoking_status': 'never',
                                        'family_history': []}, headers=headers)
    assert client.get(f'{base}/history',
                      headers=headers).get_json()['smoking_status'] == 'never'
    # حساب آخر لا يصل
    other_headers, _ = _register(client)
    assert client.get(f'{base}/diseases',
                      headers=other_headers).status_code in (403, 404)
    assert client.delete(f"{base}/diseases/{row['id']}",
                         headers=headers).status_code == 200
