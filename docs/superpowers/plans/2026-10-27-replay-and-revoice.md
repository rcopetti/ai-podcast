# Replay & Re-voice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a finished/stopped interview be replayed (local PCM archive) or re-voiced (server-side TTS re-synthesis on a new WS `revoice` message), and only show the transcript once the first voice starts.

**Architecture:** Frontend `PcmPlayer` archives every PCM chunk per turn; replay re-schedules the archive through Web Audio with zero server involvement. Changed voices trigger a `revoice` WS message carrying the turn texts + chosen voices; `Orchestrator.revoice` streams `audio_start`→PCM→`audio_end` per turn reusing turn ids (no LLM calls). Sessions are retained server-side so the revoice connection resolves.

**Tech Stack:** FastAPI + WebSocket (backend), React + TypeScript + Web Audio API (frontend), pytest / vitest.

**Spec:** `docs/superpowers/specs/2026-10-27-replay-and-revoice-design.md`

---

### Task 1: Protocol — `revoice` client message

**Files:**
- Modify: `backend/app/protocol.py`
- Test: `backend/tests/test_protocol.py`

- [ ] **Step 1: Write the failing test**

Add to `backend/tests/test_protocol.py` (check existing imports first; it already imports `protocol`):

```python
def test_revoice_message_parses():
    msg = protocol.ClientMessage.model_validate_json(
        '{"type": "revoice",'
        ' "turns": [{"turn_id": 1, "speaker": "guest", "text": "hi"}],'
        ' "voice_host": "A", "voice_guest": "B"}')
    assert msg.turns is not None
    assert msg.turns[0].turn_id == 1
    assert msg.turns[0].speaker == "guest"
    assert msg.voice_host == "A"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && .venv/bin/python -m pytest tests/test_protocol.py -v`
Expected: FAIL — `revoice` rejected by the `Literal` / fields unknown.

- [ ] **Step 3: Implement**

In `backend/app/protocol.py`, add the model and extend `ClientMessage`:

```python
class RevoiceTurn(BaseModel):
    turn_id: int
    speaker: Speaker
    text: str


class ClientMessage(BaseModel):
    type: Literal["start", "pause", "resume", "skip", "stop", "revoice"]
    turn_id: int | None = None  # only meaningful for skip
    turns: list[RevoiceTurn] | None = None  # only meaningful for revoice
    voice_host: str | None = None
    voice_guest: str | None = None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && .venv/bin/python -m pytest tests/test_protocol.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/protocol.py backend/tests/test_protocol.py
git commit -m "Add revoice client message to WS protocol"
```

---

### Task 2: Orchestrator — extract `_stream_audio`, add `revoice()`

**Files:**
- Modify: `backend/app/orchestrator.py`
- Test: `backend/tests/test_orchestrator.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_orchestrator.py` (also extend the top import to
`from app import orchestrator, protocol`):

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && .venv/bin/python -m pytest tests/test_orchestrator.py -k revoice -v`
Expected: FAIL — `AttributeError: 'Orchestrator' object has no attribute 'revoice'`

- [ ] **Step 3: Implement**

In `backend/app/orchestrator.py`, replace the audio block inside
`_speak_turn_body` (the `if not self._stopped and not self._skip:` section that
sends `audio_start`/chunks/`audio_end`, currently lines ~170-190) with a call to
the extracted helper, and add the helper + `revoice` method to the class:

```python
        text = "".join(parts).strip() or "Let's move on."
        await self._send(protocol.ev_turn_end(tid))
        if not self._stopped and not self._skip:
            await self._stream_audio(tid, text, voice)
        self._skip = False
        return text

    async def _stream_audio(self, tid: int, text: str, voice: str) -> None:
        await self._send(protocol.ev_audio_start(tid))
        stream = self.deps.speech(text, voice)
        try:
            while True:
                try:
                    pcm = await stream.__anext__()
                except StopAsyncIteration:
                    break
                except Exception as e:
                    await self._send(protocol.ev_audio_error(tid, str(e)))
                    break
                if self._stopped or self._skip:
                    break
                await self._send(pcm)
        finally:
            try:
                await stream.aclose()
            except Exception:
                logger.exception("failed to close speech stream (turn %s)", tid)
            await self._send(protocol.ev_audio_end(tid))

    async def revoice(self, turns: list[protocol.RevoiceTurn],
                      voice_host: str, voice_guest: str) -> None:
        await self._send(protocol.ev_status("running"))
        voices = {"interviewer": voice_host, "guest": voice_guest}
        for turn in turns:
            if self._stopped:
                break
            await self._stream_audio(turn.turn_id, turn.text,
                                     voices.get(turn.speaker, voice_guest))
        await self._send(protocol.ev_status("stopped" if self._stopped else "done"))
