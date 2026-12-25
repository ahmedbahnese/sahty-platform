"""حزمة 2026-12-19: عدّاد أفراد الأسرة بعد الحذف ورد المساعد عن الأسرة."""
import uuid


from src.models.terms import CURRENT_TERMS_VERSION
def _register(client):
    email = f"fix-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'إصلاح', 'phone': '01098765433',
    })
    assert res.status_code == 201, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def test_members_count_excludes_deleted_and_assistant_knows_family(client):
    headers = _register(client)
    group = client.post('/api/family/groups', headers=headers,
                        json={'name': 'عائلة العد'}).get_json()['group']
    ids = []
    for i, name in enumerate(['أحمد', 'منى', 'سامي']):
        res = client.post(f"/api/family/groups/{group['id']}/members",
                          headers=headers, json={
                              'first_name': name, 'last_name': 'علي',
                              'relationship': 'ابن', 'phone': f'0101111222{i}'})
        assert res.status_code == 201, res.get_json()
        ids.append(res.get_json()['member']['id'])

    for member_id in ids[1:]:
        res = client.delete(f'/api/family/members/{member_id}', headers=headers)
        assert res.status_code == 200

    groups = client.get('/api/family/groups', headers=headers).get_json()['groups']
    mine = [g for g in groups if g['id'] == group['id']][0]
    assert mine['members_count'] == 1

    # المحذوف لا يُفتح بمعرّفه
    gone = client.get(f'/api/family/members/{ids[1]}', headers=headers)
    assert gone.status_code == 404

    # المساعد يجيب عن أفراد الأسرة الحاليين فقط
    chat = client.post('/api/ai/chat', headers=headers,
                       json={'message': 'مين أفراد أسرتي؟'})
    assert chat.status_code == 200, chat.get_json()
    reply = chat.get_json()['response']
    assert '1 فرد' in reply and 'أحمد علي' in reply
    assert 'منى' not in reply and 'سامي' not in reply
