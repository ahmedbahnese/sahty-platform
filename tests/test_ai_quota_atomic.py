"""حصة AI: زيادة ذرية، حدود لا تخرج في /usage، مفتاح ضيف لا يُزوَّر."""
from src.models.ai_usage import AIDailyUsage
from src.models.user import db
from src.routes.ai import AI_DAILY_LIMITS, _consume_quota, _usage_key


def test_usage_payload_hides_limits(client):
    body = client.get('/api/ai/usage').get_json()
    assert body['success'] is True
    for bucket in AI_DAILY_LIMITS:
        assert set(body['usage'][bucket]) == {'available'}
    assert 'resets_at' in body['usage']


def test_consume_is_capped_atomically(app, client):
    client.get('/api/ai/usage', headers={'X-Real-IP': '9.9.9.9'})
    with app.test_request_context(headers={'X-Real-IP': '9.9.9.9'}):
        row = AIDailyUsage.query.filter_by(guest_key='ip:9.9.9.9').first()
        row.chat_count = AI_DAILY_LIMITS['chat'] - 1
        db.session.commit()
        assert _consume_quota(None, 'chat') is True
        assert _consume_quota(None, 'chat') is False
        db.session.expire_all()
        assert AIDailyUsage.query.filter_by(guest_key='ip:9.9.9.9').first().chat_count == AI_DAILY_LIMITS['chat']


def test_guest_key_ignores_spoofed_forwarded_for(app):
    with app.test_request_context(
            headers={'X-Forwarded-For': '1.2.3.4', 'X-Real-IP': '5.6.7.8'}):
        assert _usage_key(None) == {'guest_key': 'ip:5.6.7.8'}
