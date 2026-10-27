# Replay & Re-voice — Design

Date: 2026-10-27
Branch: `feature/replay-and-revoice`

## Requirements

1. **Transcript gating** — the conversation box (Transcript) renders only once the
   first voice starts (first `audio_start`, or `audio_error` so a TTS failure does
   not leave a permanently blank page). Latched: once shown it stays visible for
   the rest of the session, including gaps between turns and replay.
2. **Replay** — after any stop point (`done`, `stopped`, `error`), the user can
   replay the interview. Replays the exact audio that was generated, locally, at
   no LLM/TTS cost.
3. **Voice change before replay** — the replay UI exposes host/guest voice
   pickers. If the selected voices differ from the voices the recording was made
   with, *all* audio is regenerated server-side (TTS only — text/LLM output is
   unchanged) and the new audio becomes the recording. If unchanged, replay is
   local and instant.

## Architecture

- Local replay is **frontend-only**: the `PcmPlayer` archives every PCM chunk it
  receives per turn and can re-schedule them through Web Audio.
- Re-voice reuses the existing WS protocol: a new `revoice` client message that
  carries the turn texts and chosen voices; the server streams
  `audio_start` → PCM → `audio_end` per turn, then `status: done`. No LLM calls.
- Backend session lifecycle: `sessions[iid]` is no longer popped when the
  interview WS closes, so a later revoice connection to the same id is accepted.
  (Sessions are ~4 small strings; acceptable for a local app.)

## Backend changes

### `app/protocol.py`

- `ClientMessage.type` gains `"revoice"`.
- New fields on `ClientMessage`: `turns: list[RevoiceTurn] | None`,
  `voice_host: str | None`, `voice_guest: str | None`.
- New model `RevoiceTurn { turn_id: int, speaker: Speaker, text: str }`.
  Original turn ids are echoed back in `audio_start`/`audio_end` so the frontend
  can map audio to existing transcript bubbles.

### `app/orchestrator.py`

- Extract the audio-streaming body of `_speak_turn_body` into
  `_stream_audio(tid, text, voice)`: sends `audio_start`, streams
  `deps.speech(text, voice)` chunks as binary, emits `audio_error` on stream
  failure, always sends `audio_end`. Honors `_stopped`/`_skip`.
- New `async def revoice(turns, voice_host, voice_guest)`:
  sends `status: running`, then for each turn calls `_stream_audio` with the
  voice matching `turn.speaker` (`interviewer` → `voice_host`), then
  `status: done` (or `stopped` if `stop()` was called).
  `_skip` does not apply; `stop()`/pause-checkpoint handling mirrors `run`
  (stop honored, pause ignored — revoice is short and user-driven).

### `app/main.py`

- `sessions.pop(iid, None)` removed from the `stream` finally-block.
- `msg.type == "revoice" and run_task is None` →
  `run_task = asyncio.create_task(orch.revoice(msg.turns, msg.voice_host, msg.voice_guest))`
  (falls back to session voices when fields are null).
- Existing behavior otherwise unchanged; `test_ws_unknown_id` still passes
  (error + close for truly unknown ids at connect time).

## Frontend changes

### `src/audio/player.ts`

- New archive: `Map<turnId, Float32Array[]>` filled in `push()` (chunks are
  freshly allocated by `s16ToF32`, so storing references is safe) and
  `beginTurn()` (registers turn order).
- `hasRecording(): boolean` — any archived turn with ≥1 chunk.
- `clearRecording()` — drops the archive (called when a re-voice starts so the
  regenerated audio replaces it, and on reset via new player instance).
- `replay()` — if `ctx` is closed, create a new `AudioContext`. Plays archived
  turns back-to-back in order: schedules every chunk of the current turn, and
  on the last chunk's `onended` advances to the next turn. Emits
  `onActiveTurn(turnId)` per turn (transcript highlight) and `onReplayEnd()`
  when the queue drains. Skips turns with no chunks.
- `stopReplay()` — stops replay-scheduled sources, clears the replay queue,
  emits `onActiveTurn(null)` + `onReplayEnd()`. Archive is kept.
