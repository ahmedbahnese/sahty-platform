"""رفع قديم: magic bytes إلزامي، B2 عند التهيئة، محلي عند غيابها."""
import io

from werkzeug.datastructures import FileStorage

from src.services.legacy_upload import (
    content_matches_extension, save_legacy_upload)

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
PDF = b'%PDF-1.4\n' + b'\x00' * 32


def _file(data, name):
    return FileStorage(stream=io.BytesIO(data), filename=name)


def test_magic_mismatch_rejected(tmp_path):
    assert content_matches_extension(PNG, 'png')
    assert not content_matches_extension(b'MZ executable', 'png')
    ref, url = save_legacy_upload(
        _file(b'MZ executable', 'x.png'), 'lab_results',
        {'png', 'pdf'}, str(tmp_path))
    assert ref is None and url is None


def test_local_fallback_when_b2_unconfigured(tmp_path, monkeypatch):
    import src.services.legacy_upload as legacy

    class Off:
        is_configured = False
    monkeypatch.setattr(legacy, 'get_storage_service', lambda: Off())
    ref, url = save_legacy_upload(
        _file(PDF, 'r.pdf'), 'lab_results', {'pdf'}, str(tmp_path))
    assert ref.endswith('.pdf') and url == f'/api/uploads/lab_results/{ref}'
    assert (tmp_path / 'lab_results' / ref).read_bytes() == PDF


def test_b2_reference_when_configured(tmp_path, monkeypatch):
    import src.services.legacy_upload as legacy

    class On:
        is_configured = True

        def upload_file(self, data, filename=None, content_type=None,
                        prefix='uploads'):
            return {'key': f'{prefix}/abc123.pdf', 'size': len(data)}
    monkeypatch.setattr(legacy, 'get_storage_service', lambda: On())
    ref, url = save_legacy_upload(
        _file(PDF, 'r.pdf'), 'lab_results', {'pdf'}, str(tmp_path))
    assert ref == 'b2:legacy/lab_results/abc123.pdf'
    assert url == '/api/uploads/lab_results/abc123.pdf'
    assert not list(tmp_path.rglob('*.pdf'))
