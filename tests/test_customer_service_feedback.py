"""Customer-service section: complaint/suggestion/inquiry saved with tracking."""


def _submit(client, type_, **over):
    payload = {
        'name': 'أحمد محمد', 'phone': '01012345678', 'email': 'a@test.com',
        'type': type_, 'subject': 'موضوع الرسالة', 'message': 'تفاصيل الرسالة هنا',
    }
    payload.update(over)
    return client.post('/api/feedback', json=payload)


def test_complaint_saved_with_tracking_number(client):
    res = _submit(client, 'complaint')
    assert res.status_code == 201
    data = res.get_json()
    assert data['tracking_number'].startswith('SHK-')
    assert data['tracking_number'] in data['message']
    assert 'رقم الشكوى' in data['message']


def test_suggestion_and_inquiry_messages(client):
    res = _submit(client, 'suggestion')
    assert res.status_code == 201
    assert 'شكرًا لمساعدتنا' in res.get_json()['message']
    res = _submit(client, 'inquiry')
    assert res.status_code == 201
    assert 'سيتم الرد عليكم في أقرب وقت' in res.get_json()['message']


def test_validation_arabic_errors(client):
    assert _submit(client, 'complaint', name='').status_code == 400
    assert 'الاسم' in _submit(client, 'complaint', name='').get_json()['message']
    assert _submit(client, 'unknown').status_code == 400
    assert _submit(client, 'inquiry', email='not-an-email').status_code == 400
    assert _submit(client, 'inquiry', phone='abc').status_code == 400
    assert _submit(client, 'inquiry', message='hi').status_code == 400


def test_admin_inbox_requires_admin(client):
    assert client.get('/api/feedback').status_code == 401


def test_home_customer_service_flow_markers():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    section = (root / 'src/components/CustomerServiceSection.jsx').read_text(encoding='utf-8')
    for marker in ['خدمة العملاء والشكاوى والاقتراحات', 'تواصل معنا', 'شكوى', 'اقتراح',
                   'استفسار', 'رقم الشكوى', 'شكرًا لمساعدتنا', 'سيتم الرد عليكم في أقرب وقت',
                   "window.scrollTo({ top: 0"]:
        # title lives in HomePage fallback; the rest in the component
        home = (root / 'src/pages/HomePage.jsx').read_text(encoding='utf-8')
        assert marker in section or marker in home, marker
    # Choices/form/success open centered on phone and desktop, never bottom-sheet.
    assert 'data-customer-service-modal="centered"' in section
    assert 'fixed inset-0 z-[90] flex items-center justify-center' in section
    assert 'items-end' not in section
    admin = (root / 'src/pages/AdminDashboardPage.jsx').read_text(encoding='utf-8')
    assert 'AdminFeedbackPanel' in admin and 'خدمة العملاء' in admin