```

(The removed code is exactly the body moved into `_stream_audio` — behavior for
`run()` is unchanged.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && .venv/bin/python -m pytest tests/test_orchestrator.py -v`
Expected: PASS — all existing tests plus the two new ones (the extraction must
not regress `test_tts_failure_keeps_interview_going` or the skip tests).

- [ ] **Step 5: Commit**

```bash
git add backend/app/orchestrator.py backend/tests/test_orchestrator.py
git commit -m "Extract audio streaming and add Orchestrator.revoice"
```

---

### Task 3: WS endpoint — route `revoice`, retain sessions

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_ws.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_ws.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && .venv/bin/python -m pytest tests/test_ws.py -v`
Expected: `test_ws_revoice` FAILS (server replies `bad message` or ignores it and
the loop never sees `done`); `test_session_survives_stream_close` FAILS on the
final assert (session popped).

- [ ] **Step 3: Implement**

In `backend/app/main.py`, inside the message-dispatch section of `stream`,
add a `revoice` branch after the `start` branch:

```python
            if msg.type == "start" and run_task is None:
                run_task = asyncio.create_task(orch.run())
            elif msg.type == "revoice" and run_task is None:
                run_task = asyncio.create_task(orch.revoice(
                    msg.turns or [],
                    msg.voice_host or sess["voice_host"],
                    msg.voice_guest or sess["voice_guest"]))
            elif msg.type == "pause":
```

And in the `finally` block, delete the line `sessions.pop(iid, None)` so the
session outlives the stream that created it (needed for later revoice calls).

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && .venv/bin/python -m pytest tests/ -v`
Expected: PASS — including `test_ws_unknown_id` (still errors at connect for
unknown ids) and the two new tests.

- [ ] **Step 5: Commit**

```bash
git add backend/app/main.py backend/tests/test_ws.py
git commit -m "Route revoice over the stream socket and retain sessions"
```

---

### Task 4: PcmPlayer — archive + local replay

**Files:**
- Modify: `frontend/src/audio/player.ts`
- Test: `frontend/src/audio/player.test.ts`

- [ ] **Step 1: Write the failing tests**

Append to `frontend/src/audio/player.test.ts` (inside the existing
`describe('PcmPlayer')`):

```ts
  it('replays archived audio on a fresh context after stopAll', () => {
    const p = new PcmPlayer()
    p.beginTurn(1); p.push(1, PCM); p.endTurn(1)
    p.stopAll()
    const seen: (number | null)[] = []
    let ended = false
    p.onActiveTurn = t => seen.push(t)
    p.onReplayEnd = () => { ended = true }
    p.replay()
    expect(ctxs).toHaveLength(2)  // closed ctx replaced
    expect(ctxs[1].sources).toHaveLength(1)
    expect(seen).toEqual([1])
    ctxs[1].sources[0].onended?.()
    expect(ended).toBe(true)
    expect(seen).toEqual([1, null])
  })

  it('hasRecording reflects archived chunks; clearRecording empties it', () => {
    const p = new PcmPlayer()
    expect(p.hasRecording()).toBe(false)
    p.beginTurn(1)
    expect(p.hasRecording()).toBe(false)  // registered but no audio yet
    p.push(1, PCM)
    expect(p.hasRecording()).toBe(true)
    p.clearRecording()
    expect(p.hasRecording()).toBe(false)
  })

  it('stopReplay halts replay and reports via onReplayEnd', () => {
    const p = new PcmPlayer()
    p.beginTurn(1); p.push(1, PCM); p.endTurn(1)
    let ended = 0
    p.onReplayEnd = () => { ended++ }
    p.replay()
    p.stopReplay()
    expect(ended).toBe(1)
  })
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd frontend && npx vitest run src/audio/player.test.ts`
Expected: FAIL — `p.replay is not a function` etc.

