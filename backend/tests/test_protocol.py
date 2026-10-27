import json
import pytest
from pydantic import ValidationError
from app import protocol


def test_persona_roundtrip():
    p = protocol.Persona(name="Dr. Ada", role="Physicist", bio="Quantum person.")
    assert p.name == "Dr. Ada"


def test_client_message_valid():
    m = protocol.ClientMessage.model_validate_json('{"type": "skip"}')
    assert m.type == "skip"


def test_client_message_invalid():
    with pytest.raises(ValidationError):
        protocol.ClientMessage.model_validate_json('{"type": "bogus"}')


def test_create_request_questions_bounds():
    req = protocol.CreateInterviewRequest(subject="x", questions=7, level="academic")
    assert req.questions == 7 and req.level == "academic"
    with pytest.raises(ValidationError):
        protocol.CreateInterviewRequest(subject="x", questions=11)
    with pytest.raises(ValidationError):
        protocol.CreateInterviewRequest(subject="x", questions=2)
    with pytest.raises(ValidationError):
        protocol.CreateInterviewRequest(subject="x", level="bogus")


def test_revoice_message_parses():
    msg = protocol.ClientMessage.model_validate_json(
        '{"type": "revoice",'
        ' "turns": [{"turn_id": 1, "speaker": "guest", "text": "hi"}],'
        ' "voice_host": "A", "voice_guest": "B"}')
    assert msg.turns is not None
    assert msg.turns[0].turn_id == 1
    assert msg.turns[0].speaker == "guest"
    assert msg.voice_host == "A"


def test_events_are_json_serializable():
    for ev in [
        protocol.ev_turn_start(1, "interviewer", "Host", "intro", 0),
        protocol.ev_text_delta(1, "hi"),
        protocol.ev_turn_end(1),
        protocol.ev_audio_start(1),
        protocol.ev_audio_end(1),
        protocol.ev_audio_error(1, "boom"),
        protocol.ev_phase("question", 2),
        protocol.ev_status("running"),
        protocol.ev_error("x"),
    ]:
        json.dumps(ev)
    ev = protocol.ev_audio_start(1)
    assert ev["sample_rate"] == 24000 and ev["format"] == "s16le" and ev["channels"] == 1
    ev = protocol.ev_turn_start(1, "guest", "Dr. Ada", "answer", 2)
    assert ev == {"type": "turn_start", "turn_id": 1, "speaker": "guest",
                  "label": "Dr. Ada", "phase": "answer", "round": 2}
