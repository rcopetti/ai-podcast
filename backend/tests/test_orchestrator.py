import asyncio

import pytest
from app import orchestrator, protocol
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
async def test_skip_mismatched_turn_is_noop():
    # user hears turn N while server is mid turn N+1: skipping the audible
    # turn must NOT cancel the in-flight generation
    rec = Recorder()

    async def chat_stream(messages):
        yield "text"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        for _ in range(4):
            yield b"\x00" * 8

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    orig_send = orch._send
    skipped = {"done": False}

    async def send_and_skip(msg):
        await orig_send(msg)
        if isinstance(msg, bytes) and not skipped["done"]:
            skipped["done"] = True
            assert orch._active_turn == 1
            orch.skip(999)  # stale turn id — must not cancel turn 1

    orch._send = send_and_skip
    await orch.run()
    # all 8 turns x 4 chunks forwarded despite the skip attempt
    assert len(rec.binary) == 32
    assert types(rec.events).count("audio_end") == 8
    assert rec.events[-1] == {"type": "status", "state": "done"}


@pytest.mark.asyncio
async def test_skip_between_turns_is_noop():
    rec = Recorder()
    deps = make_deps(["i", "q1", "a1", "q2", "a2", "q3", "a3", "bye"], ["NEXT"] * 3)
    orch = make_orch(rec, deps)
    assert orch._active_turn is None
    orch.skip()    # legacy no-arg skip with no turn in flight
    orch.skip(3)   # stale turn id
    assert orch._skip is False
    await orch.run()
    assert len([e for e in rec.events if e["type"] == "turn_start"]) == 8
    assert rec.events[-1] == {"type": "status", "state": "done"}


@pytest.mark.asyncio
async def test_skip_while_paused_stays_paused():
    rec = Recorder()
    deps = make_deps(["i", "q1", "a1", "q2", "a2", "q3", "a3", "bye"], ["NEXT"] * 3)
    orch = make_orch(rec, deps)
    orch.pause()
    task = asyncio.create_task(orch.run())
    await asyncio.sleep(0.05)
    orch.skip()
    await asyncio.sleep(0.05)
    # still parked at the first checkpoint — skip must not release it
    assert [e["type"] for e in rec.events] == ["status"]
    assert orch._skip is False
    orch.resume()
    await task
    assert rec.events[-1] == {"type": "status", "state": "done"}


@pytest.mark.asyncio
async def test_stale_skip_suppresses_next_turn():
    rec = Recorder()
    calls = {"n": 0}

    async def chat_stream(messages):
        calls["n"] += 1
        yield "text"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        yield b"\x00" * 4

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    orig_send = orch._send
    injected = {"done": False}

    async def send_and_stale_skip(msg):
        await orig_send(msg)
        # a _skip flag left over between turns (no turn in flight)
        if isinstance(msg, dict) and msg.get("type") == "status" and not injected["done"]:
            injected["done"] = True
            orch._skip = True

    orch._send = send_and_stale_skip
    await orch.run()
    # the stale flag is consumed before the intro turn: no phase/turn_start,
    # no LLM call for it; the remaining 7 turns run normally
    assert ("intro", 0) not in phases(rec.events)
    assert len([e for e in rec.events if e["type"] == "turn_start"]) == 7
    assert calls["n"] == 7
    assert rec.events[-1] == {"type": "status", "state": "done"}


@pytest.mark.asyncio
async def test_chat_failure_uses_filler():
    rec = Recorder()
    calls = {"n": 0}

    async def chat_stream(messages):
        calls["n"] += 1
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
    assert calls["n"] == 16  # retried once per turn (8 turns x 2 attempts)


@pytest.mark.asyncio
async def test_chat_retry_once_recovers():
    rec = Recorder()
    calls = {"n": 0}

    async def chat_stream(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("ollama hiccup")
            yield
        yield "ok"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        yield b"\x00" * 4

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    await orch.run()
    assert rec.events[-1] == {"type": "status", "state": "done"}
    assert orch.history[0] == {"speaker": "interviewer", "text": "ok"}
    assert calls["n"] == 9  # 8 turns + 1 retry


@pytest.mark.asyncio
async def test_custom_question_count():
    rec = Recorder()
    deps = make_deps(["i", "q1", "a1", "bye"], [])
    orch = orchestrator.Orchestrator(
        subject="rust", persona=P, voice_host="Preston", voice_guest="Maeve",
        send=rec, deps=deps, questions=1)
    await orch.run()
    assert phases(rec.events) == [
        ("intro", 0), ("question", 1), ("answer", 1), ("closing", 0)]
    assert len([e for e in rec.events if e["type"] == "turn_start"]) == 4


@pytest.mark.asyncio
async def test_revoice_streams_audio_per_turn_with_speaker_voices():
    rec = Recorder()
    voices_seen = []

    async def chat_stream(messages):
        yield "unused"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        voices_seen.append(voice)
        yield b"\x01\x00" * 4

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    turns = [
        protocol.RevoiceTurn(turn_id=1, speaker="interviewer", text="intro"),
        protocol.RevoiceTurn(turn_id=2, speaker="guest", text="answer"),
        protocol.RevoiceTurn(turn_id=3, speaker="interviewer", text="closing"),
    ]
    await orch.revoice(turns, "NewHost", "NewGuest")
    assert rec.events[0] == {"type": "status", "state": "running"}
    assert rec.events[-1] == {"type": "status", "state": "done"}
    assert voices_seen == ["NewHost", "NewGuest", "NewHost"]
    starts = [e["turn_id"] for e in rec.events if e["type"] == "audio_start"]
    ends = [e["turn_id"] for e in rec.events if e["type"] == "audio_end"]
    assert starts == [1, 2, 3] == ends
    assert len(rec.binary) == 3
    assert "turn_start" not in types(rec.events)  # no LLM/text events
    assert "text_delta" not in types(rec.events)


@pytest.mark.asyncio
async def test_revoice_stop_emits_stopped():
    rec = Recorder()

    async def chat_stream(messages):
        yield "unused"

    async def decide(messages):
        return "NEXT"

    async def speech(text, voice):
        yield b"\x00" * 4

    deps = orchestrator.Deps(chat_stream=chat_stream, decide=decide, speech=speech)
    orch = make_orch(rec, deps)
    orig_send = orch._send

    async def send_and_stop(msg):
        await orig_send(msg)
        if isinstance(msg, dict) and msg.get("type") == "audio_end":
            orch.stop()

    orch._send = send_and_stop
    turns = [
        protocol.RevoiceTurn(turn_id=1, speaker="guest", text="a"),
        protocol.RevoiceTurn(turn_id=2, speaker="guest", text="b"),
    ]
    await orch.revoice(turns, "H", "G")
    assert rec.events[-1] == {"type": "status", "state": "stopped"}
    assert [e["turn_id"] for e in rec.events if e["type"] == "audio_start"] == [1]
