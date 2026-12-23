"""حماية: حذف 30 يومًا، مستندات B2 بصلاحية، audit، فشل لا اكتمال."""
import io
import uuid
from datetime import date, datetime, timedelta

from PIL import Image
from werkzeug.security import generate_password_hash

from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.lab_radiology import LabRequest
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.protection import (
    AccountDeletionRequest, DocumentAuditLog, MedicalDocument,
    ensure_protection_tables)
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services import storage_service
from src.services.medical_documents import detect_type, process_document
from src.services.storage_service import B2Storage


def _user(user_type='patient', password='secret-pass'):
    user = User(email=f'prot-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash(password),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _patient(user):
    patient = Patient(user_id=user.id, first_name='مريض', last_name='اختبار',
                      date_of_birth=date(1990, 1, 1), gender='male',
                      national_id=f'9{uuid.uuid4().int % 10**13:013d}',
                      phone='01000000000', email=user.email)
    db.session.add(patient)
    db.session.commit()
    return patient


def _png():
    buf = io.BytesIO()
    Image.new('RGB', (64, 48), (200, 40, 40)).save(buf, format='PNG')
    return buf.getvalue()


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.deleted = []

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        self.objects[Key] = (Body, ContentType, Metadata)

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise Exception('NotFound')
        body, ctype, meta = self.objects[Key]
        return {'ContentLength': len(body), 'ContentType': ctype,
                'Metadata': meta}

    def generate_presigned_url(self, op, Params, ExpiresIn):
        assert 300 <= ExpiresIn <= 600
        return f"https://example.invalid/{Params['Key']}?exp={ExpiresIn}"

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        self.objects.pop(Key, None)

    def get_paginator(self, name):
        objects = self.objects

        class P:
            def paginate(self, Bucket):
                yield {'Contents': [{'Size': len(v[0])}
                                    for v in objects.values()]}
        return P()


_B2_ENV = {'B2_ENDPOINT_URL': 'https://example.invalid', 'B2_REGION': 'eu',
           'B2_BUCKET_NAME': 'private', 'B2_KEY_ID': 'id',
           'B2_APPLICATION_KEY': 'secret'}


def _install_storage(monkeypatch):
    fake = FakeS3()
    storage = B2Storage(environ=_B2_ENV, client=fake)
    monkeypatch.setattr(storage_service, 'get_storage_service',
                        lambda: storage)
    return fake


def test_account_deletion_grace_and_restore(client):
    user, headers = _user()
    _patient(user)
    r = client.delete('/api/auth/account', headers=headers,
                      json={'password': 'secret-pass'})
    assert r.status_code == 200, r.get_json()
    deletion = r.get_json()['deletion']
    assert deletion['status'] == 'pending'
    purge = datetime.fromisoformat(deletion['purge_after'].rstrip('Z'))
    assert 29 <= (purge - datetime.utcnow()).days <= 30
    # داشبورد/خدمات واقفة، استعادة مسموحة
    blocked = client.get('/api/medical-documents', headers=headers)
    assert blocked.status_code == 403
    assert blocked.get_json()['account_pending_deletion'] is True
    status = client.get('/api/auth/account/deletion-status',
                        headers=headers)
    assert status.get_json()['deletion']['status'] == 'pending'
    restored = client.post('/api/auth/account/restore', headers=headers,
                           json={'password': 'secret-pass',
                                 'confirm': True})
    assert restored.status_code == 200, restored.get_json()
    assert restored.get_json()['user']['deletion_pending'] is None
    ok = client.get('/api/medical-documents', headers=headers)
    assert ok.status_code == 200


def test_patient_upload_preview_download_audit_and_isolation(
        client, monkeypatch):
    fake = _install_storage(monkeypatch)
    user, headers = _user()
    _patient(user)
    other, other_headers = _user()
    _patient(other)
    r = client.post('/api/medical-documents', headers=headers, data={
        'file': (io.BytesIO(_png()), 'lab.png', 'image/png'),
        'category': 'lab'}, content_type='multipart/form-data')
    assert r.status_code == 201, r.get_json()
    doc = r.get_json()['document']
    assert doc['status'] == 'completed' and doc['sha256']
    assert fake.objects  # B2 خاص بمفتاح عشوائي
    assert all('user-' not in key for key in fake.objects)
    # مريض آخر: لا قائمة ولا معاينة (RLS خادمي متبادل)
    listed = client.get('/api/medical-documents', headers=other_headers)
    assert all(d['id'] != doc['id']
               for d in listed.get_json()['documents'])
    denied = client.post(f"/api/medical-documents/{doc['id']}/access",
                         headers=other_headers,
                         json={'action': 'preview'})
    assert denied.status_code == 404
    for action in ('preview', 'download'):
        ok = client.post(f"/api/medical-documents/{doc['id']}/access",
                         headers=headers, json={'action': action})
        assert ok.status_code == 200
        assert ok.get_json()['expires_in_seconds'] == 600
    audits = DocumentAuditLog.query.filter_by(
        document_id=doc['id']).all()
    assert {a.action for a in audits} >= {'upload', 'preview', 'download'}
    assert any(a.result == 'denied' for a in audits)


def test_center_own_order_only_and_notifications(client, monkeypatch):
    _install_storage(monkeypatch)
    patient_user, _ = _user()
    patient = _patient(patient_user)
    lab_user, lab_headers = _user('lab')
    reg = ProviderRegistration(
        user_id=lab_user.id, provider_type='lab', legal_name='معمل النور',
        license_number='L1', phone='010', address='عنوان', city='القاهرة',
        status='approved')
    db.session.add(reg); db.session.flush()
    own = LabRequest(patient_id=patient.id,
                     requesting_user_id=patient_user.id, test_name='CBC',
                     lab_center_name='معمل النور', status='approved',
                     provider_registration_id=reg.id)
    foreign = LabRequest(patient_id=patient.id,
                         requesting_user_id=patient_user.id, test_name='CBC',
                         lab_center_name='معمل آخر', status='approved')
    db.session.add_all([own, foreign])
    db.session.commit()
    ok = client.post('/api/medical-documents', headers=lab_headers, data={
        'file': (io.BytesIO(_png()), 'result.png', 'image/png'),
        'category': 'lab', 'order_type': 'lab', 'order_id': str(own.id)},
        content_type='multipart/form-data')
    assert ok.status_code == 201, ok.get_json()
    denied = client.post('/api/medical-documents', headers=lab_headers,
                         data={
                             'file': (io.BytesIO(_png()), 'x.png',
                                      'image/png'),
                             'category': 'lab', 'order_type': 'lab',
                             'order_id': str(foreign.id)},
                         content_type='multipart/form-data')
    assert denied.status_code == 403
    notes = Notification.query.filter_by(user_id=patient_user.id).all()
    assert any('مستند' in n.title for n in notes)


def test_unapproved_doctor_rejected_approved_doctor_ok(client, monkeypatch):
    _install_storage(monkeypatch)
    patient_user, _ = _user()
    patient = _patient(patient_user)
    doctor_user, doctor_headers = _user('doctor')
    doctor = Doctor(user_id=doctor_user.id, first_name='طبيب',
                    last_name='اختبار', email=doctor_user.email,
                    phone='010', license_number=f'L{uuid.uuid4().hex[:8]}',
                    specialization='قلب',
                    is_verified=False, is_active=True)
    db.session.add(doctor)
    db.session.flush()
    appt = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                       appointment_date=datetime.utcnow() + timedelta(days=1),
                       appointment_type='in_person', status='confirmed')
    db.session.add(appt)
    db.session.commit()
    payload = {'file': (io.BytesIO(_png()), 'rx.png', 'image/png'),
               'category': 'prescription', 'order_type': 'appointment',
               'order_id': str(appt.id)}
    denied = client.post('/api/medical-documents', headers=doctor_headers,
                         data=payload, content_type='multipart/form-data')
    assert denied.status_code == 403
    doctor.is_verified = True
    db.session.commit()
    payload['file'] = (io.BytesIO(_png()), 'rx.png', 'image/png')
    ok = client.post('/api/medical-documents', headers=doctor_headers,
                     data=payload, content_type='multipart/form-data')
    assert ok.status_code == 201, ok.get_json()


