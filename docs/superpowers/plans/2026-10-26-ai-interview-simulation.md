# AI Interview Simulation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local AI "podcast" simulator: two Ollama-backed agents (interviewer + guest) run a 3-question interview on a user-chosen subject, with every turn streamed as phonon TTS audio that plays in the browser while still generating.

**Architecture:** FastAPI backend runs an explicit asyncio state machine (orchestrator) per interview session. A single WebSocket carries JSON text events and binary PCM audio frames to a React (Vite+TS) frontend, which renders a live transcript and schedules PCM into an AudioContext. Ollama provides chat (`gemma4:e2b` via `/api/chat`) and speech (`phonon` via `/v1/audio/speech`, WAV streamed, 24 kHz s16le mono).

**Tech Stack:** Python 3.14 / FastAPI / uvicorn / httpx / pydantic / pytest / pytest-asyncio · React 18 / TypeScript / Vite / vitest · Ollama local models.

**Spec:** `docs/superpowers/specs/2026-10-26-ai-interview-simulation-design.md`

**Conventions:**
- Backend code lives in `backend/app/`; tests in `backend/tests/`. Run pytest as `cd backend && .venv/bin/python -m pytest tests/ -v`.
- Frontend code lives in `frontend/src/`; run vitest as `cd frontend && npx vitest run`.
- Server→client frames: JSON text frames for events; raw binary frames for PCM audio. Binary frames always belong to the most recent `audio_start`'s `turn_id` (orchestrator streams at most one audio turn at a time).
- Commit after every task. Branch: `feature/ai-interview-simulation`.

---

### Task 1: Backend scaffold + config

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/app/__init__.py` (empty)
- Create: `backend/app/config.py`
- Create: `backend/tests/__init__.py` (empty)

- [ ] **Step 1: Create requirements.txt**

```text
fastapi
uvicorn
httpx
pydantic
pytest
pytest-asyncio
```

- [ ] **Step 2: Create config.py**

```python
import os

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "gemma4:e2b")
TTS_MODEL = os.environ.get("TTS_MODEL", "phonon")
DEFAULT_HOST_VOICE = os.environ.get("HOST_VOICE", "Preston")
DEFAULT_GUEST_VOICE = os.environ.get("GUEST_VOICE", "Maeve")
QUESTIONS_PER_INTERVIEW = 3
SAMPLE_RATE = 24000
AUDIO_CHUNK_SIZE = 8192
REQUEST_TIMEOUT = 180.0

FALLBACK_VOICES = [
    "Alfie", "Bryony", "Delia", "Easton", "Edwin", "Everly", "Freya",
    "Hadley", "Harper", "Hugh", "Imogen", "Juniper", "Lottie", "Maeve",
    "Micah", "Miles", "Pippa", "Preston", "Russell", "Spencer", "Teddy",
    "Toby", "Trevor", "Zoey", "default",
]
```

- [ ] **Step 3: Create venv and install**

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Expected: installs cleanly.

- [ ] **Step 4: Smoke-test the import**

```bash
cd backend && .venv/bin/python -c "from app import config; print(config.CHAT_MODEL, config.TTS_MODEL)"
```

Expected: `gemma4:e2b phonon`

- [ ] **Step 5: Commit**

```bash
git add backend/requirements.txt backend/app backend/tests && git commit -m "backend: scaffold + config"
```

---

### Task 2: WS protocol schemas

**Files:**
- Create: `backend/app/protocol.py`
- Test: `backend/tests/test_protocol.py`

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_protocol.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.protocol'`

- [ ] **Step 3: Implement protocol.py**

```python
from typing import Literal
from pydantic import BaseModel

from . import config

Speaker = Literal["interviewer", "guest"]
Phase = Literal["intro", "question", "answer", "followup", "followup_answer", "closing"]
Status = Literal["running", "paused", "done", "stopped", "error"]


class Persona(BaseModel):
    name: str
    role: str
    bio: str


class CreateInterviewRequest(BaseModel):
    subject: str
    guest_hint: str | None = None
    voice_host: str | None = None
    voice_guest: str | None = None


class CreateInterviewResponse(BaseModel):
    id: str
    persona: Persona


class ClientMessage(BaseModel):
    type: Literal["start", "pause", "resume", "skip", "stop"]


def ev_turn_start(turn_id: int, speaker: str, label: str, phase: str, round: int) -> dict:
    return {"type": "turn_start", "turn_id": turn_id, "speaker": speaker,
            "label": label, "phase": phase, "round": round}


def ev_text_delta(turn_id: int, text: str) -> dict:
    return {"type": "text_delta", "turn_id": turn_id, "text": text}


def ev_turn_end(turn_id: int) -> dict:
    return {"type": "turn_end", "turn_id": turn_id}


def ev_audio_start(turn_id: int) -> dict:
    return {"type": "audio_start", "turn_id": turn_id,
            "sample_rate": config.SAMPLE_RATE, "format": "s16le", "channels": 1}


def ev_audio_end(turn_id: int) -> dict:
    return {"type": "audio_end", "turn_id": turn_id}


def ev_audio_error(turn_id: int, message: str) -> dict:
    return {"type": "audio_error", "turn_id": turn_id, "message": message}


def ev_phase(phase: str, round: int) -> dict:
    return {"type": "phase", "phase": phase, "round": round}


def ev_status(state: str) -> dict:
    return {"type": "status", "state": state}


def ev_error(message: str) -> dict:
    return {"type": "error", "message": message}
```

- [ ] **Step 4: Run tests**

Run: `cd backend && .venv/bin/python -m pytest tests/test_protocol.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/protocol.py backend/tests/test_protocol.py && git commit -m "backend: WS protocol schemas"
```

---

### Task 3: Ollama client

**Files:**
- Create: `backend/app/ollama_client.py`
- Test: `backend/tests/test_ollama_client.py`

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_ollama_client.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement ollama_client.py**

```python
import json
from typing import AsyncIterator

import httpx

from . import config


def parse_chat_line(line: str) -> str | None:
    if not line.strip():
        return None
    data = json.loads(line)
    return data.get("message", {}).get("content") or None


def build_chat_payload(messages: list[dict], model: str | None = None,
                       json_mode: bool = False) -> dict:
    payload = {"model": model or config.CHAT_MODEL, "messages": messages, "stream": True}
    if json_mode:
        payload["format"] = "json"
    return payload


def build_speech_payload(text: str, voice: str | None) -> dict:
    payload = {"model": config.TTS_MODEL, "input": text}
    if voice:
        payload["voice"] = voice
    return payload


async def chat_stream(messages: list[dict], model: str | None = None,
                      json_mode: bool = False) -> AsyncIterator[str]:
    timeout = httpx.Timeout(config.REQUEST_TIMEOUT)
    async with httpx.AsyncClient(base_url=config.OLLAMA_BASE_URL, timeout=timeout) as client:
        async with client.stream("POST", "/api/chat",
                                 json=build_chat_payload(messages, model, json_mode)) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                content = parse_chat_line(line)
                if content:
                    yield content


async def chat_text(messages: list[dict], model: str | None = None,
                    json_mode: bool = False) -> str:
    return "".join([d async for d in chat_stream(messages, model, json_mode)])


async def speech_bytes(text: str, voice: str | None = None) -> AsyncIterator[bytes]:
    timeout = httpx.Timeout(config.REQUEST_TIMEOUT)
    async with httpx.AsyncClient(base_url=config.OLLAMA_BASE_URL, timeout=timeout) as client:
        async with client.stream("POST", "/v1/audio/speech",
                                 json=build_speech_payload(text, voice)) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(config.AUDIO_CHUNK_SIZE):
                yield chunk


async def list_voices() -> list[str]:
    async with httpx.AsyncClient(base_url=config.OLLAMA_BASE_URL, timeout=10) as client:
        resp = await client.post("/api/show", json={"model": config.TTS_MODEL})
        resp.raise_for_status()
        return resp.json().get("voices") or []
```