- [ ] **Step 3: Implement**

In `frontend/src/audio/player.ts`:

Add fields and callback near the top of the class:

```ts
  private ctx = new AudioContext()
  private buffer = new TurnBuffer()
  private live: AudioBufferSourceNode[] = []
  private replayLive: AudioBufferSourceNode[] = []
  private nextStart = 0
  private archive = new Map<number, Float32Array[]>()
  private replayQueue: number[] = []
  private replaying = false
  onActiveTurn?: (turnId: number | null) => void
  onReplayEnd?: () => void
```

Update `beginTurn`/`push` to archive:

```ts
  beginTurn(turnId: number) {
    this.buffer.push(turnId, new Float32Array(0))  // registers turn order
    if (!this.archive.has(turnId)) this.archive.set(turnId, [])
    this.pump()
  }

  push(turnId: number, pcm: ArrayBuffer) {
    const f32 = s16ToF32(pcm)
    this.buffer.push(turnId, f32)
    const chunks = this.archive.get(turnId) ?? []
    chunks.push(f32)
    this.archive.set(turnId, chunks)
    this.pump()
  }
```

Add the new public methods and replay internals:

```ts
  hasRecording(): boolean {
    for (const chunks of this.archive.values()) {
      if (chunks.some(c => c.length > 0)) return true
    }
    return false
  }

  clearRecording() {
    this.archive.clear()
  }

  replay() {
    if (this.replaying || !this.hasRecording()) return
    if (this.ctx.state === 'closed') this.ctx = new AudioContext()
    void this.ctx.resume()  // may be suspended from an earlier pause()
    this.nextStart = 0
    this.replayQueue = [...this.archive.keys()]
    this.replaying = true
    this.playNextReplayTurn()
  }

  stopReplay() {
    if (!this.replaying) return
    this.replayQueue = []
    this.replayLive.forEach(src => { src.onended = null; try { src.stop() } catch { /* ended */ } })
    this.replayLive = []
    this.nextStart = 0
    this.endReplay()
  }

  private playNextReplayTurn() {
    let id: number | undefined
    while (id === undefined && this.replayQueue.length > 0) {
      const next = this.replayQueue.shift()!
      if (this.archive.get(next)!.some(c => c.length > 0)) id = next
    }
    if (id === undefined) { this.endReplay(); return }
    let last: AudioBufferSourceNode | null = null
    for (const chunk of this.archive.get(id)!) {
      const buf = this.ctx.createBuffer(1, chunk.length, SAMPLE_RATE)
      buf.copyToChannel(chunk as Float32Array<ArrayBuffer>, 0)
      const src = this.ctx.createBufferSource()
      src.buffer = buf
      src.connect(this.ctx.destination)
      const start = Math.max(this.ctx.currentTime + 0.03, this.nextStart)
      src.start(start)
      this.nextStart = start + buf.duration
      this.replayLive.push(src)
      last = src
      src.onended = () => {
        this.replayLive = this.replayLive.filter(s => s !== src)
        src.disconnect()
        if (src === last) this.playNextReplayTurn()
      }
    }
    this.onActiveTurn?.(id)
  }

  private endReplay() {
    this.replaying = false
    this.onActiveTurn?.(null)
    this.onReplayEnd?.()
  }
```

Update `stopAll` to also halt an in-flight replay (the archive survives — a
stopped interview must stay replayable):

```ts
  stopAll() {
    this.replayQueue = []
    this.replaying = false
    this.replayLive.forEach(src => { src.onended = null; try { src.stop() } catch { /* ended */ } })
    this.replayLive = []
    this.live.forEach(src => { src.onended = null; try { src.stop() } catch { /* ended */ } })
    this.live = []
    this.nextStart = 0
    this.buffer = new TurnBuffer()  // drop all queued turns/chunks
    if (this.ctx.state !== 'closed') {
      void this.ctx.suspend()
      void this.ctx.close().catch(() => {})  // close() rejects if already closing
    }
    this.onActiveTurn?.(null)
  }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd frontend && npx vitest run src/audio/player.test.ts`
