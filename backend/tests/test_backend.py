from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.core import orchestrator as orchestrator_module
from backend.core.orchestrator import ModelOrchestrator
from backend.core.providers import ProviderError
from backend.core.settings import AppSettings, SettingsStore
from backend.main import app


def test_health_and_settings_are_local_and_secret_free() -> None:
    with TestClient(app) as client:
        assert client.get('/api/health').json()['status'] == 'ok'
        settings = client.get('/api/settings').json()
        assert 'groq_api_key' not in settings
        assert settings['preferred_provider'] == 'auto'


def test_invalid_settings_are_rejected() -> None:
    with TestClient(app) as client:
        assert client.put('/api/settings', json={'preferred_provider': 'remote'}).status_code == 422
        assert client.put('/api/settings', json={'unknown_field': True}).status_code == 422
        assert client.put('/api/settings', json={'temperature': 9}).status_code == 422
        assert client.put('/api/settings', json={'groq_base_url': 'http://example.test/api'}).status_code == 422
        assert client.put('/api/settings', json={'ollama_base_url': 'http://example.test:11434'}).status_code == 422


def test_websocket_protocol_and_invalid_requests() -> None:
    with TestClient(app) as client:
        with client.websocket_connect('/ws') as socket:
            assert socket.receive_json()['type'] == 'system.status'
            assert socket.receive_json()['type'] == 'assistant.ready'
            socket.send_json({'type': 'made.up.event'})
            error = socket.receive_json()
            assert error['type'] == 'assistant.error'
            assert error['code'] == 'invalid_request'
            socket.send_json({'type': 'user.message', 'session_id': 'invalid-1', 'message': ''})
            assert socket.receive_json()['code'] == 'invalid_request'
            socket.send_json({'type': 'user.message', 'session_id': 'invalid-1', 'message': 'ok', 'shell': 'echo unsafe'})
            assert socket.receive_json()['code'] == 'invalid_request'
            socket.send_text('{invalid json')
            malformed = socket.receive_json()
            assert malformed['code'] == 'invalid_request'


def test_websocket_rejects_untrusted_origins() -> None:
    with TestClient(app) as client:
        try:
            with client.websocket_connect('/ws', headers={'origin': 'https://not-local.example'}) as socket:
                socket.receive_json()
        except WebSocketDisconnect as exc:
            assert exc.code in {1008, 1006}


def test_settings_are_atomically_persisted_without_secrets(tmp_path) -> None:
    store = SettingsStore(tmp_path / 'settings.json')
    result = store.update({'preferred_provider': 'ollama', 'ollama_model': 'qwen2.5:3b'})
    persisted = (tmp_path / 'settings.json').read_text(encoding='utf-8')
    assert result.preferred_provider == 'ollama'
    assert 'api_key' not in persisted.lower()
    assert SettingsStore(tmp_path / 'settings.json').get().ollama_model == 'qwen2.5:3b'


def test_provider_failure_falls_back_via_langgraph(monkeypatch) -> None:
    async def fail_groq(_settings, _messages):
        raise ProviderError('groq', 'simulated failure')
        yield ''

    async def good_ollama(_settings, _messages):
        yield 'local response'

    monkeypatch.setattr(orchestrator_module, 'groq_api_key', lambda: 'test-key')
    monkeypatch.setattr(orchestrator_module, 'stream_groq', fail_groq)
    monkeypatch.setattr(orchestrator_module, 'stream_ollama', good_ollama)
    settings = AppSettings(preferred_provider='groq', fallback_enabled=True)
    result = asyncio.run(collect(ModelOrchestrator(), settings))
    assert [chunk[0] for chunk in result] == ['ollama']
    assert ''.join(chunk[2] for chunk in result) == 'local response'


async def collect(orchestrator: ModelOrchestrator, settings: AppSettings):
    return [chunk async for chunk in orchestrator.stream(settings, [{'role': 'user', 'content': 'hello'}])]
