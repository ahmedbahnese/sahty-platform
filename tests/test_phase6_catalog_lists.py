"""Phase 6: قوائم مقدمين (11/12/13).

ثلاثي لكل بند: صحيح / مرفوض عربي / API مباشر.
باركود مؤجل و«أشهر 200» بانتظار مراجعة أحمد/الطبيب بقراره.
"""
import base64
import io
import uuid
import zipfile

from src.models.catalog_review import CatalogReviewRequest
from src.models.lab_imaging import LabTestCatalog, LabTestPrice
from src.models.lab_radiology import LabRequest
from src.models.user import db
from tests.test_order_flow import _lab_with_price, _patient, _user


def test_catalog_item_required_and_snapshot(client):
    """صحيح: catalog_item_id بلقطة. مرفوض/API: نص حر وبلا معرف."""
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(150)
    # مزود يعلن مدة/تحضير بنفسه
    priced = client.post('/api/lab-tests/prices',
                         headers=lab_headers, json={
                             'test_id': test.id, 'price_egp': 150,
                             'duration_minutes': 120,
                             'preparation_note': 'صيام حسب تعليمات '
                                                 'المعمل'})
    assert priced.status_code == 200, priced.get_json()
    assert priced.get_json()['duration_minutes'] == 120
    # مدة/سعر غير صالحين مرفوضان عربيًا
    bad = client.post('/api/lab-tests/prices', headers=lab_headers,
                      json={'test_id': test.id,
                            'duration_minutes': -5})
    assert bad.status_code == 400
    bad = client.post('/api/lab-tests/prices', headers=lab_headers,
                      json={'test_id': test.id, 'price_egp': -1})
    assert bad.status_code == 400
    # نص حر مباشر للـAPI: 400 ولا صف
    before = LabRequest.query.count()
    for items in ([{'manual_name': 'تحليل حر'}],
                  [{'name': 'تحليل حر'}], [{}]):
        res = client.post('/api/orders/lab', headers=headers, json={
            'confirmed': True, 'provider_registration_id': reg.id,
            'items': items})
        assert res.status_code == 400, res.get_json()
        assert res.get_json()['code'] == \
            'ORDER_CATALOG_ITEM_REQUIRED'
        assert 'القاموس' in res.get_json()['message']
    assert LabRequest.query.count() == before
    # عنصر قاموس: لقطة كود/تصنيف/مدة/تحضير مجمدة في الطلب
    created = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True, 'provider_registration_id': reg.id,
        'items': [{'catalog_item_id': test.id, 'quantity': 1}]})
    assert created.status_code == 201, created.get_json()
    line = created.get_json()['order']['price']['breakdown'][
        'items'][0]
    assert line['catalog_item_id'] == test.id
    assert line['code'] == test.code
    assert line['duration_minutes'] == 120
    assert 'صيام' in line['preparation_note']
    assert line['manual'] is False
    # تغيير عرض المزود لاحقًا لا يغيّر لقطة الطلب القائم
    row = LabTestPrice.query.filter_by(
        lab_id=reg.id, test_id=test.id).first()
    row.duration_minutes = 30
    db.session.commit()
    mine = client.get('/api/orders', headers=headers).get_json()
    order = next(o for o in mine['orders']
                 if o['id'] == created.get_json()['order']['id'])
    assert order['price']['breakdown']['items'][0][
        'duration_minutes'] == 120


def test_catalog_review_request_and_admin_decide(client):
    """صحيح: طلب مراجعة ثم اعتماد يضيف للقاموس. مرفوض: مكرر/فارغ،
    وغير أدمن يحسم = 403."""
    _, _, headers = _patient()
    empty = client.post('/api/orders/catalog-review',
                        headers=headers, json={'kind': 'lab'})
    assert empty.status_code == 400
    name = 'تحليل جديد ' + uuid.uuid4().hex[:6]
    created = client.post('/api/orders/catalog-review',
                          headers=headers, json={
                              'kind': 'lab',
                              'proposed_name_ar': name})
    assert created.status_code == 201, created.get_json()
    review_id = created.get_json()['review']['id']
    duplicate = client.post('/api/orders/catalog-review',
                            headers=headers, json={
                                'kind': 'lab',
                                'proposed_name_ar': name})
    assert duplicate.status_code == 409
    # غير أدمن لا يرى ولا يحسم
    assert client.get('/api/admin/catalog-review',
                      headers=headers).status_code == 403
    assert client.post(
        f'/api/admin/catalog-review/{review_id}/decide',
        headers=headers, json={'decision': 'approve'}
    ).status_code == 403
    _, admin_headers = _user('admin')
    code = 'NEW-' + uuid.uuid4().hex[:6].upper()
    decided = client.post(
        f'/api/admin/catalog-review/{review_id}/decide',
        headers=admin_headers, json={
            'decision': 'approve', 'code': code,
            'name_en': 'New Test', 'category': 'كيمياء'})
    assert decided.status_code == 200, decided.get_json()
    item_id = decided.get_json()['catalog_item_id']
    row = db.session.get(LabTestCatalog, item_id)
    assert row is not None and row.code == code
    assert row.name_ar == name
    # حسم ثانٍ مرفوض، ورفض بلا سبب مرفوض
    assert client.post(
        f'/api/admin/catalog-review/{review_id}/decide',
        headers=admin_headers, json={'decision': 'reject',
                                     'decision_note': 'x'}
    ).status_code == 409
    second = client.post('/api/orders/catalog-review',
                         headers=headers, json={
                             'kind': 'pharmacy',
                             'proposed_name_en': 'Some Drug '
                             + uuid.uuid4().hex[:6]})
    second_id = second.get_json()['review']['id']
    assert client.post(
        f'/api/admin/catalog-review/{second_id}/decide',
        headers=admin_headers,
        json={'decision': 'reject'}).status_code == 400
    rejected = client.post(
        f'/api/admin/catalog-review/{second_id}/decide',
        headers=admin_headers, json={
            'decision': 'reject',
            'decision_note': 'غير موثق المصدر'})
    assert rejected.status_code == 200
    assert CatalogReviewRequest.query.get(
        second_id).status == 'rejected'