- `stopAll()` additionally stops any in-flight replay; the archive survives
  (it dies with the player instance on reset, which is the only place a new
  `PcmPlayer` is created anyway).
- Replay sources are tracked in a separate list so `skipCurrent`/`stopAll`
  semantics for live audio are unchanged.

### `src/App.tsx`

- `voiceStarted` state latched `true` on `audio_start` or `audio_error`;
  `<Transcript>` renders only when latched. Reset on `reset()`.
- `recordedVoices` state (`{host, guest}`) — the voices the current archive was
  rendered with; initialized from `onCreated`, updated after a revoice.
- `replaying` / `revoicing` state flags.
- `handleReplay()`:
  - Voices unchanged → `playerRef.current.replay()`.
  - Changed → `revoice()`: close old socket, open a new `InterviewSocket` on the
    same `interviewId`, send `{type:'revoice', turns, voice_host, voice_guest}`
    where `turns` = `state.messages` filtered to `text !== ''` mapped to
    `{turn_id, speaker, text}`. Route `audio_start`/`audio_end`/binary chunks to
    a fresh archive (player `clearRecording()` first). `audio_error` marks the
    bubble via dispatch. Status events are *not* dispatched to the reducer
    (keeps `status: done` so live Controls stay in "over" mode); on socket
    close/`status done` → `revoicing=false`, `recordedVoices` updated.
- `handleStopReplay()` → `player.stopReplay()` locally; if `revoicing`, also
  closes the revoice socket (server cancels the run task).

### `src/components/Controls.tsx`

- In the `over` branch render a replay row: host-voice select, guest-voice
  select (options from `fetchVoices`, passed via props), `↻ Replay` /
  `⏹ Stop` (while `replaying`/`revoicing`), plus the existing `↺ New interview`.
- New props: `voices`, `voiceHost`, `voiceGuest`, `onVoiceHost`, `onVoiceGuest`,
  `onReplay`, `onStopReplay`, `replayBusy` (`replaying || revoicing`),
  `canReplay` (`hasRecording || messages.length > 0`).
- Voice selects disabled while `replayBusy`.

### `src/App.css`

- Style `.controls select` to match existing buttons; `.controls .replay`
  grouping.

## Data flow

**Local replay (unchanged voices):**
`Replay` → `PcmPlayer.replay()` → archived chunks → AudioContext →
`onActiveTurn` → bubble highlight → `onReplayEnd` → UI returns to over-state.

**Re-voice (changed voices):**
`Replay` → new WS → `{type:'revoice', turns, voices}` → server
`Orchestrator.revoice` → `audio_start`+PCM+`audio_end` per turn → player plays
live *and* archives → `status: done` → archive now holds new-voice audio.

## Error handling

- Revoice TTS failure on a turn → `audio_error` (existing bubble flag); other
  turns continue.
- Revoice socket drop mid-run → `revoicing=false`, `recordedVoices` unchanged;
  archive keeps whatever arrived.
- Replay with empty archive → button hidden/disabled (`canReplay` false).
- `audio_error` as the *first* audio event still latches `voiceStarted` so the
  transcript is not hidden forever on total TTS failure.

## Testing

- `frontend/src/audio/player.test.ts`: archive survives `stopAll`; `replay()`
  reschedules archived turns in order and fires `onActiveTurn`/`onReplayEnd`;
  `clearRecording` empties; replay recreates a closed AudioContext.
- `backend/tests/test_orchestrator.py`: `revoice` emits
  audio_start/chunks/audio_end per turn with per-speaker voice selection and a
  final `status: done`; honors `stop()`.
- `backend/tests/test_ws.py`: revoice round-trip over WS on an existing
  session; unknown-id connect still errors.
- Manual: run an interview, stop mid-way, replay (local), change guest voice,
  replay again (regeneration), verify transcript appears only once voice starts.

## Out of scope

- Re-running the interview with new LLM text (covered by "New interview").
- Pausing/skipping inside replay or revoice.
- Keeping multiple voice-variant recordings.
