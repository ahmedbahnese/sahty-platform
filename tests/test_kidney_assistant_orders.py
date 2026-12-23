"""إضافتا أحمد: تحليل وظائف كلى مع طلب الأشعة (مركز الطلب فقط،
ربط بالفحص، رفع≠اعتماد) + مساعد يساعد في أي طلب بشرح وزر وجهة
واحدة، غموض بسؤال توضيحي، كلام عام بلا زر."""
import io

from src.routes.ai import _detect_actions, _greeting_reply, \
    _order_help_reply
from tests.test_lab_imaging_dictionary import (
    PNG, FakeStorage, _answers_for, _contrast_exam, _patient,
    _provider)


class _Storage(FakeStorage):
    def presigned_download_url(self, key, expires_in=600):
        return f'https://private.example/{key}?exp={expires_in}'


def test_kidney_upload_linked_exam_centre_only(client, monkeypatch):
    exam = _contrast_exam()
    _, _, headers = _patient()
    _, _, center_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز كلى الطلب')
    _, _, other_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز آخر للكلى')
    created = client.post('/api/radiology-requests', headers=headers,
                          json={'scan_type': 'ct',
                                'body_part': exam.body_part,
                                'exam_id': exam.id,
                                'radiology_center_name':
                                    'مركز كلى الطلب',
                                'answers': _answers_for(exam.id)})
    assert created.status_code == 201, created.get_json()
    req_id = created.get_json()['id']
    fake = _Storage()
    monkeypatch.setattr(
        'src.services.storage_service.get_storage_service',
        lambda: fake)
    # ملف مزيف الامتداد يرفض بالمحتوى الحقيقي (magic bytes)
    bad = client.post(
        f'/api/radiology-requests/{req_id}/kidney-result',
        headers=headers,
        data={'file': (io.BytesIO(b'not an image'), 'kidney.png')},
        content_type='multipart/form-data')
    assert bad.status_code == 400
    # فحص ليس من فحوص الطلب يرفض قبل الحفظ
    wrong_exam = client.post(
        f'/api/radiology-requests/{req_id}/kidney-result',
        headers=headers,
        data={'file': (io.BytesIO(PNG), 'kidney.png'),
              'exam_id': str(exam.id + 99999)},
        content_type='multipart/form-data')
    assert wrong_exam.status_code == 400
    uploaded = client.post(
        f'/api/radiology-requests/{req_id}/kidney-result',
        headers=headers,
        data={'file': (io.BytesIO(PNG), 'kidney.png'),
              'test_date': '2026-12-20',
              'exam_id': str(exam.id)},
        content_type='multipart/form-data')
    assert uploaded.status_code == 201, uploaded.get_json()
    kidney = uploaded.get_json()['kidney_result']
    assert kidney['exam_id'] == exam.id
    assert kidney['status'] == 'pending'  # رفع ≠ اعتماد
    assert 'ليس اعتمادًا' in kidney['status_label_ar']
    assert 'ليس اعتمادًا' in uploaded.get_json()['message']
    doc_id = kidney['document_id']
    # مركز الطلب فقط يفتح برابط مؤقت، ومركز آخر يرفض
    opened = client.post(f'/api/medical-documents/{doc_id}/access',
                         headers=center_headers,
                         json={'action': 'preview'})
    assert opened.status_code == 200, opened.get_json()
    assert opened.get_json()['expires_in_seconds'] == 600
    denied = client.post(f'/api/medical-documents/{doc_id}/access',
                         headers=other_headers,
                         json={'action': 'download'})
    assert denied.status_code == 404


def test_assistant_order_help_single_destination():
    cases = {
        'عاوز أطلب دواء': ('pharmacy_order', '/orders/new/pharmacy'),
        'عايز أعمل تحليل دم': ('lab_requests', '/orders/new/lab'),
        'محتاج أشعة مقطعية': ('radiology', '/orders/new/radiology'),
        'عاوز تمريض منزلي': ('home_care', '/orders/new/home_care'),
        'فين طلباتي؟': ('my_orders', '/orders'),
    }
    for message, (key, path) in cases.items():
        reply = _order_help_reply(message)
        assert reply is not None, message
        assert [a['key'] for a in reply['actions']] == [key]
        assert reply['actions'][0]['path'] == path
        # شرح مختصر بلا ادعاء إتمام
        assert 'لسه ما اتعملش طلب' in reply['response'] or \
            key == 'my_orders'
    # أشعة: ذكر رفع الكلى ورفع≠اعتماد
    radio = _order_help_reply('محتاج أشعة مقطعية')['response']
    assert 'وظائف الكلى' in radio and 'ليس' in radio


def test_assistant_order_ambiguity_and_general_no_button():
    vague = _order_help_reply('عاوز أعمل طلب')
    assert vague is not None and vague['actions'] == []
    assert 'طلب إيه بالظبط' in vague['response']
    # كلام طبي عام: لا شرح طلب ولا زر
    assert _order_help_reply('ايه أعراض الانفلونزا؟') is None
    assert _detect_actions('عندي تحليل سكر عالي اعمل ايه') == []
    assert _detect_actions('ايه اعراض الانفلونزا؟') == []
    # حجز دكتور يبقى لأدوات الحجز الحقيقية، لا شرح طلبات
    assert _order_help_reply('عاوز احجز عند دكتور') is None
    # تحية ودودة بلا زر
    greeting = _greeting_reply('ازيك')
    assert greeting and greeting['actions'] == []
    assert 'الحمد لله' in greeting['response']
