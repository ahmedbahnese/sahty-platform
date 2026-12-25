"""إضافة دواء بلا شرطة أخيرة، سن موحد، وتقرير شامل واحد بـQR الطوارئ."""
import uuid
from datetime import date

from src.services.age import calc_age
from src.models.terms import CURRENT_TERMS_VERSION


def _register(client):
    email = f"med{uuid.uuid4().hex[:8]}@example.org"
    r = client.post('/api/auth/register', json={
        'first_name': 'أحمد', 'last_name': 'تجربة', 'email': email,
        'password': 'password123', 'phone': '01098765432',
        'date_of_birth': '1996-12-20', 'gender': 'male', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
    })
    assert r.status_code in (200, 201), r.get_json()
    return r.get_json()['token']


def test_add_medication_without_trailing_slash(client):
    token = _register(client)
    h = {'Authorization': f'Bearer {token}'}
    r = client.post('/api/medications', headers=h, json={
        'name': 'بانادول', 'dosage': '500mg', 'frequency': 'مرة يومياً',
        'start_date': '2026-12-19', 'schedule_times': ['08:00'],
    })
    assert r.status_code == 201, r.get_json()
    assert r.get_json()['success'] is True
    r = client.get('/api/medications', headers=h)
    assert r.status_code == 200
    assert any(m['name'] == 'بانادول' for m in r.get_json()['medications'])


def test_calc_age_birthday_boundary():
    assert calc_age(date(1996, 12, 20), date(2026, 12, 19)) == 29
    assert calc_age(date(1996, 12, 20), date(2026, 12, 20)) == 30
    assert calc_age(None) is None


def test_dob_edit_reflects_in_report_and_clinical_summary(client):
    token = _register(client)
    h = {'Authorization': f'Bearer {token}'}
    r = client.put('/api/auth/profile', headers=h,
                   json={'date_of_birth': '2000-01-01'})
    assert r.status_code == 200, r.get_json()
    expected = calc_age(date(2000, 1, 1))
    rep = client.get('/api/medical-record/report', headers=h).get_json()
    assert rep['patient']['date_of_birth'] == '2000-01-01'
    assert rep['patient']['age'] == expected
    summ = client.get('/api/medical-record/clinical-summary', headers=h).get_json()
    assert summ['patient']['date_of_birth'] == '2000-01-01'
    assert summ['patient']['age'] == expected


def test_public_token_is_emergency_share_token(client):
    token = _register(client)
    h = {'Authorization': f'Bearer {token}'}
    tok = client.get('/api/medical-record/public-token', headers=h).get_json()
    assert tok['enabled'] is True and tok['token']
    pub = client.get(f"/api/medical-record/public/{tok['token']}")
    assert pub.status_code == 200
    assert pub.get_json()['read_only'] is True