Expected: PASS — 5 tests.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/audio/player.ts frontend/src/audio/player.test.ts
git commit -m "Archive turn audio in PcmPlayer and add local replay"
```

---

### Task 5: WS client + types — `revoice()` sender

**Files:**
- Modify: `frontend/src/types.ts`, `frontend/src/api/ws.ts`
- Test: `frontend/src/api/ws.test.ts`

- [ ] **Step 1: Write the failing test**

Append to `frontend/src/api/ws.test.ts` (inside `describe('InterviewSocket')`):

```ts
  it('sends revoice with turns and voices', () => {
    const { sock, ws } = connect()
    ws.open()
    sock.revoice([{ turn_id: 1, speaker: 'guest', text: 'hi' }], 'H', 'G')
    expect(ws.sent).toEqual([
      '{"type":"revoice","turns":[{"turn_id":1,"speaker":"guest","text":"hi"}],"voice_host":"H","voice_guest":"G"}',
    ])
  })
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npx vitest run src/api/ws.test.ts`
Expected: FAIL — `sock.revoice is not a function`

- [ ] **Step 3: Implement**

In `frontend/src/types.ts`, add:

```ts
export interface RevoiceTurn { turn_id: number; speaker: Speaker; text: string }
```

In `frontend/src/api/ws.ts`, extend the import to include `RevoiceTurn` and add
the method next to `stop()`:

```ts
import type { RevoiceTurn, ServerEvent } from '../types'
```

```ts
  revoice(turns: RevoiceTurn[], voiceHost: string, voiceGuest: string) {
    this.send('revoice', { turns, voice_host: voiceHost, voice_guest: voiceGuest })
  }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npx vitest run src/api/ws.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add frontend/src/types.ts frontend/src/api/ws.ts frontend/src/api/ws.test.ts
git commit -m "Add revoice sender to InterviewSocket"
```

---

### Task 6: Controls — replay bar with voice pickers

**Files:**
- Modify: `frontend/src/components/Controls.tsx`, `frontend/src/App.css`

- [ ] **Step 1: Rewrite `Controls.tsx`**

No component-test infra exists in this repo — verify by typecheck + manual run.
Replace the whole file:

```tsx
import type { Status } from '../types'

interface Props {
  status: Status
  onPause: () => void
  onResume: () => void
  onSkip: () => void
  onStop: () => void
  onReset: () => void
  voices: string[]
  voiceHost: string
  voiceGuest: string
  onVoiceHost: (v: string) => void
  onVoiceGuest: (v: string) => void
  canReplay: boolean
  replayBusy: boolean
  onReplay: () => void
  onStopReplay: () => void
}

