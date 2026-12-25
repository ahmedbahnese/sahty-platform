"""تعديلات المريض 2026-12-19: بدائل دواء، ربط عائلة بالهاتف بموافقة،
حذف إشعار طوارئ مغلق."""
import uuid

from src.services.ai_knowledge import lookup_drug_info
from src.models.terms import CURRENT_TERMS_VERSION


def _register(client, phone):
    email = f"pm-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'مريض', 'phone': phone,
    })
    assert res.status_code == 201, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def test_drug_alternatives_distribution_tips_no_dosage():
    label = {
        'set_id': 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',
        'openfda': {
            'brand_name': ['BrandOne'], 'generic_name': ['testdrug'],
            'manufacturer_name': ['Labs'], 'dosage_form': ['TABLET'],
            'route': ['ORAL'], 'pharm_class_epc': ['Test Class']},
        'drug_interactions': ['Interacts with alcohol.'],
        'how_supplied': ['Supplied in bottles of 30.'],
        'storage_and_handling': ['Store at room temperature.'],
        'information_for_patients': ['Tell your doctor about all medicines.'],
        'dosage_and_administration': ['Take 999 mg every hour.'],
    }
    other = dict(label)
    other['openfda'] = dict(label['openfda'], brand_name=['BrandTwo'])

    def fetcher(search):
        if 'generic_name' in search and 'BrandOne' not in search:
            return [label, other]
        return [label]

    result = lookup_drug_info('testdrug', fetcher=fetcher)
    assert result['found'] is True
    assert result['alternatives'] == ['BrandTwo']
    assert 'bottles' in result['sections']['distribution']['text']
    assert 'Tell your doctor' in result['sections']['patient_tips']['text']
    assert 'Interacts' in result['sections']['drug_interactions']['text']
    assert '999 mg' not in str(result)


def test_family_link_by_phone_requires_target_consent(client):
    phone = '01055554444'
    owner = _register(client, '01066667777')
    group = client.post('/api/family/groups', headers=owner,
                        json={'name': 'عائلة الربط'}).get_json()['group']
    member = client.post(
        f"/api/family/groups/{group['id']}/members", headers=owner,
        json={'first_name': 'قريب', 'last_name': 'العائلة',
              'relationship': 'أخ', 'phone': phone}).get_json()['member']
    # لا حساب بعد برقم الفرد: لا ربط صامت.
    assert member['linked_user_id'] is None

    target = _register(client, phone)
    reqs = client.get('/api/family/link-requests',
                      headers=target).get_json()['requests']
    assert len(reqs) == 1
    # صاحب الرقم وحده يقرر: المالك لا يقبل نيابة عنه.
    assert client.post(
        f"/api/family/link-requests/{reqs[0]['id']}/accept",
        headers=owner).status_code == 404
    res = client.post(
        f"/api/family/link-requests/{reqs[0]['id']}/accept", headers=target)
    assert res.status_code == 200, res.get_json()
    members = client.get(f"/api/family/groups/{group['id']}/members",
                         headers=owner).get_json()['members']
    assert members[0]['linked_user_id'] is not None


def test_delete_emergency_alert_only_after_resolved(client):
    headers = _register(client, '01077778888')
    sos = client.post('/api/emergency/sos', headers=headers, json={})
    assert sos.status_code == 201, sos.get_json()
    alert_id = sos.get_json()['alert']['id']
    # النشط لا يُحذف قبل غلقه.
    assert client.delete(f'/api/emergency/alerts/{alert_id}',
                         headers=headers).status_code == 400
    assert client.put(f'/api/emergency/alerts/{alert_id}/resolve',
                      headers=headers).status_code == 200
    assert client.delete(f'/api/emergency/alerts/{alert_id}',
                         headers=headers).status_code == 200
    alerts = client.get('/api/emergency/alerts', headers=headers).get_json()
    assert all(a['id'] != alert_id for a in alerts)