- [ ] **Step 4: Run tests**

Run: `cd backend && .venv/bin/python -m pytest tests/test_ollama_client.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/ollama_client.py backend/tests/test_ollama_client.py && git commit -m "backend: ollama client (chat + speech streams)"
```

---

### Task 4: TTS WAV-header stripping

**Files:**
- Create: `backend/app/tts.py`
- Test: `backend/tests/test_tts.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest
from app import tts


async def collect(gen):
    return [c async for c in gen]


async def aiter(chunks):
    for c in chunks:
        yield c


@pytest.mark.asyncio
async def test_strips_44_byte_header():
    header = b"H" * 44
    pcm = b"\x01\x02\x03\x04"
    out = await collect(tts.strip_wav_header(aiter([header + pcm])))
    assert out == [pcm]


@pytest.mark.asyncio
async def test_header_split_across_chunks():
    chunks = [b"H" * 20, b"H" * 24 + b"\xAA", b"\xBB\xCC"]
    out = await collect(tts.strip_wav_header(aiter(chunks)))
    assert out == [b"\xAA", b"\xBB\xCC"]


@pytest.mark.asyncio
async def test_stream_shorter_than_header_yields_nothing():
    out = await collect(tts.strip_wav_header(aiter([b"short"])))
    assert out == []
```

Add `asyncio_mode` config: append to `backend/requirements.txt` nothing needed — instead create `backend/tests/conftest.py`:

```python
import pytest

pytest_plugins = ()
```

and create `backend/pytest.ini`:

```ini
[pytest]
asyncio_mode = auto
```

(With `asyncio_mode = auto` the `@pytest.mark.asyncio` markers are optional but harmless.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_tts.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement tts.py**

```python
from typing import AsyncIterator

from . import ollama_client

WAV_HEADER_SIZE = 44


async def strip_wav_header(chunks: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    it = chunks.__aiter__()
    buf = bytearray()
    try:
        while len(buf) < WAV_HEADER_SIZE:
            buf.extend(await it.__anext__())
    except StopAsyncIteration:
        return
    if len(buf) > WAV_HEADER_SIZE:
        yield bytes(buf[WAV_HEADER_SIZE:])
    async for chunk in it:
        yield chunk


async def speech_pcm(text: str, voice: str | None = None) -> AsyncIterator[bytes]:
    async for chunk in strip_wav_header(ollama_client.speech_bytes(text, voice)):
        yield chunk
```

- [ ] **Step 4: Run tests**

Run: `cd backend && .venv/bin/python -m pytest tests/test_tts.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/tts.py backend/tests/test_tts.py backend/tests/conftest.py backend/pytest.ini && git commit -m "backend: TTS wav header stripping"
```

---

### Task 5: Agent prompts + persona parsing

**Files:**
- Create: `backend/app/agents.py`
- Test: `backend/tests/test_agents.py`

- [ ] **Step 1: Write the failing test**

```python
from app import agents
from app.protocol import Persona


P = Persona(name="Dr. Ada Reyes", role="Compiler engineer", bio="Builds toolchains.")


def test_parse_persona_valid_json():
    p = agents.parse_persona('{"name": "Ada", "role": "Eng", "bio": "stuff"}')
    assert p and p.name == "Ada"


def test_parse_persona_wrapped_in_text():
    p = agents.parse_persona('Here you go! {"name": "Ada", "role": "Eng", "bio": "b"} hope it helps')
    assert p and p.role == "Eng"


def test_parse_persona_invalid():
    assert agents.parse_persona("no json here") is None
    assert agents.parse_persona('{"name": "only"}') is None


def test_fallback_persona():
    p = agents.fallback_persona("compilers")
    assert "compilers" in p.role


def test_parse_decision():
    assert agents.parse_decision("FOLLOWUP") == "FOLLOWUP"
    assert agents.parse_decision("followup.") == "FOLLOWUP"
    assert agents.parse_decision("NEXT") == "NEXT"
    assert agents.parse_decision("gibberish") == "NEXT"


def test_persona_messages_with_and_without_hint():
    with_hint = agents.persona_messages("rust", "a grumpy veteran")
    without = agents.persona_messages("rust", None)
    assert "grumpy veteran" in with_hint[0]["content"]
    assert "Invent an expert" in without[0]["content"]


def test_history_for_labels_and_roles():
    history = [
        {"speaker": "interviewer", "text": "Welcome!"},
        {"speaker": "guest", "text": "Thanks!"},
    ]
    guest_view = agents.history_for("guest", history)
    assert guest_view[0]["role"] == "user" and guest_view[0]["content"].startswith("Host: ")
    assert guest_view[1]["role"] == "assistant"
    host_view = agents.history_for("interviewer", history)
    assert host_view[0]["role"] == "assistant"
    assert host_view[1]["content"].startswith("Guest: ")


def test_question_message_includes_round():
    msgs = agents.question_messages("rust", P, [], n=2, total=3)
    assert "question number 2 of 3" in msgs[-1]["content"].lower()


def test_all_builders_return_message_lists():
    for msgs in [
        agents.intro_messages("s", P, []),
        agents.followup_decision_messages("s", P, []),
        agents.followup_messages("s", P, []),
        agents.closing_messages("s", P, []),
        agents.guest_answer_messages("s", P, []),
        agents.guest_reply_messages("s", P, []),
    ]:
        assert msgs[0]["role"] == "system"
        assert msgs[-1]["role"] == "user"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_agents.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement agents.py**

```python
import json

from .protocol import Persona

HOST_LABEL = "Host"


def persona_messages(subject: str, hint: str | None) -> list[dict]:
    base = f'You are casting a guest for a podcast interview about "{subject}".'
    if hint:
        base += f' The producer suggested: "{hint}". Expand this hint into a full persona.'
    else:
        base += " Invent an expert guest who fits the subject."
    base += ' Reply with ONLY a JSON object: {"name": "...", "role": "...", "bio": "2-3 sentences"}'
    return [{"role": "user", "content": base}]


def parse_persona(text: str) -> Persona | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
        return Persona(name=str(data["name"]), role=str(data["role"]), bio=str(data["bio"]))
    except Exception:
        return None


def fallback_persona(subject: str) -> Persona:
    return Persona(name="Alex Morgan", role=f"Expert on {subject}",
                   bio=f"Alex Morgan is a seasoned expert on {subject}.")


def parse_decision(text: str) -> str:
    return "FOLLOWUP" if "FOLLOWUP" in text.upper() else "NEXT"


def _interviewer_system(subject: str, persona: Persona) -> str:
    return (f'You are the host of a podcast interview about "{subject}". '
            f"Your guest is {persona.name}, {persona.role}. {persona.bio} "
            "Be warm, curious, and concise. Speak in short paragraphs suitable for "
            "text-to-speech. Never use emojis, markdown, or stage directions.")


def _guest_system(subject: str, persona: Persona) -> str:
    return (f"You are {persona.name}, {persona.role}. {persona.bio} "
            f'You are being interviewed on a podcast about "{subject}". '
            "Answer in character: confident, specific, conversational. "
            "Short paragraphs suitable for text-to-speech. No emojis or markdown.")


def history_for(speaker: str, history: list[dict]) -> list[dict]:
    out = []
    for m in history:
        if m["speaker"] == speaker:
            out.append({"role": "assistant", "content": m["text"]})
        else:
            label = "Host" if m["speaker"] == "interviewer" else "Guest"
            out.append({"role": "user", "content": f"{label}: {m['text']}"})
    return out


def _interviewer_msgs(subject, persona, history, instruction):
    return ([{"role": "system", "content": _interviewer_system(subject, persona)}]
            + history_for("interviewer", history)
            + [{"role": "user", "content": instruction}])


def _guest_msgs(subject, persona, history, instruction):
    return ([{"role": "system", "content": _guest_system(subject, persona)}]
            + history_for("guest", history)
            + [{"role": "user", "content": instruction}])


def intro_messages(subject: str, persona: Persona, history: list[dict]) -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "Open the show: welcome listeners and introduce your guest. 2-3 sentences.")


