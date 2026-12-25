"""مرحلة 3: صوت مجاني + حفظ بموافقة + خصوصية وحذف فعلي.

يثبت: النفسي لا يُحفظ بلا موافقة صريحة ويُحفظ بها (تغيير سلوك
مقصود بطلب أحمد)، الأزمة لا تُحجب أبداً، الملكية خادمية (مستخدم
آخر 404 في قراءة/استكمال/حذف)، الحذف فعلي (محددة/نوع/صوت/كل)
بأعداد حقيقية، مصدر الصوت يُحفظ نصاً فقط، واختصار البرومبتات.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.routes.ai as ai_routes
from src.models.ai_ops import AIConversation, AIMessage
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.ai_service import is_detail_request


def _make_user():
    user = User(email=f'phase3-{uuid.uuid4().hex}@test.com',
                password_hash='x', user_type='patient', is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _session = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


class _FakeMentalService:
    def mental_health_chat(self, message, context, history=None):
        return {'success': True, 'response': 'أنا سامعك. خد نفساً بطيئاً.',
                'crisis_detected': False, 'referral_suggested': False}


def _mock_mental(monkeypatch):
    monkeypatch.setattr(ai_routes, 'get_ai_service',
                        lambda: _FakeMentalService())


def test_mental_saves_only_with_explicit_consent(client, monkeypatch):
    _mock_mental(monkeypatch)
    user, headers = _make_user()
    # افتراضياً لا حفظ.
    response = client.post('/api/ai/mental-chat',
                           json={'message': 'أشعر بقلق اليوم'},
                           headers=headers)
    assert response.status_code == 200
    assert AIConversation.query.filter_by(user_id=user.id).count() == 0
    # طلب حفظ بلا موافقة صريحة: رفض ولا سطور.
    response = client.post(
        '/api/ai/mental-chat',
        json={'message': 'أشعر بقلق اليوم', 'save_conversation': True},
        headers=headers)
    assert response.status_code == 400
    assert response.get_json()['conversation_saved'] is False
    assert AIConversation.query.filter_by(user_id=user.id).count() == 0
    # بموافقة صريحة: يُحفظ نصاً مع وقت الموافقة ومصدر الصوت.
    response = client.post(
        '/api/ai/mental-chat',
        json={'message': 'أشعر بقلق اليوم', 'save_conversation': True,
              'save_consent': True, 'input_source': 'voice'},
        headers=headers)
    body = response.get_json()
    assert response.status_code == 200
    assert body['conversation_saved'] is True
    conversation = db.session.get(AIConversation, body['conversation_id'])
    assert conversation.kind == 'mental'
    assert conversation.consent_at is not None
    messages = AIMessage.query.filter_by(
        conversation_id=conversation.id).all()
    assert [m.source for m in messages] == ['voice', 'voice']
    # استكمال نفس المحادثة بموافقة يضيف ولا ينشئ جديدة.
    response = client.post(
        '/api/ai/mental-chat',
        json={'message': 'لسا قلقان', 'save_conversation': True,
              'save_consent': True,
              'conversation_id': conversation.id},
        headers=headers)
    assert response.get_json()['conversation_saved'] is True
    assert AIConversation.query.filter_by(user_id=user.id).count() == 1
    assert AIMessage.query.filter_by(
        conversation_id=conversation.id).count() == 4


def test_crisis_reply_never_blocked_by_save(client, monkeypatch):
    _mock_mental(monkeypatch)
    user, headers = _make_user()
    # أزمة + طلب حفظ بلا موافقة: رد الأزمة يصل ولا يُحفظ شيء.
    response = client.post(
        '/api/ai/mental-chat',
        json={'message': 'أفكر في الانتحار', 'save_conversation': True},
        headers=headers)
    body = response.get_json()
    assert response.status_code == 200
    assert body['crisis_detected'] is True
    assert '123' in body['response']
    assert body['conversation_saved'] is False
    assert AIConversation.query.filter_by(user_id=user.id).count() == 0


def test_ownership_other_user_forbidden(client, monkeypatch):
    _mock_mental(monkeypatch)
    _owner, headers = _make_user()
    _other, other_headers = _make_user()
    created = client.post(
        '/api/ai/conversations',
        json={'kind': 'mental', 'save_consent': True, 'messages': [
            {'role': 'user', 'content': 'سر خاص', 'source': 'voice'},
            {'role': 'assistant', 'content': 'رد'}]},
        headers=headers)
    assert created.status_code == 201
    conversation_id = created.get_json()['conversation']['id']
    assert client.get(f'/api/ai/conversations/{conversation_id}',
                      headers=other_headers).status_code == 404
    assert client.post(
        f'/api/ai/conversations/{conversation_id}/messages',
        json={'messages': [{'role': 'user', 'content': 'اختراق'}]},
        headers=other_headers).status_code == 404
    assert client.delete(f'/api/ai/conversations/{conversation_id}',
                         headers=other_headers).status_code == 404
    # استكمال نفسي بمعرّف غيره: 404 ولا حفظ.
    response = client.post(
        '/api/ai/mental-chat',
        json={'message': 'أكمل', 'save_conversation': True,
              'save_consent': True, 'conversation_id': conversation_id},
        headers=other_headers)
    assert response.status_code == 404
    # قائمة الآخر لا ترى محادثة المالك.
    listed = client.get('/api/ai/conversations',
                        headers=other_headers).get_json()
    assert all(c['id'] != conversation_id
               for c in listed['conversations'])


def test_create_mental_conversation_requires_consent(client):
    _user, headers = _make_user()
    response = client.post(
        '/api/ai/conversations',
        json={'kind': 'mental', 'messages': [
            {'role': 'user', 'content': 'قلق'}]},
        headers=headers)
    assert response.status_code == 400


def test_privacy_summary_and_real_bulk_deletion(client):
    user, headers = _make_user()
    for kind, source in (('chat', 'text'), ('chat', 'voice'),
                         ('mental', 'voice')):
        created = client.post(
            '/api/ai/conversations',
            json={'kind': kind, 'save_consent': True, 'messages': [
                {'role': 'user', 'content': f'{kind}-{source}',
                 'source': source},
                {'role': 'assistant', 'content': 'رد', 'source': source}]},
            headers=headers)
        assert created.status_code == 201

    summary = client.get('/api/ai/conversations/privacy',
                         headers=headers).get_json()
    assert summary['conversations'] == {'chat': 2, 'mental': 1}
    assert summary['messages'] == {'text': 2, 'voice': 4}
    assert 'تسجيل صوتي خام' in summary['not_stored']
    assert 'لا توجد حالياً نسخة احتياطية مثبتة' in summary['backup_notice']

    # حذف بيانات الصوت: رسائل الصوت تذهب والمحادثات الفارغة تُحذف.
    deleted = client.delete('/api/ai/conversations',
                            json={'scope': 'voice'},
                            headers=headers).get_json()
    assert deleted['deleted_messages'] == 4
    assert deleted['deleted_conversations'] == 2
    remaining = AIConversation.query.filter_by(user_id=user.id).all()
    assert len(remaining) == 1 and remaining[0].kind == 'chat'
    assert AIMessage.query.filter(
        AIMessage.conversation_id.in_([c.id for c in remaining]),
        AIMessage.source == 'voice').count() == 0

    # حذف الكل: لا سطور تبقى فعلاً.
    deleted = client.delete('/api/ai/conversations',
                            json={'scope': 'all'},
                            headers=headers).get_json()
    assert deleted['deleted_conversations'] == 1
    assert AIConversation.query.filter_by(user_id=user.id).count() == 0
    summary = client.get('/api/ai/conversations/privacy',
                         headers=headers).get_json()
    assert summary['conversations'] == {'chat': 0, 'mental': 0}
    assert summary['messages'] == {'text': 0, 'voice': 0}


def test_bulk_delete_scope_validation_and_isolation(client):
    _owner, headers = _make_user()
    _other, other_headers = _make_user()
    client.post('/api/ai/conversations',
                json={'messages': [{'role': 'user', 'content': 'سؤال'}]},
                headers=headers)
    assert client.delete('/api/ai/conversations',
                         json={'scope': 'everything'},
                         headers=headers).status_code == 400
    # حذف الآخر الكلي لا يمس محادثات المالك.
    client.delete('/api/ai/conversations', json={'scope': 'all'},
                  headers=other_headers)
    listed = client.get('/api/ai/conversations',
                        headers=headers).get_json()
    assert len(listed['conversations']) == 1


def test_detail_request_detection():
    assert is_detail_request('اشرح بالتفصيل')
    assert is_detail_request('عايز تفاصيل أكتر')
    assert not is_detail_request('عندي صداع')
