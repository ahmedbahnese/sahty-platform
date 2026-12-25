"""طباعة الفرد كالمريض، التاريخ المرضي كبطاقات دائمًا، والموقع كله كتطبيق."""
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


from src.models.terms import CURRENT_TERMS_VERSION
def test_patient_history_defaults_like_family_member(client):
    email = f"hist-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'تاريخ', 'last_name': 'مرضي', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    headers = {'Authorization': f"Bearer {res.get_json()['token']}"}
    # قبل أي إدخال: نفس شكل فرد العائلة (بطاقات بقيم فارغة) لا حالة فارغة
    data = client.get('/api/medical-record/history', headers=headers).get_json()
    assert data == {'family_history': []}
    res = client.put('/api/medical-record/history', json={
        'smoking_status': 'never', 'chronic_conditions': 'ضغط',
        'family_history': [{'disease': 'سكري', 'relation': 'أب', 'notes': ''}],
    }, headers=headers)
    assert res.status_code == 200
    data = client.get('/api/medical-record/history', headers=headers).get_json()
    assert data['chronic_conditions'] == 'ضغط'
    assert data['family_history'][0]['disease'] == 'سكري'


def test_family_print_uses_patient_print_document():
    family = (ROOT / 'src/pages/FamilyHealthPage.jsx').read_text()
    assert 'printMedicalDocument' in family
    assert 'window.print()' not in family
    # لا فراغ جانبي: لا حشوة شريط ثابت ولا شريط ثابت مكتبي
    app = (ROOT / 'src/App.jsx').read_text()
    assert 'lg:pl-72' not in app
    sidebar = (ROOT / 'src/components/RoleSidebar.jsx').read_text()
    assert 'fixed bottom-0 left-0 top-16' not in sidebar


def test_whole_site_installable_app():
    manifest = json.loads((ROOT / 'public/manifest.webmanifest').read_text())
    assert manifest['orientation'] == 'any'  # كمبيوتر وهاتف
    assert manifest['scope'] == '/' and manifest['start_url'] == '/'
    urls = {s['url'] for s in manifest['shortcuts']}
    assert {'/emergency', '/directory', '/doctors', '/appointments',
            '/medical-record', '/ai-assistant'} <= urls
    vite = (ROOT / 'vite.config.js').read_text()
    assert 'index|react-vendor' in vite  # precache أساسي فقط، الباقي عند الحاجة
    sw = (ROOT / 'public/sw.js').read_text()
    assert 'sahty-shell-v12' in sw
    assert 'never cached' in sw  # بيانات المرضى لا تُخزن أبدًا
