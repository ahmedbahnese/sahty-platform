"""الدليل لا يبيضّ: حدّ خطأ عربي بزر إعادة محاولة + تطبيع رد API."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='utf-8').read()


def test_boundary_component_arabic_retry():
    src = read('src/components/DirectoryErrorBoundary.jsx')
    assert 'getDerivedStateFromError' in src
    assert 'تعذر عرض الدليل الطبي' in src
    assert 'إعادة المحاولة' in src
    assert 'role="alert"' in src
    # ألوان من متغيرات CSS فقط
    assert 'var(--brand)' in src and 'var(--surface)' in src


def test_directory_routes_wrapped():
    app = read('src/App.jsx')
    for path in ('/hospitals', '/directory', '/labs-directory',
                 '/pharmacies', '/radiology-centers'):
        assert f'path="{path}" element={{<DirectoryErrorBoundary>' in app


def test_unexpected_api_shape_normalized():
    page = read('src/pages/HealthcareDirectoryPage.jsx')
    assert 'Array.isArray(data.facilities)' in page
    assert 'Array.isArray(data.governorates)' in page
    assert 'setRetryNonce' in page
