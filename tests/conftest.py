"""
Test configuration — forces SQLite in-memory so tests never touch the real DB.
"""
import os
import uuid
import random

# Override database URL before importing app so SQLAlchemy never connects to prod
os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ.setdefault('SESSION_SECRET', 'test-secret-key-for-testing-only')
# Tests use the in-memory limiter and must not be treated as a production boot.
os.environ.setdefault('FLASK_ENV', 'development')

import pytest
from main import app as flask_app
from src.models.user import db as _db, User as _User

# Phase 3 (موافقة الشروط): مستخدمو الاختبارات القائمة يمثلون حسابات
# وافقت على النسخة الحالية أصلًا، فيُسجل قبولهم تلقائيًا عند إنشائهم
# مباشرة في قاعدة الاختبار حتى لا تتحول كل الاختبارات لاختبار بوابة
# الشروط. اختبارات الشروط نفسها تعطّل هذا صراحة
# (SAHTY_TEST_AUTO_ACCEPT_TERMS=0) لتختبر القدامى والرفض فعليًا.
# هذا في بنية الاختبار فقط — كود الإنتاج لا يقرأ هذا المتغير أبدًا.
os.environ.setdefault('SAHTY_TEST_AUTO_ACCEPT_TERMS', '1')

from sqlalchemy import event as _sa_event, text as _sa_text


@_sa_event.listens_for(_User, 'after_insert')
def _test_auto_accept_terms(mapper, connection, target):
    if os.environ.get('SAHTY_TEST_AUTO_ACCEPT_TERMS') != '1':
        return
    try:
        from src.models.terms import (
            CURRENT_TERMS_PUBLISHED_AT, CURRENT_TERMS_VERSION,
            terms_body_hash)
        connection.execute(_sa_text(
            'INSERT OR IGNORE INTO terms_versions '
            '(version, published_at, body_hash, created_at) '
            'VALUES (:v, :p, :h, :c)'),
            {'v': CURRENT_TERMS_VERSION,
             'p': CURRENT_TERMS_PUBLISHED_AT,
             'h': terms_body_hash(),
             'c': CURRENT_TERMS_PUBLISHED_AT})
        connection.execute(_sa_text(
            'INSERT OR IGNORE INTO user_terms_acceptances '
            '(user_id, version, accepted_at, ip_address, user_agent, '
            'source) VALUES (:u, :v, :a, NULL, NULL, :s)'),
            {'u': target.id, 'v': CURRENT_TERMS_VERSION,
             'a': CURRENT_TERMS_PUBLISHED_AT, 's': 'register'})
    except Exception:
        pass


@pytest.fixture(scope='session')
def app():
    flask_app.config.update({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_TRACK_MODIFICATIONS': False,
        'WTF_CSRF_ENABLED': False,
        'JWT_SECRET_KEY': 'test-jwt-secret',
        'DEBUG': False,
    })
    ctx = flask_app.app_context()
    ctx.push()
    # Import every model module first so create_all builds ALL tables;
    # otherwise a table exists only if an earlier test happened to
    # import its model (order-dependent "no such table" failures).
    import importlib
    import pkgutil
    import src.models as _models_pkg
    for _mod in pkgutil.iter_modules(_models_pkg.__path__):
        importlib.import_module(f'src.models.{_mod.name}')
    _db.create_all()
    yield flask_app
    _db.drop_all()
    ctx.pop()


@pytest.fixture(scope='session')
def client(app):
    return app.test_client()


def unique_nid():
    """Generate a unique 14-digit national ID."""
    return '2' + ''.join(str(random.randint(0, 9)) for _ in range(13))