def question_messages(subject: str, persona: Persona, history: list[dict],
                      n: int, total: int) -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             f"Ask question number {n} of {total}. Build on the conversation so far. One question only.")


def followup_decision_messages(subject: str, persona: Persona, history: list[dict]) -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "Decide your next move. Reply with exactly one word: FOLLOWUP if you want to react "
                             "to the guest's last answer with a comment they can confirm or argue with, or NEXT "
                             "to move on to the next question.")


def followup_messages(subject: str, persona: Persona, history: list[dict]) -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "React to the guest's last answer with a brief comment they can confirm or argue "
                             "with. 1-2 sentences, ending in a way that invites a response.")


def closing_messages(subject: str, persona: Persona, history: list[dict]) -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "Thank the guest warmly and close the show. 2 sentences.")


def guest_answer_messages(subject: str, persona: Persona, history: list[dict]) -> list[dict]:
    return _guest_msgs(subject, persona, history,
                       "Answer the host's question in character. 2-4 sentences.")


def guest_reply_messages(subject: str, persona: Persona, history: list[dict]) -> list[dict]:
    return _guest_msgs(subject, persona, history,
                       "Respond to the host's comment — confirm it or push back. 1-3 sentences.")
```

- [ ] **Step 4: Run tests**

Run: `cd backend && .venv/bin/python -m pytest tests/test_agents.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/agents.py backend/tests/test_agents.py && git commit -m "backend: agent prompts + persona parsing"
```

---

### Task 6: Orchestrator (interview state machine)

**Files:**
- Create: `backend/app/orchestrator.py`
- Test: `backend/tests/test_orchestrator.py`

Design: `Orchestrator(subject, persona, voice_host, voice_guest, send, deps)` where `send` is an async callable accepting `dict` (JSON event) or `bytes` (PCM frame). `deps` is a `Deps` dataclass of callables (`chat_stream`, `decide`, `speech`) — tests inject fakes; production uses `default_deps()`.

- [ ] **Step 1: Write the failing test**

```python
import pytest
from app import orchestrator
from app.protocol import Persona


P = Persona(name="Dr. Ada", role="Physicist", bio="Quantum.")


def make_deps(texts, decisions):
    """texts: list[str] served to chat_stream in order; decisions: list[str] for decide()."""
    texts = list(texts)
    decisions = list(decisions)

    async def chat_stream(messages):
        text = texts.pop(0) if texts else "..."
        yield text

    async def decide(messages):
        return decisions.pop(0) if decisions else "NEXT"

    async def speech(text, voice):
        yield b"\x01\x00" * 4

    return orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)


class Recorder:
    def __init__(self):
        self.events = []
        self.binary = []

    async def __call__(self, msg):
        (self.binary if isinstance(msg, (bytes, bytearray)) else self.events).append(msg)


def types(events):
    return [e["type"] for e in events]


def phases(events):
    return [(e["phase"], e.get("round")) for e in events if e["type"] == "phase"]


def make_orch(rec, deps):
    return orchestrator.Orchestrator(
        subject="rust", persona=P, voice_host="Preston", voice_guest="Maeve",
        send=rec, deps=deps)


@pytest.mark.asyncio
async def test_full_interview_with_one_followup():
    rec = Recorder()
    deps = make_deps(["intro"] + ["q1", "a1", "f1", "fa1"] + ["q2", "a2"] + ["q3", "a3"] + ["bye"],
                     ["FOLLOWUP", "NEXT", "NEXT"])
    orch = make_orch(rec, deps)
    await orch.run()
    assert phases(rec.events) == [
        ("intro", 0),
        ("question", 1), ("answer", 1), ("followup", 1), ("followup_answer", 1),
        ("question", 2), ("answer", 2),
        ("question", 3), ("answer", 3),
        ("closing", 0),
    ]
    assert rec.events[0] == {"type": "status", "state": "running"}
    assert rec.events[-1] == {"type": "status", "state": "done"}
    turns = [e for e in rec.events if e["type"] == "turn_start"]
    assert len(turns) == 10
    assert [t["speaker"] for t in turns] == [
        "interviewer", "interviewer", "guest", "interviewer", "guest",
        "interviewer", "guest", "interviewer", "guest", "interviewer"]
    assert rec.binary  # PCM flowed
    assert all(t["label"] for t in turns)


@pytest.mark.asyncio
async def test_no_followups():
    rec = Recorder()
    deps = make_deps(["i", "q1", "a1", "q2", "a2", "q3", "a3", "bye"], ["NEXT", "NEXT", "NEXT"])
    orch = make_orch(rec, deps)
    await orch.run()
    assert phases(rec.events) == [
        ("intro", 0),
        ("question", 1), ("answer", 1),
        ("question", 2), ("answer", 2),
        ("question", 3), ("answer", 3),
        ("closing", 0),
    ]


@pytest.mark.asyncio
async def test_stop_ends_interview_early():
    rec = Recorder()
    deps = make_deps(["i", "q1", "a1", "q2", "a2", "q3", "a3", "bye"], [])
    orch = make_orch(rec, deps)
    orig_send = orch._send

    async def send_and_stop(msg):
        await orig_send(msg)
        if isinstance(msg, dict) and msg.get("phase") == "answer":
            orch.stop()

    orch._send = send_and_stop
    await orch.run()
    assert rec.events[-1] == {"type": "status", "state": "stopped"}
    assert ("closing", 0) not in phases(rec.events)


@pytest.mark.asyncio
async def test_tts_failure_keeps_interview_going():
    rec = Recorder()

    async def chat_stream(messages):
        yield "text"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        raise RuntimeError("tts down")
        yield

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    await orch.run()
    assert rec.events[-1] == {"type": "status", "state": "done"}
    assert "audio_error" in types(rec.events)
    assert "audio_end" in types(rec.events)


