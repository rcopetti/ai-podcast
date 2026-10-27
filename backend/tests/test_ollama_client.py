import json

import httpx
import pytest

from app import ollama_client


def test_parse_chat_line_content():
    line = '{"model":"m","message":{"role":"assistant","content":"Hello"},"done":false}'
    assert ollama_client.parse_chat_line(line) == "Hello"


def test_parse_chat_line_done():
    line = '{"done":true,"message":{"role":"assistant","content":""}}'
    assert ollama_client.parse_chat_line(line) is None


def test_parse_chat_line_blank():
    assert ollama_client.parse_chat_line("") is None
    assert ollama_client.parse_chat_line("   ") is None


def test_build_chat_payload_json_mode():
    p = ollama_client.build_chat_payload([{"role": "user", "content": "hi"}], json_mode=True)
    assert p["format"] == "json" and p["stream"] is True
    p2 = ollama_client.build_chat_payload([{"role": "user", "content": "hi"}])
    assert "format" not in p2


def test_build_speech_payload_voice():
    p = ollama_client.build_speech_payload("hello", "Maeve")
    assert p == {"model": "phonon", "input": "hello", "voice": "Maeve"}
    p2 = ollama_client.build_speech_payload("hello", None)
    assert "voice" not in p2


def test_build_chat_payload_default_model():
    p = ollama_client.build_chat_payload([{"role": "user", "content": "hi"}])
    assert p["model"] == "gemma4:e2b"
    p2 = ollama_client.build_chat_payload([{"role": "user", "content": "hi"}], model="custom")
    assert p2["model"] == "custom"


@pytest.mark.asyncio
async def test_chat_stream_parses_ndjson(monkeypatch):
    body = b'{"message":{"content":"He"}}\n{"message":{"content":"llo"}}\n{"done":true}\n'
    def handler(request):
        return httpx.Response(200, content=body)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(ollama_client.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    assert [d async for d in ollama_client.chat_stream([{"role": "user", "content": "hi"}])] == ["He", "llo"]


@pytest.mark.asyncio
async def test_chat_stream_raises_on_error_frame(monkeypatch):
    body = b'{"error":"model exploded"}\n'
    def handler(request):
        return httpx.Response(200, content=body)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(ollama_client.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(RuntimeError, match="model exploded"):
        _ = [d async for d in ollama_client.chat_stream([{"role": "user", "content": "hi"}])]
