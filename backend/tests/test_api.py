import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client():
    return TestClient(main.app)


def test_voices_fallback_when_ollama_down(client, monkeypatch):
    async def boom():
        raise RuntimeError("no ollama")
    monkeypatch.setattr(main.ollama_client, "list_voices", boom)
    resp = client.get("/api/voices")
    assert resp.status_code == 200
    assert "Preston" in resp.json()["voices"]


def test_voices_from_ollama(client, monkeypatch):
    async def fake():
        return ["Alfie", "Maeve"]
    monkeypatch.setattr(main.ollama_client, "list_voices", fake)
    assert client.get("/api/voices").json()["voices"] == ["Alfie", "Maeve"]


def test_voice_sample_returns_wav(client, monkeypatch):
    async def fake_speech(text, voice=None):
        assert voice == "Maeve"
        assert "Maeve" in text
        yield b"RIFF....WAVEfmt "
        yield b"pcmdata"
    monkeypatch.setattr(main.ollama_client, "speech_bytes", fake_speech)
    resp = client.get("/api/voices/Maeve/sample")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/wav"
    assert resp.content == b"RIFF....WAVEfmt pcmdata"


def test_voice_sample_ollama_down(client, monkeypatch):
    import httpx

    async def fake_speech(text, voice=None):
        raise httpx.ConnectError("refused")
        yield  # pragma: no cover - makes this an async generator
    monkeypatch.setattr(main.ollama_client, "speech_bytes", fake_speech)
    resp = client.get("/api/voices/Maeve/sample")
    assert resp.status_code == 503


def test_create_interview_returns_persona(client, monkeypatch):
    async def fake_chat(messages, model=None, json_mode=False):
        return '{"name": "Dr. Ada", "role": "Physicist", "bio": "Quantum."}'
    monkeypatch.setattr(main.ollama_client, "chat_text", fake_chat)
    resp = client.post("/api/interviews", json={"subject": "quantum computing"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["persona"]["name"] == "Dr. Ada"
    assert body["id"] in main.sessions


def test_create_interview_stores_questions_and_level(client, monkeypatch):
    async def fake_chat(messages, model=None, json_mode=False):
        return '{"name": "Dr. Ada", "role": "Physicist", "bio": "Quantum."}'
    monkeypatch.setattr(main.ollama_client, "chat_text", fake_chat)
    resp = client.post("/api/interviews", json={
        "subject": "quantum computing", "questions": 8, "level": "technical"})
    assert resp.status_code == 200
    sess = main.sessions[resp.json()["id"]]
    assert sess["questions"] == 8
    assert sess["level"] == "technical"


def test_create_interview_rejects_bad_questions(client):
    resp = client.post("/api/interviews", json={"subject": "x", "questions": 11})
    assert resp.status_code == 422


def test_create_interview_fallback_persona(client, monkeypatch):
    async def fake_chat(messages, model=None, json_mode=False):
        return "not json at all"
    monkeypatch.setattr(main.ollama_client, "chat_text", fake_chat)
    resp = client.post("/api/interviews", json={"subject": "rust"})
    assert resp.status_code == 200
    assert resp.json()["persona"]["name"]


def test_create_interview_ollama_down(client, monkeypatch):
    import httpx

    async def fake_chat(messages, model=None, json_mode=False):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(main.ollama_client, "chat_text", fake_chat)
    resp = client.post("/api/interviews", json={"subject": "rust"})
    assert resp.status_code == 503


def test_create_interview_ollama_error_frame(client, monkeypatch):
    async def fake_chat(messages, model=None, json_mode=False):
        raise RuntimeError("ollama chat error: model exploded")
    monkeypatch.setattr(main.ollama_client, "chat_text", fake_chat)
    resp = client.post("/api/interviews", json={"subject": "rust"})
    assert resp.status_code == 503
