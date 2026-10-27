import asyncio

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


@pytest.mark.asyncio
async def test_pause_blocks_until_resume():
    rec = Recorder()
    deps = make_deps(["i", "q1", "a1", "q2", "a2", "q3", "a3", "bye"], ["NEXT"] * 3)
    orch = make_orch(rec, deps)
    orch.pause()
    task = asyncio.create_task(orch.run())
    await asyncio.sleep(0.05)
    assert [e["type"] for e in rec.events] == ["status"]
    orch.resume()
    await task
    assert rec.events[-1] == {"type": "status", "state": "done"}


@pytest.mark.asyncio
async def test_skip_during_audio_advances():
    rec = Recorder()
    texts = iter(["i", "q1", "a1", "q2", "a2", "q3", "a3", "bye"])

    async def chat_stream(messages):
        yield next(texts, "...")

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        for _ in range(10):
            yield b"\x00" * 8

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    orig_send = orch._send
    skipped = {"done": False}

    async def send_and_skip(msg):
        await orig_send(msg)
        if isinstance(msg, bytes) and not skipped["done"]:
            skipped["done"] = True
            orch.skip()

    orch._send = send_and_skip
    await orch.run()
    # turn 1 audio truncated (10 chunks available, fewer forwarded), interview still completes
    assert len(rec.binary) < 80
    assert rec.events[-1] == {"type": "status", "state": "done"}
    assert "audio_end" in types(rec.events)


@pytest.mark.asyncio
async def test_chat_failure_uses_filler():
    rec = Recorder()

    async def chat_stream(messages):
        raise RuntimeError("ollama down")
        yield

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        yield b"\x00" * 4

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    await orch.run()
    assert rec.events[-1] == {"type": "status", "state": "done"}
    assert all(h["text"] == "Let's move on." for h in orch.history)
