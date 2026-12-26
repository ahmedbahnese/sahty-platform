"""Phase 7: price_summary وسقفان (بند 2).

ثلاثي: صحيح / مرفوض عربي / API مباشر.
سعر كتالوج الجهة سقفها، والمريض قد يرفع سقفه صراحة؛
داخل السقف يُقفل، وفوقه موافقة صريحة ولا تنفيذ قبلها؛
لا إجمالي حر من الجهة، والقديم بلا سقف يبقى بلا سقف.
"""
from src.models.lab_radiology import LabRequest
from src.models.user import db
from tests.test_order_flow import _lab_with_price, _patient


def _create(client, headers, reg, test, **extra):
    body = {'confirmed': True, 'provider_registration_id': reg.id,
            'items': [{'catalog_item_id': test.id, 'quantity': 1}]}
    body.update(extra)
    return client.post('/api/orders/lab', headers=headers, json=body)


def test_catalog_ceiling_summary_and_within_locks(client):
    """صحيح: ملخص واحد بسقف كتالوج، وتأكيد داخله يُقفل."""
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(150)
    created = _create(client, headers, reg, test)
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    summary = order['price']['price_summary']
    assert summary['provider_ceiling_egp'] == 150
    assert summary['patient_ceiling_egp'] is None
    assert summary['max_total_egp'] == 150
    assert summary['total_egp'] == 150
    assert summary['items'][0]['catalog_item_id'] == test.id
    assert summary['items'][0]['source'] == 'provider'
    row = db.session.get(LabRequest, order['id'])
    assert row.max_total_egp == 150
    # تأكيد الجهة بنفس السعر داخل السقف = قفل بلا خطوة زائدة
    priced = client.post(
        f"/api/orders/lab/{order['id']}/price",
        headers=lab_headers,
        json={'reason': 'تأكيد السعر المعلن',
              'unit_prices': [150], 'total_egp': 150})
    assert priced.status_code == 200, priced.get_json()
    assert priced.get_json()['order']['price']['state'] == 'locked'
    # API مباشر: تعديل بعد القفل مرفوض ولا يتغير الإجمالي
    again = client.post(
        f"/api/orders/lab/{order['id']}/price",
        headers=lab_headers,
        json={'reason': 'رفع بعد القفل', 'unit_prices': [200]})
    assert again.status_code == 409
    assert db.session.get(LabRequest, order['id']).total_egp == 150


def test_above_ceiling_waits_patient_and_free_total_rejected(client):
    """مرفوض/API: فوق السقف بانتظار موافقة، وإجمالي حر مرفوض."""
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(150)
    order = _create(client, headers, reg, test).get_json()['order']
    # إجمالي لا يساوي السطور = 400 ولا يتغير شيء
    bad = client.post(
        f"/api/orders/lab/{order['id']}/price",
        headers=lab_headers,
        json={'reason': 'إجمالي حر', 'unit_prices': [150],
              'total_egp': 999})
    assert bad.status_code == 400
    assert 'مجموع السطور' in bad.get_json()['message']
    # سعر سالب مرفوض عربيًا
    neg = client.post(
        f"/api/orders/lab/{order['id']}/price",
        headers=lab_headers,
        json={'reason': 'سالب', 'unit_prices': [-5]})
    assert neg.status_code == 400
    # فوق سقف الكتالوج: provider_confirmed ولا تنفيذ قبل الموافقة
    priced = client.post(
        f"/api/orders/lab/{order['id']}/price",
        headers=lab_headers,
        json={'reason': 'سعر محدث', 'unit_prices': [200]})
    assert priced.status_code == 200, priced.get_json()
    assert priced.get_json()['order']['price']['state'] == \
        'provider_confirmed'
    blocked = client.post(
        f"/api/orders/lab/{order['id']}/transition",
        headers=lab_headers, json={'to': 'accepted'})
    assert blocked.status_code == 409
    # موافقة المريض تقفل وترفع سقفه للسعر الموافق عليه
    approved = client.post(
        f"/api/orders/lab/{order['id']}/price/approve",
        headers=headers, json={})
    assert approved.status_code == 200, approved.get_json()
    summary = approved.get_json()['order']['price']['price_summary']
    assert summary['state'] == 'locked'
    assert summary['patient_ceiling_egp'] == 200
    assert summary['max_total_egp'] == 200


def test_unpriced_needs_declared_max_and_patient_raise(client):
    """صحيح/مرفوض: بلا سعر معلن يلزم حد مريض؛ ورفعه يوسّع السقف."""
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(None)
    before = LabRequest.query.count()
    refused = _create(client, headers, reg, test)
    assert refused.status_code == 400
    assert 'السعر بعد قبول الجهة' in refused.get_json()['message']
    assert LabRequest.query.count() == before
    # سقف غير صالح مرفوض ولا صف
    invalid = _create(client, headers, reg, test,
                      patient_ceiling_egp=-10)
    assert invalid.status_code == 400
    assert LabRequest.query.count() == before
    created = _create(client, headers, reg, test,
                      patient_ceiling_egp=300)
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    summary = order['price']['price_summary']
    assert summary['provider_ceiling_egp'] is None
    assert summary['patient_ceiling_egp'] == 300
    assert summary['max_total_egp'] == 300
    assert summary['total_egp'] is None
    assert 'السعر بعد قبول الجهة' in summary['label_ar']
    # الجهة تسعّر داخل حد المريض = قفل مباشر
    priced = client.post(
        f"/api/orders/lab/{order['id']}/price",
        headers=lab_headers,
        json={'reason': 'تسعير بعد القبول', 'unit_prices': [250]})
    assert priced.status_code == 200, priced.get_json()
    assert priced.get_json()['order']['price']['state'] == 'locked'
    assert priced.get_json()['order']['price']['total_egp'] == 250
