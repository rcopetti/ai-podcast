import json

import pytest
from fastapi.testclient import TestClient

from app import main, orchestrator
from app.protocol import Persona


@pytest.fixture
def session_id(client_deps):
    main.sessions["abc"] = {"subject": "rust", "persona": client_deps,
                            "voice_host": "Preston", "voice_guest": "Maeve"}
    return "abc"


@pytest.fixture
def client_deps(monkeypatch):
    async def chat_stream(messages):
        yield "hello there"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        yield b"\x01\x00" * 4

    monkeypatch.setattr(main, "deps", orchestrator.Deps(
        chat_stream=chat_stream, decide=decide, speech=speech))
    return Persona(name="Ada", role="Eng", bio="bio")


def test_ws_full_run(session_id):
    client = TestClient(main.app)
    with client.websocket_connect(f"/api/interviews/{session_id}/stream") as ws:
        ws.send_text('{"type": "start"}')
        events, binary = [], 0
        while True:
            msg = ws.receive()
            if "bytes" in msg and msg["bytes"] is not None:
                binary += 1
                continue
            ev = json.loads(msg["text"])
            events.append(ev)
            if ev["type"] == "status" and ev["state"] == "done":
                break
    assert events[0] == {"type": "status", "state": "running"}
    assert any(e["type"] == "turn_start" for e in events)
    assert any(e["type"] == "text_delta" and e["text"] == "hello there" for e in events)
    assert any(e["type"] == "audio_start" and e["sample_rate"] == 24000 for e in events)
    assert binary > 0
    turns = [e for e in events if e["type"] == "turn_start"]
    assert len(turns) == 8  # intro + 3x(q,a) + closing


def test_ws_stop(session_id):
    client = TestClient(main.app)
    with client.websocket_connect(f"/api/interviews/{session_id}/stream") as ws:
        ws.send_text('{"type": "start"}')
        ws.send_text('{"type": "stop"}')
        events = []
        while True:
            msg = ws.receive()
            if msg.get("text"):
                ev = json.loads(msg["text"])
                events.append(ev)
                if ev["type"] == "status" and ev["state"] in ("stopped", "done"):
                    break
    assert events[-1]["state"] == "stopped"


def test_ws_unknown_id():
    client = TestClient(main.app)
    with client.websocket_connect("/api/interviews/nope/stream") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"


def test_ws_revoice(session_id):
    client = TestClient(main.app)
    with client.websocket_connect(f"/api/interviews/{session_id}/stream") as ws:
        ws.send_text(json.dumps({
            "type": "revoice",
            "turns": [{"turn_id": 1, "speaker": "guest", "text": "hi"}],
            "voice_host": "H2", "voice_guest": "G2"}))
        events, binary = [], 0
        while True:
            msg = ws.receive()
            if "bytes" in msg and msg["bytes"] is not None:
                binary += 1
                continue
            ev = json.loads(msg["text"])
            events.append(ev)
            if ev["type"] == "status" and ev["state"] in ("done", "stopped"):
                break
    assert events[0] == {"type": "status", "state": "running"}
    assert events[-1] == {"type": "status", "state": "done"}
    assert [e["type"] for e in events].count("audio_start") == 1
    assert binary == 1


def test_session_survives_stream_close(session_id):
    client = TestClient(main.app)
    with client.websocket_connect(f"/api/interviews/{session_id}/stream") as ws:
        ws.send_text('{"type": "start"}')
        while True:
            msg = ws.receive()
            if msg.get("text"):
                ev = json.loads(msg["text"])
                if ev["type"] == "status" and ev["state"] in ("done", "stopped", "error"):
                    break
    assert session_id in main.sessions  # retained so a later revoice resolves