export function Controls({ status, onPause, onResume, onSkip, onStop, onReset,
                           voices, voiceHost, voiceGuest, onVoiceHost, onVoiceGuest,
                           canReplay, replayBusy, onReplay, onStopReplay }: Props) {
  const running = status === 'running'
  const paused = status === 'paused'
  const over = status === 'done' || status === 'stopped' || status === 'error'
  return (
    <div className="controls">
      {status === 'connecting' && <button disabled>Connecting…</button>}
      {running && <button onClick={onPause}>⏸ Pause</button>}
      {paused && <button onClick={onResume}>▶ Resume</button>}
      {(running || paused) && <button onClick={onSkip}>⏭ Skip turn</button>}
      {(running || paused) && <button onClick={onStop} className="danger">⏹ Stop</button>}
      {over && (
        <>
          <select value={voiceHost} onChange={e => onVoiceHost(e.target.value)}
                  disabled={replayBusy} title="Host voice">
            {!voices.includes(voiceHost) && <option value={voiceHost}>{voiceHost}</option>}
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
          <select value={voiceGuest} onChange={e => onVoiceGuest(e.target.value)}
                  disabled={replayBusy} title="Guest voice">
            {!voices.includes(voiceGuest) && <option value={voiceGuest}>{voiceGuest}</option>}
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
          {replayBusy
            ? <button onClick={onStopReplay} className="danger">⏹ Stop</button>
            : canReplay && <button onClick={onReplay}>↻ Replay</button>}
          <button onClick={onReset}>↺ New interview</button>
        </>
      )}
    </div>
  )
}
```

- [ ] **Step 2: Style the selects**

Append to `frontend/src/App.css`:

```css
.controls select { padding: 9px 10px; border-radius: 8px; border: 1px solid #333; background: #171a21; color: inherit; }
.controls select:disabled { opacity: .5; }
```

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/Controls.tsx frontend/src/App.css
git commit -m "Add replay bar with voice pickers to Controls"
```

(Compile check happens in Task 7 once App passes the new props.)

---

### Task 7: App — wiring: transcript gating, replay, revoice

**Files:**
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Implement**

Replace `frontend/src/App.tsx` with:

```tsx
import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { fetchVoices } from './api/rest'
import { InterviewSocket } from './api/ws'
import { PcmPlayer } from './audio/player'
import { Controls } from './components/Controls'
import { SetupForm } from './components/SetupForm'
import { SpeakerCard } from './components/SpeakerCard'
import { Transcript } from './components/Transcript'
import { initialState, reducer } from './state/interview'
import type { Persona, Status } from './types'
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
  const [recordedVoices, setRecordedVoices] = useState({ host: 'Preston', guest: 'Maeve' })
  const [voiceStarted, setVoiceStarted] = useState(false)
  const [replaying, setReplaying] = useState(false)
  const [revoicing, setRevoicing] = useState(false)
  const [allVoices, setAllVoices] = useState<string[]>([])
  const sockRef = useRef<InterviewSocket | null>(null)
  const playerRef = useRef<PcmPlayer | null>(null)
  const statusRef = useRef<Status>('idle')

  useEffect(() => { fetchVoices().then(setAllVoices).catch(() => setAllVoices([])) }, [])

  const onCreated = useCallback((id: string, p: Persona, subj: string,
                                 v: { host: string; guest: string }) => {
    setInterviewId(id); setPersona(p); setSubject(subj)
    setVoiceNames(v); setRecordedVoices(v); setSetupError(null)
  }, [])

  function makePlayer() {
    const player = new PcmPlayer()
    player.onActiveTurn = setSpeakingTurn
    player.onReplayEnd = () => setReplaying(false)
    return player
  }

  function start() {
    if (!interviewId || sockRef.current) return
    const sock = new InterviewSocket(interviewId)
    const player = makePlayer()
    sock.onEvent = ev => {
      if (ev.type === 'status') statusRef.current = ev.state
      if (ev.type === 'error') statusRef.current = 'error'
      dispatch(ev)
      if (ev.type === 'audio_start' || ev.type === 'audio_error') setVoiceStarted(true)
      if (ev.type === 'audio_start') player.beginTurn(ev.turn_id)
      if (ev.type === 'audio_end') player.endTurn(ev.turn_id)
      // 'done' drains naturally; 'stopped'/'error' cut playback off
      if ((ev.type === 'status' && ev.state === 'stopped') || ev.type === 'error') player.stopAll()
    }
    sock.onAudio = (tid, chunk) => player.push(tid, chunk)
    sock.onClose = () => {
      if (!['done', 'error', 'stopped'].includes(statusRef.current)) {
        dispatch({ type: 'status', state: 'stopped' })
      }
    }
    sockRef.current = sock
    playerRef.current = player
    setStarted(true)
    dispatch({ type: 'status', state: 'connecting' })  // feedback while the model loads
    sock.start()
  }

  function revoice() {
    if (!interviewId || revoicing) return
    const turns = state.messages
      .filter(m => m.text.trim() !== '')
      .map(m => ({ turn_id: m.turnId, speaker: m.speaker, text: m.text }))
    if (!turns.length) return
    playerRef.current?.stopAll()
    const player = makePlayer()
    const voices = { ...voiceNames }
    const sock = new InterviewSocket(interviewId)
    sock.onEvent = ev => {
      if (ev.type === 'audio_start') player.beginTurn(ev.turn_id)
      if (ev.type === 'audio_end') player.endTurn(ev.turn_id)
      if (ev.type === 'audio_error') dispatch(ev)  // flags the bubble
      if (ev.type === 'error') { dispatch(ev); setRevoicing(false) }
      // revoice statuses are not dispatched: the interview stays in over-state
      if (ev.type === 'status' && (ev.state === 'done' || ev.state === 'stopped')) {
        setRevoicing(false)
        setRecordedVoices(voices)
      }
    }
    sock.onAudio = (tid, chunk) => player.push(tid, chunk)
    sock.onClose = () => setRevoicing(false)
    sockRef.current = sock
    playerRef.current = player
    setRevoicing(true)
    sock.revoice(turns, voices.host, voices.guest)
  }

  function replay() {
    const player = playerRef.current
    if (!player || replaying || revoicing) return
    const sameVoices = voiceNames.host === recordedVoices.host
                    && voiceNames.guest === recordedVoices.guest
    if (sameVoices && player.hasRecording()) {
      setReplaying(true)
      player.replay()
    } else {
      revoice()
    }
  }

  function stopReplay() {
    if (revoicing) sockRef.current?.close()
    playerRef.current?.stopReplay()
    setRevoicing(false)
    setReplaying(false)
  }

  useEffect(() => () => { sockRef.current?.close(); playerRef.current?.stopAll() }, [])

  function reset() {
    sockRef.current?.close(); playerRef.current?.stopAll()
    sockRef.current = null; playerRef.current = null
    setInterviewId(null); setPersona(null); setStarted(false); setSpeakingTurn(null)
    setVoiceStarted(false); setReplaying(false); setRevoicing(false)
    statusRef.current = 'idle'
    dispatch({ type: 'reset' })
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
          onSkip={() => { sockRef.current?.skip(speakingTurn ?? undefined); playerRef.current?.skipCurrent() }}
          onStop={() => { sockRef.current?.stop(); playerRef.current?.stopAll() }}
          onReset={reset}
          voices={allVoices}
          voiceHost={voiceNames.host}
          voiceGuest={voiceNames.guest}
          onVoiceHost={v => setVoiceNames(s => ({ ...s, host: v }))}
          onVoiceGuest={v => setVoiceNames(s => ({ ...s, guest: v }))}
          canReplay={state.messages.some(m => m.text.trim() !== '')}
          replayBusy={replaying || revoicing}
          onReplay={replay}
          onStopReplay={stopReplay}
        />
      </div>
      <div className="speakers">
        <SpeakerCard icon="🎙" name="Host" role="Interviewer" voice={voiceNames.host}
          speaking={speakingMsg?.speaker === 'interviewer'} />
        <SpeakerCard icon="👤" name={persona.name} role={persona.role} voice={voiceNames.guest}
          speaking={speakingMsg?.speaker === 'guest'} />
      </div>
      {state.error && <div className="error-banner">{state.error}</div>}
      {voiceStarted && <Transcript messages={state.messages} speakingTurn={speakingTurn} />}
      {!started && <button className="start-btn" onClick={start}>▶ Start interview</button>}
    </>
  )
}
```

- [ ] **Step 2: Typecheck + full frontend tests**

Run: `cd frontend && npx tsc -b && npx vitest run`
Expected: clean typecheck, all vitest suites pass.

- [ ] **Step 3: Full backend tests**

Run: `cd backend && .venv/bin/python -m pytest tests/ -v`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/App.tsx
git commit -m "Wire replay, revoice, and voice-gated transcript in App"
```

---

### Task 8: Manual verification

**Files:** none — run the app.

- [ ] **Step 1: Run backend + frontend**

```bash
cd backend && .venv/bin/uvicorn app.main:app --port 8800
cd frontend && npm run dev   # http://localhost:5173
```

- [ ] **Step 2: Verify behaviors**

- Prepare an interview → persona screen shows speaker cards + Start, **no
  transcript box**.
- Start → transcript appears only when the first audio begins.
- Let it run to `done` (or press ⏹ Stop mid-way) → replay bar appears with both
  voice selects, `↻ Replay`, `↺ New interview`.
- `↻ Replay` (voices unchanged) → instant local replay, bubbles highlight per
  turn, `⏹ Stop` works.
- Change guest voice → `↻ Replay` → audio regenerates turn-by-turn in the new
  voice; after completion a second `↻ Replay` (unchanged) replays locally.
- `↺ New interview` → back to setup, archive gone.

---

## Self-review notes

- Spec coverage: transcript gating (Task 7), local replay (Tasks 4+6+7),
  re-voice on voice change (Tasks 1-3+5+7), replay from any stop point (Task 4
  archive survives `stopAll`; Task 6 shows the bar on `done|stopped|error`).
- `Orchestrator.revoice` ignores `pause`/`skip` per spec; `stop` is honored.
- `stopAll` keeps the archive; only a new `PcmPlayer` (reset/revoice) drops it.