def test_catalog_filter_and_categories(client):
    """صحيح: فلتر تصنيف+اسم وتصنيفات من القاموس. مرفوض: تصنيف
    غير موجود = فارغ برسالة لا كل القاموس."""
    _, _, headers = _patient()
    _, _, _, test = _lab_with_price()
    categories = client.get('/api/orders/catalog/lab/categories',
                            headers=headers)
    assert categories.status_code == 200
    values = [c['value'] for c in
              categories.get_json()['categories']]
    if test.category:
        assert test.category in values
        filtered = client.get(
            '/api/orders/catalog/lab'
            f'?category={test.category}&limit=50', headers=headers)
        items = filtered.get_json()['items']
        assert items
        assert all(i['category'] == test.category for i in items)
        assert all(i['catalog_item_id'] == i['item_id']
                   for i in items)
    unknown = client.get(
        '/api/orders/catalog/lab?category=تصنيف-غير-موجود-xyz',
        headers=headers)
    assert unknown.get_json()['items'] == []
    assert 'لا عناصر' in unknown.get_json()['message']
    # حقن نصي في الفلتر: فارغ آمن لا خطأ خادم
    injected = client.get(
        "/api/orders/catalog/lab?category=' OR 1=1 --",
        headers=headers)
    assert injected.status_code == 200
    assert injected.get_json()['items'] == []


def _xlsx_bytes(rows):
    def esc(text):
        return (str(text).replace('&', '&amp;')
                .replace('<', '&lt;').replace('>', '&gt;'))
    sheet_rows = []
    for r, row in enumerate(rows, start=1):
        cells = ''.join(
            f'<c r="{chr(65 + c)}{r}" t="inlineStr">'
            f'<is><t>{esc(value)}</t></is></c>'
            for c, value in enumerate(row))
        sheet_rows.append(f'<row r="{r}">{cells}</row>')
    sheet = ('<?xml version="1.0"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/'
             'spreadsheetml/2006/main"><sheetData>'
             + ''.join(sheet_rows) + '</sheetData></worksheet>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('xl/worksheets/sheet1.xml', sheet)
    return buffer.getvalue()


def test_provider_import_preview_then_save_valid(client):
    """صحيح: معاينة بلا حفظ ثم تأكيد يحفظ الصالح. مرفوض: سطر
    مجهول/سعر سالب بخطأ سطر، بلا تأكيد، وغير معتمد = 403."""
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(150)
    other = LabTestCatalog.query.filter(
        LabTestCatalog.id != test.id).first()
    csv_text = (
        'code,price,duration_minutes,preparation_note\n'
        f'{other.code},200,60,تحضير المعلن\n'
        'NOPE-404,100,,\n'
        f'{test.code},-5,,\n')
    # غير معتمد (مريض) يستورد = 403
    assert client.post('/api/provider/catalog-import/lab/preview',
                       headers=headers, json={
                           'filename': 'list.csv',
                           'content_text': csv_text}
                       ).status_code == 403
    preview = client.post(
        '/api/provider/catalog-import/lab/preview',
        headers=lab_headers, json={'filename': 'list.csv',
                                   'content_text': csv_text})
    assert preview.status_code == 200, preview.get_json()
    data = preview.get_json()['preview']
    assert data['valid_count'] == 1
    assert [e['line'] for e in data['errors']] == [3, 4]
    # معاينة لم تحفظ شيئًا
    assert LabTestPrice.query.filter_by(
        lab_id=reg.id, test_id=other.id).first() is None
    # تأكيد بلا confirmed صريح مرفوض ولا حفظ
    denied = client.post('/api/provider/catalog-import/lab/confirm',
                         headers=lab_headers, json={
                             'filename': 'list.csv',
                             'content_text': csv_text})
    assert denied.status_code == 409
    assert LabTestPrice.query.filter_by(
        lab_id=reg.id, test_id=other.id).first() is None
    confirmed = client.post(
        '/api/provider/catalog-import/lab/confirm',
        headers=lab_headers, json={
            'filename': 'list.csv', 'content_text': csv_text,
            'confirmed': True})
    assert confirmed.status_code == 200, confirmed.get_json()
    assert confirmed.get_json()['saved'] == 1
    assert len(confirmed.get_json()['errors']) == 2
    row = LabTestPrice.query.filter_by(
        lab_id=reg.id, test_id=other.id).first()
    assert row.price_egp == 200
    assert row.duration_minutes == 60
    assert row.preparation_note == 'تحضير المعلن'
    # Excel بنفس القواعد
    xlsx = base64.b64encode(_xlsx_bytes([
        ['code', 'price'], [test.code, '175']])).decode()
    excel = client.post('/api/provider/catalog-import/lab/confirm',
                        headers=lab_headers, json={
                            'filename': 'list.xlsx',
                            'content_base64': xlsx,
                            'confirmed': True})
    assert excel.status_code == 200, excel.get_json()
    assert excel.get_json()['saved'] == 1
    assert LabTestPrice.query.filter_by(
        lab_id=reg.id, test_id=test.id).first().price_egp == 175