@pytest.mark.asyncio
async def test_history_accumulates():
    rec = Recorder()
    deps = make_deps(["intro-txt", "q1", "a1", "q2", "a2", "q3", "a3", "bye"], ["NEXT"] * 3)
    orch = make_orch(rec, deps)
    await orch.run()
    assert len(orch.history) == 8
    assert orch.history[0] == {"speaker": "interviewer", "text": "intro-txt"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_orchestrator.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement orchestrator.py**

```python
import asyncio
from dataclasses import dataclass
from typing import AsyncIterator, Awaitable, Callable

from . import agents, config, ollama_client, protocol, tts
from .protocol import Persona

SendFunc = Callable[[dict | bytes], Awaitable[None]]
ChatStreamFunc = Callable[[list[dict]], AsyncIterator[str]]
DecideFunc = Callable[[list[dict]], Awaitable[str]]
SpeechFunc = Callable[[str, str | None], AsyncIterator[bytes]]


@dataclass
class Deps:
    chat_stream: ChatStreamFunc
    decide: DecideFunc
    speech: SpeechFunc


def default_deps() -> Deps:
    return Deps(chat_stream=ollama_client.chat_stream,
                decide=ollama_client.chat_text,
                speech=tts.speech_pcm)


class Orchestrator:
    def __init__(self, subject: str, persona: Persona, voice_host: str,
                 voice_guest: str, send: SendFunc, deps: Deps | None = None):
        self.subject = subject
        self.persona = persona
        self.voice_host = voice_host
        self.voice_guest = voice_guest
        self._send = send
        self.deps = deps or default_deps()
        self.history: list[dict] = []
        self.turn_id = 0
        self._pause = asyncio.Event()
        self._pause.set()
        self._skip = False
        self._stopped = False

    def pause(self):
        self._pause.clear()

    def resume(self):
        self._pause.set()

    def skip(self):
        self._skip = True
        self._pause.set()

    def stop(self):
        self._stopped = True
        self._pause.set()

    async def run(self):
        try:
            await self._send(protocol.ev_status("running"))
            await self._interviewer_turn("intro", 0,
                lambda s, p, h: agents.intro_messages(s, p, h))
            for r in range(1, config.QUESTIONS_PER_INTERVIEW + 1):
                if self._stopped:
                    break
                await self._interviewer_turn("question", r,
                    lambda s, p, h, r=r: agents.question_messages(
                        s, p, h, n=r, total=config.QUESTIONS_PER_INTERVIEW))
                if self._stopped:
                    break
                await self._guest_turn("answer", r, agents.guest_answer_messages)
                if self._stopped:
                    break
                if await self._should_followup():
                    await self._interviewer_turn("followup", r, agents.followup_messages)
                    if self._stopped:
                        break
                    await self._guest_turn("followup_answer", r, agents.guest_reply_messages)
            if not self._stopped:
                await self._interviewer_turn("closing", 0, agents.closing_messages)
            await self._send(protocol.ev_status("stopped" if self._stopped else "done"))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            await self._send(protocol.ev_error(str(e)))
            await self._send(protocol.ev_status("error"))

    async def _interviewer_turn(self, phase: str, round_: int, build):
        await self._checkpoint()
        if self._stopped:
            return
        msgs = build(self.subject, self.persona, self.history)
        text = await self._speak_turn("interviewer", agents.HOST_LABEL, phase,
                                      round_, msgs, self.voice_host)
        self.history.append({"speaker": "interviewer", "text": text})

    async def _guest_turn(self, phase: str, round_: int, build):
        await self._checkpoint()
        if self._stopped:
            return
        msgs = build(self.subject, self.persona, self.history)
        text = await self._speak_turn("guest", self.persona.name, phase,
                                      round_, msgs, self.voice_guest)
        self.history.append({"speaker": "guest", "text": text})

    async def _speak_turn(self, speaker: str, label: str, phase: str,
                          round_: int, messages: list[dict], voice: str) -> str:
        self.turn_id += 1
        tid = self.turn_id
        await self._send(protocol.ev_phase(phase, round_))
        await self._send(protocol.ev_turn_start(tid, speaker, label, phase, round_))
        parts: list[str] = []
        try:
            async for delta in self.deps.chat_stream(messages):
                if self._stopped or self._skip:
                    break
                parts.append(delta)
                await self._send(protocol.ev_text_delta(tid, delta))
        except Exception:
            pass
        text = "".join(parts).strip() or "Let's move on."
        await self._send(protocol.ev_turn_end(tid))
        if not self._stopped and not self._skip:
            await self._send(protocol.ev_audio_start(tid))
            try:
                async for pcm in self.deps.speech(text, voice):
                    if self._stopped or self._skip:
                        break
                    await self._send(pcm)
            except Exception as e:
                await self._send(protocol.ev_audio_error(tid, str(e)))
            finally:
                await self._send(protocol.ev_audio_end(tid))
        self._skip = False
        return text

    async def _should_followup(self) -> bool:
        try:
            msgs = agents.followup_decision_messages(self.subject, self.persona, self.history)
            return agents.parse_decision(await self.deps.decide(msgs)) == "FOLLOWUP"
        except Exception:
            return False

    async def _checkpoint(self):
        await self._pause.wait()
```

- [ ] **Step 4: Run tests**

Run: `cd backend && .venv/bin/python -m pytest tests/test_orchestrator.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/orchestrator.py backend/tests/test_orchestrator.py && git commit -m "backend: interview orchestrator state machine"
```

---

### Task 7: REST endpoints (voices + create interview)

**Files:**
- Create: `backend/app/main.py`
- Test: `backend/tests/test_api.py`

- [ ] **Step 1: Write the failing test**

```python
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


def test_create_interview_returns_persona(client, monkeypatch):
    async def fake_chat(messages, model=None, json_mode=False):
        return '{"name": "Dr. Ada", "role": "Physicist", "bio": "Quantum."}'
    monkeypatch.setattr(main.ollama_client, "chat_text", fake_chat)
    resp = client.post("/api/interviews", json={"subject": "quantum computing"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["persona"]["name"] == "Dr. Ada"
    assert body["id"] in main.sessions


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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_api.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement main.py**

```python
import asyncio
import json
import uuid

import httpx
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import agents, config, ollama_client, orchestrator, protocol

app = FastAPI(title="AI Interview Simulation")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_methods=["*"], allow_headers=["*"])

sessions: dict[str, dict] = {}
deps = orchestrator.default_deps()


@app.get("/api/voices")
async def voices():
    try:
        v = await ollama_client.list_voices()
        if v:
            return {"voices": v}
    except Exception:
        pass
    return {"voices": config.FALLBACK_VOICES}


@app.post("/api/interviews", response_model=protocol.CreateInterviewResponse)
async def create_interview(req: protocol.CreateInterviewRequest):
    msgs = agents.persona_messages(req.subject, req.guest_hint)
    persona = None
    try:
        for _ in range(2):
            persona = agents.parse_persona(await ollama_client.chat_text(msgs, json_mode=True))
            if persona:
                break
    except httpx.HTTPError as e:
        raise HTTPException(status_code=503, detail=f"Ollama unavailable: {e}")
    persona = persona or agents.fallback_persona(req.subject)
    iid = uuid.uuid4().hex[:12]
    sessions[iid] = {
        "subject": req.subject,
        "persona": persona,
        "voice_host": req.voice_host or config.DEFAULT_HOST_VOICE,
        "voice_guest": req.voice_guest or config.DEFAULT_GUEST_VOICE,
    }
    return protocol.CreateInterviewResponse(id=iid, persona=persona)


@app.websocket("/api/interviews/{iid}/stream")
async def stream(ws: WebSocket, iid: str):
    await ws.accept()
    sess = sessions.get(iid)
    if not sess:
        await ws.send_text(json.dumps(protocol.ev_error("unknown interview id")))
        await ws.close()
        return

    async def send(msg: dict | bytes):
        if isinstance(msg, (bytes, bytearray)):
            await ws.send_bytes(bytes(msg))
        else:
            await ws.send_text(json.dumps(msg))

    orch = orchestrator.Orchestrator(sess["subject"], sess["persona"],
                                     sess["voice_host"], sess["voice_guest"],
                                     send, deps=deps)
    run_task: asyncio.Task | None = None
    recv_task = asyncio.create_task(ws.receive_text())
    try:
        while True:
            wait_on = {recv_task} | ({run_task} if run_task else set())
            done, _ = await asyncio.wait(wait_on, return_when=asyncio.FIRST_COMPLETED)
            if run_task and run_task in done:
                break
            try:
                msg = protocol.ClientMessage.model_validate_json(recv_task.result())
            except Exception:
                await send(protocol.ev_error("bad message"))
                recv_task = asyncio.create_task(ws.receive_text())
                continue
            recv_task = asyncio.create_task(ws.receive_text())
            if msg.type == "start" and run_task is None:
                run_task = asyncio.create_task(orch.run())
            elif msg.type == "pause":
                orch.pause()
                await send(protocol.ev_status("paused"))
            elif msg.type == "resume":
                orch.resume()
                await send(protocol.ev_status("running"))
            elif msg.type == "skip":
                orch.skip()
            elif msg.type == "stop":
                orch.stop()
    except WebSocketDisconnect:
        pass
    finally:
        recv_task.cancel()
        if run_task and not run_task.done():
            run_task.cancel()
        sessions.pop(iid, None)
```

- [ ] **Step 4: Run tests**

Run: `cd backend && .venv/bin/python -m pytest tests/test_api.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/main.py backend/tests/test_api.py && git commit -m "backend: REST endpoints (voices, create interview, ws skeleton)"
```

---

### Task 8: WebSocket end-to-end protocol test

**Files:**
- Test: `backend/tests/test_ws.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest
from fastapi.testclient import TestClient