def test_upload_failure_no_completion_and_magic_bytes(client, monkeypatch):
    user, headers = _user()
    _patient(user)
    monkeypatch.setattr(storage_service, 'get_storage_service',
                        lambda: B2Storage(environ={}))
    r = client.post('/api/medical-documents', headers=headers, data={
        'file': (io.BytesIO(_png()), 'lab.png', 'image/png'),
        'category': 'lab'}, content_type='multipart/form-data')
    assert r.status_code == 503
    assert r.get_json()['document']['status'] != 'completed'
    # DICOM وملف مزيف مرفوضان بـmagic bytes
    assert detect_type(b'\0' * 128 + b'DICM' + b'x' * 50) is None
    _install_storage(monkeypatch)
    fake = client.post('/api/medical-documents', headers=headers, data={
        'file': (io.BytesIO(b'not an image'), 'lab.png', 'image/png'),
        'category': 'lab'}, content_type='multipart/form-data')
    assert fake.status_code == 400


def test_lossless_processing_and_purge_gate(client, monkeypatch):
    raw = _png()
    out, info = process_document(raw, 'image/png')
    assert info['method'] in ('png-lossless', 'oxipng-lossless',
                              'original')
    if info['processed']:
        check = Image.open(io.BytesIO(out))
        assert check.size == (64, 48)
    # حذف نهائي غير مفعّل إنتاجيًا افتراضيًا
    monkeypatch.delenv('SAHTY_PURGE_ENABLED', raising=False)
    from src.services.protection_jobs import run_due_purges
    assert run_due_purges()['enabled'] is False
    # نسخة بلا مفتاح تتوقف بلا ادعاء
    import subprocess
    import sys
    result = subprocess.run(
        [sys.executable, 'scripts/backup_weekly.py'],
        capture_output=True, text=True, timeout=60)
    assert result.returncode != 0
    assert 'missing_env' in result.stdout
