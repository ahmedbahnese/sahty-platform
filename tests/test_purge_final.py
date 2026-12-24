"""حذف نهائي (purge) باختبارات وهمية كاملة — بلا إنتاج ولا أسرار.

يثبت: Tombstone مشفر في bucket النسخ المنفصل بمفتاح حتمي وقراءة
راجعة، حذف ملفات مملوكة فقط مع تأكيد غياب صارم، حذف بيانات
شخصية/طبية بقائمة صريحة بلا ابتلاع FK، بقاء سجلات الطرف الآخر
مجهولة، pagination حذف Auth، فشل صريح يبقي pending، بوابة
تفعيل معطلة بلا تهيئة كاملة، ولا استعادة بعد purge.
"""
import base64
import io
import json
import uuid
from datetime import date, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash

from src.models.ai_ops import AIConversation, AIMessage
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.family_health import FamilyGroup, FamilyMember
from src.models.lab_radiology import LabRequest
from src.models.medical_record import Disease
from src.models.medication import Medication
from src.models.notification import Notification
from src.models.patient import Allergy, Patient
from src.models.protection import (
    AccountDeletionRequest, MedicalDocument, ensure_protection_tables)
from src.models.user import User, db
from src.services.account_deletion import restore_account
from src.services.protection_jobs import (
    _delete_supabase_auth_user, purge_account, purge_readiness,
    run_due_purges, tombstone_object_key)

_TEST_KEY = bytes(range(32))  # مفتاح اختبار فقط، ليس سرًا
_ENV = {'SAHTY_TOMBSTONE_KEY_HEX': _TEST_KEY.hex()}


class FakeTombstoneClient:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        return {'Body': io.BytesIO(self.objects[(Bucket, Key)])}


class FakeStorage:
    is_configured = True

    def __init__(self, confirm_delete=True):
        self.objects = {'owned-key', 'other-key'}
        self.confirm_delete = confirm_delete
        self.deleted = []

    def delete_file(self, key):
        self.deleted.append(key)
        if self.confirm_delete:
            self.objects.discard(key)
        return True

    def head_file(self, key):
        if key in self.objects:
            return {'size': 10}
        raise Exception('NotFound')


def _user(user_type='patient'):
    user = User(email=f'purge-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash('secret-pass'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    return user


def _patient(user):
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='اختبار',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'9{uuid.uuid4().int % 10**13:013d}',
        phone='01000000000', email=user.email)
    db.session.add(patient)
    db.session.flush()
    return patient


def _setup(client):
    ensure_protection_tables()
    user = _user()
    patient = _patient(user)
    other = _user()
    other_patient = _patient(other)
    doctor_user = _user('doctor')
    doctor = Doctor(user_id=doctor_user.id, first_name='طبيب',
                    last_name='اختبار', email=doctor_user.email,
                    phone='010', license_number=f'L{uuid.uuid4().hex[:8]}',
                    specialization='قلب')
    db.session.add(doctor)
    db.session.flush()
    appt = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                       appointment_date=datetime.utcnow()
                       + timedelta(days=1),
                       appointment_type='in_person', status='confirmed')
    lab = LabRequest(patient_id=patient.id, requesting_user_id=user.id,
                     test_name='CBC', status='approved',
                     address_snapshot_json='{"address":"secret"}')
    db.session.add_all([
        appt, lab,
        Disease(patient_id=patient.id, name='سكري'),
        Allergy(patient_id=patient.id, allergen='بنسلين'),
        Medication(patient_id=patient.id, name='دواء'),
        Notification(user_id=user.id, title='تنبيه', message='نص'),
        MedicalDocument(patient_id=patient.id, owner_user_id=user.id,
                        uploader_user_id=user.id, category='lab',
                        storage_key='owned-key', status='completed'),
        # مستند مريض آخر رفعه هذا المستخدم: يبقى ولا يُحذف ملفه
        MedicalDocument(patient_id=other_patient.id,
                        owner_user_id=other.id,
                        uploader_user_id=user.id, category='lab',
                        storage_key='other-key', status='completed'),
    ])
    conv = AIConversation(user_id=user.id, title='محادثة')
    db.session.add(conv)
    db.session.flush()
    db.session.add(AIMessage(conversation_id=conv.id, role='user',
                             content='بيانات شخصية'))
    group = FamilyGroup(name='أسرتي', owner_user_id=user.id)
    other_group = FamilyGroup(name='أسرة أخرى', owner_user_id=other.id)
    db.session.add_all([group, other_group])
    db.session.flush()
    db.session.add_all([
        FamilyMember(group_id=group.id, first_name='ابن',
                     last_name='اختبار', relationship='ابن'),
        FamilyMember(group_id=other_group.id, first_name='مريض',
                     last_name='اختبار', relationship='أخ',
                     linked_user_id=user.id,
                     linked_patient_id=patient.id, phone='010'),
    ])
    row = AccountDeletionRequest(
        user_id=user.id, status='pending',
        requested_at=datetime.utcnow() - timedelta(days=31),
        purge_after=datetime.utcnow() - timedelta(days=1))
    db.session.add(row)
    db.session.commit()
    return user, patient, other, appt, lab, row