from app import main, orchestrator


@pytest.fixture
def session_id(client_deps):
    main.sessions["abc"] = {"subject": "rust", "persona": client_deps,
                            "voice_host": "Preston", "voice_guest": "Maeve"}
    return "abc"


@pytest.fixture
def client_deps(monkeypatch):
    from app.protocol import Persona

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
            ev = __import__("json").loads(msg["text"])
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
                ev = __import__("json").loads(msg["text"])
                events.append(ev)
                if ev["type"] == "status" and ev["state"] in ("stopped", "done"):
                    break
    assert events[-1]["state"] == "stopped"


def test_ws_unknown_id():
    client = TestClient(main.app)
    with client.websocket_connect("/api/interviews/nope/stream") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
```

- [ ] **Step 2: Run test**

Run: `cd backend && .venv/bin/python -m pytest tests/test_ws.py -v`
Expected: pass if Task 7's WS code is correct; debug if not (this test is the real wiring check — fix `main.py` until green).

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_ws.py && git commit -m "backend: ws protocol e2e test"
```

---

### Task 9: Frontend scaffold

**Files:**
- Create: `frontend/` via Vite

- [ ] **Step 1: Scaffold**

```bash
cd /Users/copetti/works/ai/ai-interview && npm create vite@latest frontend -- --template react-ts && cd frontend && npm install && npm install -D vitest
```

- [ ] **Step 2: Configure proxy + vitest in `frontend/vite.config.ts`**

```ts
/// <reference types="vitest" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': { target: 'http://localhost:8800', ws: true } },
  },
  test: { environment: 'node' },
})
```

- [ ] **Step 3: Verify scaffold**

```bash
cd frontend && npx vitest run && npm run build
```

Expected: no tests found (ok), build succeeds.

- [ ] **Step 4: Commit**

```bash
git add frontend && git commit -m "frontend: vite react-ts scaffold"
```

---

### Task 10: Frontend types + transcript reducer

**Files:**
- Create: `frontend/src/types.ts`
- Create: `frontend/src/state/interview.ts`
- Test: `frontend/src/state/interview.test.ts`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, it, expect } from 'vitest'
import { reducer, initialState } from './interview'

