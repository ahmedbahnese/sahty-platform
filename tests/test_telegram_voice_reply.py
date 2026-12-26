"""Telegram assistant voice reply + saved voice preference."""
import json
import os

os.environ.setdefault('TELEGRAM_BOT_TOKEN', 'test-token')

from src.services import telegram_linking as tg


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(
            {'ok': True, 'result': {'message_id': 42}}).encode()


def test_send_telegram_audio_multipart(monkeypatch):
    seen = {}

    def fake_open(request, timeout=None):
        seen['url'] = request.full_url
        seen['body'] = request.data
        seen['ctype'] = request.headers.get('Content-type')
        return _Resp()

    monkeypatch.setattr(tg.urllib.request, 'urlopen', fake_open)
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'test-token')
    assert tg.send_telegram_audio(123, b'RIFFfakewav') == 42
    assert seen['url'].endswith('/sendAudio')
    assert b'RIFFfakewav' in seen['body']
    assert b'name="audio"' in seen['body']
    assert 'multipart/form-data' in seen['ctype']


def test_send_telegram_audio_no_token_no_claim(monkeypatch):
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', '')
    assert tg.send_telegram_audio(123, b'RIFFfakewav') is None
    assert tg.send_telegram_audio(123, b'') is None