def test_purge_full_fake_flow(client):
    user, patient, other, appt, lab, row = _setup(client)
    uid, pid, email = user.id, patient.id, user.email
    tomb = FakeTombstoneClient()
    storage = FakeStorage()
    auth_calls = []
    ok = purge_account(
        row, storage=storage, tombstone_client=tomb,
        tombstone_bucket='backup-bucket',
        auth_deleter=auth_calls.append, environ=_ENV)
    assert ok is True
    db.session.expire_all()
    row = db.session.get(AccountDeletionRequest, row.id)
    assert row.status == 'purged' and row.purged_at is not None
    # Tombstone في bucket النسخ، مفتاح حتمي بلا هوية، فكّه يطابق
    key = tombstone_object_key(uid, _TEST_KEY)
    assert list(tomb.objects) == [('backup-bucket', key)]
    assert email not in key and key.startswith('tombstones/')
    assert len(key) == len('tombstones/') + 64 + len('.bin')
    payload = json.loads(Fernet(
        base64.urlsafe_b64encode(_TEST_KEY)).decrypt(
            tomb.objects[('backup-bucket', key)]))
    assert payload['account_id'] == uid and payload['purged_at']
    # ملف مملوك فقط حُذف؛ مستند الآخر باقٍ بمرجعه
    assert storage.deleted == ['owned-key']
    assert MedicalDocument.query.filter_by(
        storage_key='owned-key').count() == 0
    assert MedicalDocument.query.filter_by(
        storage_key='other-key', owner_user_id=other.id).count() == 1
    # بيانات شخصية/طبية ذهبت
    assert Disease.query.filter_by(patient_id=pid).count() == 0
    assert Allergy.query.filter_by(patient_id=pid).count() == 0
    assert Medication.query.filter_by(patient_id=pid).count() == 0
    assert Notification.query.filter_by(user_id=uid).count() == 0
    assert AIConversation.query.filter_by(user_id=uid).count() == 0
    assert AIMessage.query.count() == 0 or all(
        m.content != 'بيانات شخصية' for m in AIMessage.query.all())
    assert FamilyGroup.query.filter_by(owner_user_id=uid).count() == 0
    linked = FamilyMember.query.filter_by(
        first_name='حساب', last_name='محذوف').all()
    assert linked and linked[0].linked_user_id is None
    assert linked[0].phone is None
    # طرف آخر باقٍ مجهولًا، عنوان الطلب مفرّغ، FK سليمة
    assert db.session.get(Appointment, appt.id) is not None
    lab = db.session.get(LabRequest, lab.id)
    assert lab is not None and lab.address_snapshot_json is None
    patient = db.session.get(Patient, pid)
    assert patient.first_name == 'حساب' and patient.phone == ''
    user = db.session.get(User, uid)
    assert user.email == f'deleted-{uid}@deleted.sahty.invalid'
    assert auth_calls == [email]
    # لا استعادة بعد purge، وإعادة التشغيل حتمية بلا Tombstone ثانٍ
    assert restore_account(user) is None
    assert purge_account(
        row, storage=storage, tombstone_client=tomb,
        tombstone_bucket='backup-bucket',
        auth_deleter=lambda e: None, environ=_ENV) is True
    assert len(tomb.objects) == 1


def test_purge_failure_stays_pending(client):
    user, patient, other, appt, lab, row = _setup(client)
    tomb = FakeTombstoneClient()
    storage = FakeStorage(confirm_delete=False)  # حذف غير مؤكد
    ok = purge_account(
        row, storage=storage, tombstone_client=tomb,
        tombstone_bucket='backup-bucket',
        auth_deleter=lambda e: None, environ=_ENV)
    assert ok is False
    db.session.expire_all()
    row = db.session.get(AccountDeletionRequest, row.id)
    assert row.status == 'pending'
    assert 'b2_delete_unconfirmed' in (row.last_error or '')
    # لم يُدّعَ اكتمال: البيانات والمرجع باقية، Tombstone نية موجود
    assert Disease.query.filter_by(patient_id=patient.id).count() == 1
    assert MedicalDocument.query.filter_by(
        owner_user_id=user.id).count() == 1
    assert len(tomb.objects) == 1


def test_purge_gate_disabled_without_full_env(client):
    assert run_due_purges(environ={})['enabled'] is False
    partial = run_due_purges(environ={'SAHTY_PURGE_ENABLED': '1'})
    assert partial['enabled'] is False
    assert 'SAHTY_TOMBSTONE_KEY_HEX' in partial['missing_env']
    assert 'B2_BACKUP_BUCKET_NAME' in partial['missing_env']
    readiness = purge_readiness({})
    assert readiness['ready'] is False
    assert readiness['enabled_flag'] is False


def test_auth_delete_pagination_and_verify():
    target = {'id': 'auth-1', 'email': 'gone@test.com'}
    state = {'deleted': False, 'pages': []}

    class Resp:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode()

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout=20):
        url = req.full_url
        if req.get_method() == 'DELETE':
            state['deleted'] = True
            return Resp({})
        page = int(url.split('page=')[1].split('&')[0])
        state['pages'].append(page)
        if state['deleted']:
            return Resp({'users': []})
        if page == 1:
            return Resp({'users': [
                {'id': str(i), 'email': f'u{i}@test.com'}
                for i in range(1000)]})
        return Resp({'users': [target]})

    env = {'SUPABASE_URL': 'https://example.invalid',
           'SUPABASE_SERVICE_ROLE_KEY': 'test-only'}
    result = _delete_supabase_auth_user(
        'gone@test.com', environ=env, opener=opener)
    assert result == 'deleted' and state['deleted'] is True
    assert 2 in state['pages']  # تجاوز الصفحة الأولى فعلًا
    with pytest.raises(RuntimeError):
        _delete_supabase_auth_user('x@test.com', environ={})