describe('interview reducer', () => {
  it('appends a message on turn_start and streams text', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'interviewer', label: 'Host', phase: 'intro', round: 0 })
    expect(s.messages).toHaveLength(1)
    expect(s.messages[0].text).toBe('')
    s = reducer(s, { type: 'text_delta', turn_id: 1, text: 'Hello ' })
    s = reducer(s, { type: 'text_delta', turn_id: 1, text: 'world' })
    expect(s.messages[0].text).toBe('Hello world')
  })

  it('keeps message order and marks audio errors', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'interviewer', label: 'Host', phase: 'intro', round: 0 })
    s = reducer(s, { type: 'turn_start', turn_id: 2, speaker: 'guest', label: 'Ada', phase: 'answer', round: 1 })
    s = reducer(s, { type: 'audio_error', turn_id: 2, message: 'x' })
    expect(s.messages[1].audioError).toBe(true)
    expect(s.messages[0].turnId).toBe(1)
  })

  it('tracks status and phase', () => {
    let s = reducer(initialState, { type: 'status', state: 'running' })
    expect(s.status).toBe('running')
    s = reducer(s, { type: 'phase', phase: 'question', round: 2 })
    expect(s.phase).toBe('question')
    expect(s.round).toBe(2)
  })

  it('sets error status on error events', () => {
    const s = reducer(initialState, { type: 'error', message: 'boom' })
    expect(s.status).toBe('error')
    expect(s.error).toBe('boom')
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npx vitest run src/state/interview.test.ts`
Expected: FAIL — module not found

- [ ] **Step 3: Implement types.ts**

```ts
export type Speaker = 'interviewer' | 'guest'
export type Phase = 'intro' | 'question' | 'answer' | 'followup' | 'followup_answer' | 'closing'
export type Status = 'idle' | 'connecting' | 'running' | 'paused' | 'done' | 'stopped' | 'error'

export interface Persona { name: string; role: string; bio: string }

export interface ChatMessage {
  turnId: number
  speaker: Speaker
  label: string
  phase: Phase
  round: number
  text: string
  audioError?: boolean
}

export type ServerEvent =
  | { type: 'turn_start'; turn_id: number; speaker: Speaker; label: string; phase: Phase; round: number }
  | { type: 'text_delta'; turn_id: number; text: string }
  | { type: 'turn_end'; turn_id: number }
  | { type: 'audio_start'; turn_id: number; sample_rate: number; format: string; channels: number }
  | { type: 'audio_end'; turn_id: number }
  | { type: 'audio_error'; turn_id: number; message: string }
  | { type: 'phase'; phase: Phase; round: number }
  | { type: 'status'; state: Status }
  | { type: 'error'; message: string }

export interface CreateInterviewResponse { id: string; persona: Persona }
```

- [ ] **Step 4: Implement state/interview.ts**

```ts
import type { ChatMessage, Phase, ServerEvent, Status } from '../types'

export interface InterviewState {
  status: Status
  phase: Phase | null
  round: number
  messages: ChatMessage[]
  speakingTurn: number | null
  error: string | null
}

export const initialState: InterviewState = {
  status: 'idle', phase: null, round: 0, messages: [], speakingTurn: null, error: null,
}

export function reducer(state: InterviewState, ev: ServerEvent): InterviewState {
  switch (ev.type) {
    case 'turn_start':
      return { ...state, messages: [...state.messages, {
        turnId: ev.turn_id, speaker: ev.speaker, label: ev.label,
        phase: ev.phase, round: ev.round, text: '' }] }
    case 'text_delta':
      return { ...state, messages: state.messages.map(m =>
        m.turnId === ev.turn_id ? { ...m, text: m.text + ev.text } : m) }
    case 'audio_error':
      return { ...state, messages: state.messages.map(m =>
        m.turnId === ev.turn_id ? { ...m, audioError: true } : m) }
    case 'phase':
      return { ...state, phase: ev.phase, round: ev.round }
    case 'status':
      return { ...state, status: ev.state }
    case 'error':
      return { ...state, status: 'error', error: ev.message }
    default:
      return state
  }
}
```

- [ ] **Step 5: Run tests**

Run: `cd frontend && npx vitest run src/state/interview.test.ts`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add frontend/src/types.ts frontend/src/state && git commit -m "frontend: types + transcript reducer"
```

---

### Task 11: PCM helpers + turn ordering

**Files:**
- Create: `frontend/src/audio/pcm.ts`
- Create: `frontend/src/audio/turnBuffer.ts`
- Test: `frontend/src/audio/audio.test.ts`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, it, expect } from 'vitest'
import { s16ToF32 } from './pcm'
import { TurnBuffer } from './turnBuffer'

describe('s16ToF32', () => {
  it('converts little-endian s16 to float', () => {
    const buf = new ArrayBuffer(4)
    const v = new DataView(buf)
    v.setInt16(0, 0, true); v.setInt16(2, 16384, true)
    const out = s16ToF32(buf)
    expect(out[0]).toBe(0)
    expect(out[1]).toBeCloseTo(0.5)
  })
})

describe('TurnBuffer', () => {
  it('serves turns in order and respects close()', () => {
    const tb = new TurnBuffer()
    tb.push(1, new Float32Array([1])); tb.close(1)
    tb.push(2, new Float32Array([2])); tb.close(2)
    tb.push(3, new Float32Array([3]))
    expect(tb.active()).toBe(1)
    tb.drainTurn(1)
    expect(tb.active()).toBe(2)
    tb.drainTurn(2)
    expect(tb.active()).toBe(3)
    tb.drainTurn(3)
    expect(tb.active()).toBe(3)  // still active: not closed yet
    tb.close(3)
    tb.drainTurn(3)
    expect(tb.active()).toBe(null)
  })

  it('skips a turn', () => {
    const tb = new TurnBuffer()
    tb.push(1, new Float32Array([1])); tb.close(1)
    tb.push(2, new Float32Array([2])); tb.close(2)
    tb.skip(1)
    expect(tb.active()).toBe(2)
  })

  it('reports pending chunks via hasChunks', () => {
    const tb = new TurnBuffer()
    tb.push(1, new Float32Array([1]))
    expect(tb.hasChunks(1)).toBe(true)
    tb.take(1)
    expect(tb.hasChunks(1)).toBe(false)
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npx vitest run src/audio/audio.test.ts`
Expected: FAIL — module not found

- [ ] **Step 3: Implement pcm.ts**

```ts
export function s16ToF32(buf: ArrayBuffer): Float32Array {
  const view = new DataView(buf)
  const out = new Float32Array(buf.byteLength / 2)
  for (let i = 0; i < out.length; i++) out[i] = view.getInt16(i * 2, true) / 32768
  return out
}
```

- [ ] **Step 4: Implement turnBuffer.ts**

```ts
export class TurnBuffer {
  private order: number[] = []
  private chunks = new Map<number, Float32Array[]>()
  private closed = new Set<number>()
  private drained = new Set<number>()

  push(turnId: number, chunk: Float32Array) {
    this.track(turnId)
    this.chunks.get(turnId)!.push(chunk)
  }

  close(turnId: number) {
    this.track(turnId)
    this.closed.add(turnId)
  }

  skip(turnId: number) {
    this.chunks.set(turnId, [])
    this.closed.add(turnId)
    this.drained.add(turnId)
  }

  active(): number | null {
    return this.order.find(id => !this.drained.has(id)) ?? null
  }

  take(turnId: number): Float32Array | null {
    return this.chunks.get(turnId)?.shift() ?? null
  }

  isClosed(turnId: number): boolean {
    return this.closed.has(turnId)
  }

  hasChunks(turnId: number): boolean {
    return (this.chunks.get(turnId)?.length ?? 0) > 0
  }

  drainTurn(turnId: number) {
    this.drained.add(turnId)
  }

  private track(turnId: number) {
    if (!this.chunks.has(turnId)) {
      this.chunks.set(turnId, [])
      this.order.push(turnId)
    }
  }
}
```

- [ ] **Step 5: Run tests**

Run: `cd frontend && npx vitest run src/audio/audio.test.ts`
Expected: 3 passed

- [ ] **Step 6: Commit**

```bash
git add frontend/src/audio && git commit -m "frontend: pcm conversion + turn ordering"
```

---

### Task 12: PcmPlayer (Web Audio scheduling)

**Files:**
- Create: `frontend/src/audio/player.ts`

- [ ] **Step 1: Implement player.ts**

```ts
import { s16ToF32 } from './pcm'
import { TurnBuffer } from './turnBuffer'

const SAMPLE_RATE = 24000

export class PcmPlayer {
  private ctx = new AudioContext()
  private buffer = new TurnBuffer()
  private live: AudioBufferSourceNode[] = []
  private nextStart = 0
  private scheduled = new Set<number>()
  onActiveTurn?: (turnId: number | null) => void

  beginTurn(turnId: number) {
    this.buffer.push(turnId, new Float32Array(0))  // registers turn order
    this.scheduled.delete(turnId)
    this.pump()
  }

  push(turnId: number, pcm: ArrayBuffer) {
    this.buffer.push(turnId, s16ToF32(pcm))
    this.pump()
  }

  endTurn(turnId: number) {
    this.buffer.close(turnId)
    this.checkFinished(turnId)
  }

  pause() { void this.ctx.suspend() }
  resume() { void this.ctx.resume() }

  skipCurrent() {
    const id = this.buffer.active()
    if (id === null) return
    this.live = this.live.filter(src => {
      if (this.sourceTurn.get(src) === id) { src.onended = null; try { src.stop() } catch { /* already ended */ } ; return false }
      return true
    })
    this.buffer.skip(id)
    this.scheduled.delete(id)
    this.onActiveTurn?.(this.buffer.active())
  }

  stopAll() {
    this.live.forEach(src => { src.onended = null; try { src.stop() } catch { /* ended */ } })
    this.live = []
    void this.ctx.suspend()
    this.onActiveTurn?.(null)
  }

  private sourceTurn = new WeakMap<AudioBufferSourceNode, number>()

  private pump() {
    const id = this.buffer.active()
    if (id === null) { this.onActiveTurn?.(null); return }
    let chunk: Float32Array | null
    while ((chunk = this.buffer.take(id)) !== null) {
      if (chunk.length === 0) continue
      const buf = this.ctx.createBuffer(1, chunk.length, SAMPLE_RATE)
      buf.copyToChannel(chunk, 0)
      const src = this.ctx.createBufferSource()
      src.buffer = buf
      src.connect(this.ctx.destination)
      const start = Math.max(this.ctx.currentTime + 0.03, this.nextStart)
      src.start(start)
      this.nextStart = start + buf.duration
      this.sourceTurn.set(src, id)
      this.live.push(src)
      this.scheduled.add(id)
      src.onended = () => {
        this.live = this.live.filter(s => s !== src)
        this.checkFinished(id)
      }
    }
    this.onActiveTurn?.(id)
    if (this.buffer.isClosed(id)) this.checkFinished(id)
  }

  private checkFinished(turnId: number) {
    if (!this.buffer.isClosed(turnId)) return
    if (this.buffer.active() !== turnId) return
    const playing = this.live.some(s => this.sourceTurn.get(s) === turnId)
    if (!playing && !this.buffer.hasChunks(turnId)) {
      this.buffer.drainTurn(turnId)
      this.pump()
    }
  }
}
```

Note: `beginTurn` registers the turn in order via a zero-length push (skipped in `pump`). `checkFinished` advances to the next turn only when the closed turn's scheduled audio has fully ended — keeps turns gapless in order.

- [ ] **Step 2: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean (fix any TS errors)

- [ ] **Step 3: Commit**

```bash
git add frontend/src/audio/player.ts && git commit -m "frontend: web audio pcm scheduler"
```

---

### Task 13: WebSocket client

**Files:**
- Create: `frontend/src/api/ws.ts`
- Create: `frontend/src/api/rest.ts`

- [ ] **Step 1: Implement rest.ts**

```ts
import type { CreateInterviewResponse } from '../types'

export async function fetchVoices(): Promise<string[]> {
  const r = await fetch('/api/voices')
  return (await r.json()).voices as string[]
}

export async function createInterview(body: {
  subject: string; guest_hint?: string; voice_host?: string; voice_guest?: string
}): Promise<CreateInterviewResponse> {
  const r = await fetch('/api/interviews', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`)
  return r.json()
}
```

- [ ] **Step 2: Implement ws.ts**

```ts
import type { ServerEvent } from '../types'

export class InterviewSocket {
  private ws: WebSocket
  private audioTurn: number | null = null
  onEvent?: (ev: ServerEvent) => void
  onAudio?: (turnId: number, chunk: ArrayBuffer) => void
  onClose?: () => void

  constructor(interviewId: string) {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    this.ws = new WebSocket(`${proto}://${location.host}/api/interviews/${interviewId}/stream`)
    this.ws.binaryType = 'arraybuffer'
    this.ws.onmessage = (e) => {
      if (typeof e.data === 'string') {
        const ev = JSON.parse(e.data) as ServerEvent
        if (ev.type === 'audio_start') this.audioTurn = ev.turn_id
        if (ev.type === 'audio_end') this.audioTurn = null
        this.onEvent?.(ev)
      } else if (this.audioTurn !== null) {
        this.onAudio?.(this.audioTurn, e.data as ArrayBuffer)
      }
    }
    this.ws.onclose = () => this.onClose?.()
  }

  private send(type: string) { this.ws.send(JSON.stringify({ type })) }
  start() { this.send('start') }
  pause() { this.send('pause') }
  resume() { this.send('resume') }
  skip() { this.send('skip') }
  stop() { this.send('stop') }
  close() { this.ws.close() }
}
```

- [ ] **Step 3: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean

- [ ] **Step 4: Commit**

```bash
git add frontend/src/api && git commit -m "frontend: rest + websocket client"
```

---

### Task 14: UI components

**Files:**
- Create: `frontend/src/components/SetupForm.tsx`
- Create: `frontend/src/components/SpeakerCard.tsx`
- Create: `frontend/src/components/Transcript.tsx`
- Create: `frontend/src/components/Controls.tsx`
- Create: `frontend/src/App.css` (replace scaffold css)
- Modify: `frontend/src/index.css` (keep minimal) and `frontend/src/App.tsx` (Task 15)

- [ ] **Step 1: SetupForm.tsx**

```tsx
import { useEffect, useState } from 'react'
import { createInterview, fetchVoices } from '../api/rest'
import type { Persona } from '../types'

interface Props {
  onCreated: (id: string, persona: Persona, subject: string,
              voices: { host: string; guest: string }) => void
  onError: (msg: string) => void
}

export function SetupForm({ onCreated, onError }: Props) {
  const [subject, setSubject] = useState('')
  const [hint, setHint] = useState('')
  const [voices, setVoices] = useState<string[]>([])
  const [hostVoice, setHostVoice] = useState('Preston')
  const [guestVoice, setGuestVoice] = useState('Maeve')
  const [busy, setBusy] = useState(false)

  useEffect(() => { fetchVoices().then(setVoices).catch(() => setVoices([])) }, [])

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!subject.trim()) return
    setBusy(true)
    try {
      const { id, persona } = await createInterview({
        subject: subject.trim(),
        guest_hint: hint.trim() || undefined,
        voice_host: hostVoice, voice_guest: guestVoice,
      })
      onCreated(id, persona, subject.trim(), { host: hostVoice, guest: guestVoice })
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="setup" onSubmit={submit}>
      <h1>AI Interview</h1>
      <label>Interview subject
        <input value={subject} onChange={e => setSubject(e.target.value)}
               placeholder="e.g. Rust vs Go, the future of local LLMs" required />
      </label>
      <label>Guest hint <span className="dim">(optional)</span>
        <input value={hint} onChange={e => setHint(e.target.value)}
               placeholder="e.g. a skeptical climate scientist" />
      </label>
      <div className="voices">
        <label>Host voice
          <select value={hostVoice} onChange={e => setHostVoice(e.target.value)}>
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <label>Guest voice
          <select value={guestVoice} onChange={e => setGuestVoice(e.target.value)}>
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
      </div>
      <button type="submit" disabled={busy || !subject.trim()}>
        {busy ? 'Casting guest…' : 'Prepare interview'}
      </button>
    </form>
  )
}
```

- [ ] **Step 2: SpeakerCard.tsx**

```tsx
interface Props {
  icon: string
  name: string
  role: string
  voice: string
  speaking: boolean
}

export function SpeakerCard({ icon, name, role, voice, speaking }: Props) {
  return (
    <div className={`speaker ${speaking ? 'speaking' : ''}`}>
      <div className="speaker-icon">{icon}</div>
      <div>
        <div className="speaker-name">{name}</div>
        <div className="speaker-role">{role}</div>
        <div className="speaker-voice">voice: {voice}</div>
      </div>
      {speaking && <div className="speaking-dot">● speaking</div>}
    </div>
  )
}
```

- [ ] **Step 3: Transcript.tsx**

```tsx
import { useEffect, useRef } from 'react'
import type { ChatMessage } from '../types'

export function Transcript({ messages, speakingTurn }: { messages: ChatMessage[]; speakingTurn: number | null }) {
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  return (
    <div className="transcript">
      {messages.map(m => (
        <div key={m.turnId} className={`bubble ${m.speaker} ${m.turnId === speakingTurn ? 'live' : ''}`}>
          <div className="bubble-label">{m.label}</div>
          <div className="bubble-text">{m.text}{m.text === '' && <span className="caret">▌</span>}</div>
          {m.audioError && <div className="audio-error">audio unavailable</div>}
        </div>
      ))}
      <div ref={endRef} />
    </div>
  )
}
```

- [ ] **Step 4: Controls.tsx**

```tsx
import type { Status } from '../types'

interface Props {
  status: Status
  onPause: () => void
  onResume: () => void
  onSkip: () => void
  onStop: () => void
  onReset: () => void
}

export function Controls({ status, onPause, onResume, onSkip, onStop, onReset }: Props) {
  const running = status === 'running'
  const paused = status === 'paused'
  const over = status === 'done' || status === 'stopped' || status === 'error'
  return (
    <div className="controls">
      {running && <button onClick={onPause}>⏸ Pause</button>}
      {paused && <button onClick={onResume}>▶ Resume</button>}
      {(running || paused) && <button onClick={onSkip}>⏭ Skip turn</button>}
      {(running || paused) && <button onClick={onStop} className="danger">⏹ Stop</button>}
      {over && <button onClick={onReset}>↺ New interview</button>}
    </div>
  )
}
```

- [ ] **Step 5: App.css** (replace scaffold content)

```css
:root { color-scheme: dark; font-family: system-ui, sans-serif; }
body { margin: 0; background: #0f1115; color: #e8eaf0; }
#root { max-width: 860px; margin: 0 auto; padding: 16px; }

.setup { display: flex; flex-direction: column; gap: 14px; margin-top: 12vh; }
.setup h1 { margin: 0 0 8px; }
.setup label { display: flex; flex-direction: column; gap: 6px; font-size: 14px; }
.setup input, .setup select { padding: 10px; border-radius: 8px; border: 1px solid #333; background: #171a21; color: inherit; font-size: 15px; }
.setup .voices { display: flex; gap: 12px; }
.setup .voices label { flex: 1; }
.setup button { padding: 12px; border-radius: 8px; border: 0; background: #4f7cff; color: white; font-size: 15px; cursor: pointer; }
.setup button:disabled { opacity: .5; cursor: default; }
.dim { color: #8a90a0; font-size: 12px; }

.topbar { display: flex; align-items: center; justify-content: space-between; padding: 8px 0 16px; }
.topbar .subject { font-weight: 600; }

.speakers { display: flex; gap: 12px; margin-bottom: 14px; }
.speaker { flex: 1; display: flex; gap: 12px; align-items: center; padding: 14px; border-radius: 12px; background: #171a21; border: 1px solid #262b36; }
.speaker.speaking { border-color: #4f7cff; }
.speaker-icon { font-size: 28px; }
.speaker-name { font-weight: 700; }
.speaker-role, .speaker-voice { font-size: 12px; color: #8a90a0; }
.speaking-dot { margin-left: auto; color: #4f7cff; font-size: 12px; animation: pulse 1s infinite; }
@keyframes pulse { 50% { opacity: .4 } }

.transcript { display: flex; flex-direction: column; gap: 10px; max-height: 55vh; overflow-y: auto; padding-bottom: 10px; }
.bubble { max-width: 78%; padding: 10px 14px; border-radius: 14px; background: #1d2129; }
.bubble.guest { align-self: flex-end; background: #22314f; }
.bubble.interviewer { align-self: flex-start; }
.bubble.live { outline: 1px solid #4f7cff; }
.bubble-label { font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: #8a90a0; margin-bottom: 4px; }
.bubble-text { white-space: pre-wrap; line-height: 1.45; }
.caret { animation: pulse .8s infinite; }
.audio-error { font-size: 11px; color: #e0a34a; margin-top: 4px; }

.controls { display: flex; gap: 10px; justify-content: center; padding: 14px 0; }
.controls button { padding: 9px 16px; border-radius: 8px; border: 1px solid #333; background: #171a21; color: inherit; cursor: pointer; }
.controls button.danger { border-color: #a33; color: #f08888; }
.error-banner { background: #3a1520; border: 1px solid #a33; padding: 10px 14px; border-radius: 8px; margin-bottom: 12px; }
```

- [ ] **Step 6: Typecheck + commit**

Run: `cd frontend && npx tsc --noEmit` — expected clean (App.tsx still scaffold; it may reference removed css — check and commit only component files if tsc fails on App; Task 15 rewrites App.tsx anyway — if it fails, temporarily fix App.tsx to `export default function App(){return null}` and commit).

```bash
git add frontend/src/components frontend/src/App.css && git commit -m "frontend: UI components + styles"
```

---

### Task 15: App wiring

**Files:**
- Modify: `frontend/src/App.tsx` (full rewrite)
- Modify: `frontend/src/index.css` → reduce to `body { margin: 0 }`; ensure no conflicting scaffold styles remain (the scaffold `App.tsx` is replaced below; delete `src/assets` imports it used).
- Modify: `frontend/src/App.css` (append `.start-btn` rule)

- [ ] **Step 1: Rewrite App.tsx**

```tsx
import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { InterviewSocket } from './api/ws'
import { PcmPlayer } from './audio/player'
import { Controls } from './components/Controls'
import { SetupForm } from './components/SetupForm'
import { SpeakerCard } from './components/SpeakerCard'
import { Transcript } from './components/Transcript'
import { initialState, reducer } from './state/interview'
import type { Persona } from './types'
import './App.css'

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState)
  const [interviewId, setInterviewId] = useState<string | null>(null)
  const [persona, setPersona] = useState<Persona | null>(null)
  const [subject, setSubject] = useState('')
  const [setupError, setSetupError] = useState<string | null>(null)
  const [started, setStarted] = useState(false)
  const [speakingTurn, setSpeakingTurn] = useState<number | null>(null)
  const [voiceNames, setVoiceNames] = useState({ host: 'Preston', guest: 'Maeve' })
  const sockRef = useRef<InterviewSocket | null>(null)
  const playerRef = useRef<PcmPlayer | null>(null)

  const onCreated = useCallback((id: string, p: Persona, subj: string,
                                 v: { host: string; guest: string }) => {
    setInterviewId(id); setPersona(p); setSubject(subj)
    setVoiceNames(v); setSetupError(null)
  }, [])

  function start() {
    if (!interviewId) return
    const sock = new InterviewSocket(interviewId)
    const player = new PcmPlayer()
    player.onActiveTurn = setSpeakingTurn
    sock.onEvent = ev => {
      dispatch(ev)
      if (ev.type === 'audio_start') player.beginTurn(ev.turn_id)
      if (ev.type === 'audio_end') player.endTurn(ev.turn_id)
      if (ev.type === 'status' && (ev.state === 'done' || ev.state === 'stopped')) player.stopAll()
    }
    sock.onAudio = (tid, chunk) => player.push(tid, chunk)
    sockRef.current = sock
    playerRef.current = player
    setStarted(true)
    sock.start()
  }

  useEffect(() => () => { sockRef.current?.close(); playerRef.current?.stopAll() }, [])

  function reset() {
    sockRef.current?.close(); playerRef.current?.stopAll()
    sockRef.current = null; playerRef.current = null
    setInterviewId(null); setPersona(null); setStarted(false); setSpeakingTurn(null)
    dispatch({ type: 'status', state: 'idle' })
  }

  if (!interviewId || !persona) {
    return (
      <>
        {setupError && <div className="error-banner">{setupError}</div>}
        <SetupForm onCreated={onCreated} onError={setSetupError} />
      </>
    )
  }

  const speakingMsg = state.messages.find(m => m.turnId === speakingTurn)

  return (
    <>
      <div className="topbar">
        <span className="subject">AI Interview · {subject}</span>
        <Controls
          status={state.status}
          onPause={() => { sockRef.current?.pause(); playerRef.current?.pause() }}
          onResume={() => { sockRef.current?.resume(); playerRef.current?.resume() }}
          onSkip={() => { sockRef.current?.skip(); playerRef.current?.skipCurrent() }}
          onStop={() => { sockRef.current?.stop(); playerRef.current?.stopAll() }}
          onReset={reset}
        />
      </div>
      <div className="speakers">
        <SpeakerCard icon="🎙" name="Host" role="Interviewer" voice={voiceNames.host}
          speaking={speakingMsg?.speaker === 'interviewer'} />
        <SpeakerCard icon="👤" name={persona.name} role={persona.role} voice={voiceNames.guest}
          speaking={speakingMsg?.speaker === 'guest'} />
      </div>
      <Transcript messages={state.messages} speakingTurn={speakingTurn} />
      {!started && <button className="start-btn" onClick={start}>▶ Start interview</button>}
    </>
  )
}
```

- [ ] **Step 2: Append `.start-btn` to App.css**

```css
.start-btn { display: block; margin: 24px auto; padding: 12px 28px; border-radius: 10px; border: 0; background: #4f7cff; color: white; font-size: 16px; cursor: pointer; }
```

- [ ] **Step 3: Build**

Run: `cd frontend && npm run build && npx tsc --noEmit`
Expected: clean build.

- [ ] **Step 2: Build**

Run: `cd frontend && npm run build && npx tsc --noEmit`
Expected: clean build.

- [ ] **Step 3: Commit**

```bash
git add frontend/src && git commit -m "frontend: app wiring"
```

---

### Task 16: README + manual E2E verification

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write README.md**

````markdown
# AI Interview Simulation

A local AI podcast: two Ollama-backed agents (host + guest) run a 3-question interview
on a subject you choose. Every turn is voiced by the `phonon` TTS model and streamed
to the browser while still being generated.

## Requirements

- Ollama running (`ollama serve`) with models: `gemma4:e2b`, `phonon`
- Python 3.12+ (`backend/.venv`)
- Node 18+

## Run

```bash
# terminal 1
ollama serve

# terminal 2
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8800

# terminal 3
cd frontend && npm install && npm run dev   # http://localhost:5173
```

## Use

1. Enter a subject (and optionally a guest hint / voices) → **Prepare interview**
2. Review the generated guest persona → **Start interview**
3. Listen. Controls: pause, resume, skip turn, stop.

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests/ -v
cd frontend && npx vitest run
```

Env vars: `OLLAMA_BASE_URL`, `CHAT_MODEL`, `TTS_MODEL`, `HOST_VOICE`, `GUEST_VOICE`.
````

- [ ] **Step 2: Manual E2E**

```bash
cd backend && .venv/bin/uvicorn app.main:app --port 8800 &
cd frontend && npm run dev &
```

Then: open http://localhost:5173, enter subject "Rust vs Go", start, verify: intro plays audibly, transcript streams, 3 Q&A rounds, closing, controls work. Note anything broken and fix.

- [ ] **Step 3: Commit**

```bash
git add README.md && git commit -m "docs: readme with run instructions"
```

---

## Self-review notes

- Spec coverage: setup form ✓(T14/15), persona gen + hint ✓(T5/T7), voices endpoint ✓(T7), orchestrator 3-round dynamic follow-up ✓(T6), WS protocol ✓(T2/T7/T8), TTS header strip ✓(T4), PCM playback ✓(T11/T12), controls ✓(T6/T14), error paths ✓(T6/T7), tests ✓, README ✓.
- Signature consistency: `onCreated(id, persona, subject, {host, guest})` used in Task 14/15; `Orchestrator(subject, persona, voice_host, voice_guest, send, deps)`; `Deps{chat_stream, decide, speech}`; `speech(text, voice)`; `chat_text(messages, json_mode=)`.
