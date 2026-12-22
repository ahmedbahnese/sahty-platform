"""قاموس أدوية: استيراد/بحث/بدائل/حساسة/أسعار/صلاحيات."""
import uuid

from werkzeug.security import generate_password_hash

from src.models.drugs import Drug, PharmacyDrug, ensure_drug_tables
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.drug_dictionary import import_drugs, normalize_ingredient

ROWS = [
    {'commercial_name_en': 'PANADOL EXTRA 500 MG 24 F.C. TABS.',
     'commercial_name_ar': 'بانادول إكسترا',
     'scientific_name': 'PARACETAMOL+CAFFEINE',
     'manufacturer': 'GSK', 'drug_class': 'ANALGESIC',
     'route': 'ORAL.SOLID', 'price_egp': '50'},
    {'commercial_name_en': 'ADOL EXTRA 500 MG 20 TABS.',
     'commercial_name_ar': 'أدول إكسترا',
     'scientific_name': 'CAFFEINE + PARACETAMOL(ACETAMINOPHEN)',
     'manufacturer': 'ACDIMA', 'drug_class': 'ANALGESIC',
     'route': 'ORAL.SOLID', 'price_egp': '30'},
    {'commercial_name_en': 'PANADOL 500 MG SYRUP',
     'commercial_name_ar': 'بانادول شراب',
     'scientific_name': 'PARACETAMOL',
     'manufacturer': 'GSK', 'drug_class': 'ANALGESIC',
     'route': 'ORAL.LIQUID', 'price_egp': '40'},
    {'commercial_name_en': 'MAREVAN 5 MG 100 TABS.',
     'commercial_name_ar': 'ماريفان',
     'scientific_name': 'WARFARIN SODIUM',
     'manufacturer': 'ORION', 'drug_class': 'ANTICOAGULANT',
     'route': 'ORAL.SOLID', 'price_egp': '25'},
]


def test_import_idempotent_no_overwrite(client):
    ensure_drug_tables()
    first = import_drugs(ROWS)
    assert first['inserted'] == 4
    changed = [dict(r, price_egp='999') for r in ROWS]
    second = import_drugs(changed)
    assert second['inserted'] == 0 and second['skipped'] == 4
    panadol = Drug.query.filter_by(
        name_en='PANADOL EXTRA 500 MG 24 F.C. TABS.').first()
    assert panadol.reference_price_egp == 50  # لا استبدال أسعار قائمة
    assert panadol.strength == '500 MG' and panadol.dosage_form == 'أقراص'
    assert normalize_ingredient('B + A') == 'a + b'


def test_search_arabic_english_partial_and_alternatives(client):
    import_drugs(ROWS)
    ar = client.get('/api/drugs/search?q=بانادول').get_json()['drugs']
    assert ar and ar[0]['name_ar'].startswith('بانادول')
    en = client.get('/api/drugs/search?q=panadol extra').get_json()['drugs']
    assert en and 'PANADOL EXTRA' in en[0]['name_en']
    assert len(en) <= 20
    panadol = next(d for d in en if 'EXTRA' in d['name_en'])
    alt = client.get(
        f"/api/drugs/{panadol['id']}/alternatives").get_json()
    assert alt['title'] == 'بدائل بنفس المادة الفعالة'
    names = [d['name_en'] for d in alt['alternatives']]
    assert any('ADOL EXTRA' in n for n in names)
    # تركيبة كاملة فقط: بانادول وحده بلا كافيين ليس بديلًا
    assert not any('SYRUP' in n for n in names)


def test_sensitive_warning(client):
    import_drugs(ROWS)
    drugs = client.get('/api/drugs/search?q=ماريفان').get_json()['drugs']
    assert drugs and drugs[0]['sensitive'] is True
    assert 'موافقة الطبيب أو الصيدلي' in drugs[0]['message']


def test_pharmacy_price_permissions(client):
    import_drugs(ROWS)
    drug = Drug.query.filter_by(name_ar='بانادول إكسترا').first()

    def make(user_type, approved=False):
        user = User(email=f'drug-{uuid.uuid4().hex}@test.com',
                    password_hash=generate_password_hash('x'),
                    user_type=user_type, is_active=True)
        db.session.add(user)
        db.session.flush()
        if approved:
            db.session.add(ProviderRegistration(
                user_id=user.id, provider_type='pharmacy',
                legal_name='صيدلية النور', license_number='P1',
                phone='010', address='عنوان', city='القاهرة',
                status='approved'))
        token, _ = _issue_session(user)
        db.session.commit()
        return user, {'Authorization': f'Bearer {token}'}

    _, patient_headers = make('patient')
    denied = client.post('/api/drugs/pharmacy', headers=patient_headers,
                         json={'drug_id': drug.id, 'price_egp': 55})
    assert denied.status_code == 403
    _, pharmacy_headers = make('pharmacy', approved=True)
    ok = client.post('/api/drugs/pharmacy', headers=pharmacy_headers,
                     json={'drug_id': drug.id, 'price_egp': 55,
                           'stock_quantity': 7, 'is_available': True})
    assert ok.status_code == 200, ok.get_json()
    offers = ok.get_json()['drug']['pharmacy_offers']
    assert offers and offers[0]['price_egp'] == 55
    assert offers[0]['stock_quantity'] == 7
    # السعر المرجعي لم يتغير بسعر الصيدلية
    assert ok.get_json()['drug']['reference_price_egp'] == 50


def test_import_resume_chunks(client):
    rows = [dict(r, commercial_name_en='RESUME ' + r['commercial_name_en'])
            for r in ROWS]
    first = import_drugs(rows, batch_size=2, max_inserted=2)
    assert first['inserted'] == 2 and first['complete'] is False
    second = import_drugs(rows, batch_size=2, max_inserted=2)
    assert second['inserted'] == 2
    third = import_drugs(rows)
    assert third['inserted'] == 0


def test_long_drug_class_and_resume_no_duplicates(client, monkeypatch):
    def _fail(max_inserted=None):
        raise RuntimeError('offline test')
    monkeypatch.setattr(
        'src.services.drug_dictionary.fetch_and_import', _fail)
    long_class = 'X' * 315  # سجل المصدر الذي أوقف الاستيراد عند 6500
    rows = [dict(r, commercial_name_en='LONGCLASS ' + r['commercial_name_en'],
                 commercial_name_ar='بانادول طويل ' + r['commercial_name_ar'])
            for r in ROWS]
    rows[0]['drug_class'] = long_class
    first = import_drugs(rows, batch_size=2, max_inserted=2)
    assert first['inserted'] == 2
    second = import_drugs(rows, batch_size=2, max_inserted=4000)
    assert second['inserted'] == 2
    third = import_drugs(rows)
    assert third['inserted'] == 0 and third['skipped'] == 4
    panadol = Drug.query.filter(
        Drug.name_en.like('LONGCLASS PANADOL EXTRA%')).first()
    assert panadol.drug_class == long_class
    total_before = Drug.query.count()
    for query in ('panadol', 'بانادول'):
        body = client.get(f'/api/drugs/search?q={query}').get_json()
        assert body['drugs'] and 'PANADOL' in body['drugs'][0]['name_en'] or \
            'بانادول' in (body['drugs'][0]['name_ar'] or '')
        assert body['import_status']['total_in_table'] == total_before
        assert body['import_status']['expected'] == 25066
        assert body['import_status']['error_type'] == 'RuntimeError'
