# AI Interview Simulation — Design

Date: 2026-10-26
Status: Approved (brainstorming complete)

## Summary

A local, fully offline AI interview ("podcast") simulator. The user enters an interview
subject (and optionally a guest hint) in a React UI. A Python backend orchestrates two
LLM agents — an **interviewer (host)** and a **guest participant** — running on Ollama
`gemma4:e2b`. Every turn of the conversation is also synthesized to speech by Ollama
`phonon` and streamed to the browser, where it plays while still being generated, in
turn order, like a podcast.

Interview structure:

1. Interviewer opens the show and presents the guest.
2. Three question rounds. Each round: interviewer question → guest answer →
   interviewer decides dynamically between a follow-up comment (guest replies) or
   moving to the next question.
3. After the third round, the interviewer thanks the guest and closes the show.

The user is a **spectator with controls**: pause, resume, skip current turn, stop.

## Verified environment facts

- `gemma4:e2b` installed; `POST /api/chat` works (first-call model load ~10 s).
- `phonon:latest` installed; `POST /v1/audio/speech` with `{model, input, voice}`
  streams `audio/wav` — RIFF header uses `0xFFFFFFFF` (unknown-length streaming WAV),
  payload is PCM s16le mono 24000 Hz after the 44-byte header.
- 38 English voices on `phonon:latest` (Alfie, Maeve, Preston, ...). Invalid voice →
  HTTP 400 with the full voice list in the error message.
- Python 3.14.6, Node 22, npm 10 on macOS.

## Architecture

```
React (Vite + TS) ──WebSocket──> FastAPI ──HTTP (httpx, streaming)──> Ollama :11434
```

- One WebSocket per interview session carries text events AND binary audio frames.
- The backend orchestrator is an explicit asyncio state machine — no agent framework.
- Browser playback uses Web Audio API: raw PCM chunks are converted to Float32 and
  scheduled as AudioBuffers. This avoids `<audio>`-element issues with
  unknown-length WAV and gives true stream-while-generating playback.

### Project layout

```
ai-interview/
  backend/
    requirements.txt          # fastapi, uvicorn, httpx, pytest, pytest-asyncio, respx
    app/
      main.py                 # FastAPI app, REST + WS wiring, CORS for Vite dev
      config.py               # OLLAMA_BASE_URL, CHAT_MODEL, TTS_MODEL, voice defaults
      ollama_client.py        # chat_stream() + speech_stream() async generators
      agents.py               # prompt builders + persona generation
      orchestrator.py         # session state machine, control handling
      tts.py                  # speech stream -> 44-byte header strip -> PCM chunks
      protocol.py             # pydantic schemas for WS messages
    tests/
      test_orchestrator.py    # fake scripted agents, no Ollama needed
      test_tts.py             # WAV header stripping, chunking
      test_api.py             # REST + WS protocol via TestClient
  frontend/                   # Vite + React + TypeScript
    src/
      api/ws.ts               # socket client, message dispatch
      audio/player.ts         # AudioContext PCM queue/scheduler
      state/interview.ts      # reducer: transcript + session status
      components/
        SetupForm.tsx         # subject, guest hint, voice selects, Start
        SpeakerCard.tsx       # persona card + speaking indicator
        Transcript.tsx        # bubbles, streaming text, auto-scroll
        Controls.tsx          # pause/resume, skip, stop
      App.tsx
  docs/superpowers/specs/
```

## Flow

1. `POST /api/interviews` `{subject, guest_hint?, voice_host?, voice_guest?}`
   → backend generates guest persona (name, role, short bio) via gemma4
   → returns `{id, persona}`. UI shows a guest card; user presses **Start interview**.
2. `WS /api/interviews/{id}/stream`; client sends `{type:"start"}`.
   Orchestrator runs the state machine:
   `intro → [round_i.question → round_i.answer → (round_i.followup →
   round_i.followup_answer)?] ×3 → closing → done`
3. Per turn, server sends:
   `turn_start{id, speaker, label}` → `text_delta{text}` … → `turn_end{id}`
   `audio_start{turn_id, sample_rate:24000}` → binary PCM frames … → `audio_end{turn_id}`
   Text events and audio frames may interleave; the client buffers audio per turn and
   plays turns strictly in order.
4. Client → server control messages: `pause`, `resume`, `skip`, `stop`.

## Agent behavior

- **Persona generation** (`agents.py`): if `guest_hint` given, the LLM expands it into
  a full persona (name, role, 2–3 sentence bio); if absent, it invents a fitting
  expert for the subject. One retry on malformed output, then fallback to a generic
  "expert on the subject" persona.
- **Interviewer prompt**: podcast host persona; receives transcript history, round
  count, and current phase. Introduction and closing are streamed plain-text
  generations.
- **Follow-up decision** (two-call pattern): after each guest answer, a cheap
  constrained call asks the interviewer to reply `FOLLOWUP` or `NEXT`. Then the
  corresponding content call is streamed. Rationale: keeps displayable text clean
  and is far more reliable than streamed JSON on a small local model.
- **Guest prompt**: persona + transcript history; answers in the persona's voice,
  may confirm or push back on interviewer comments.
- Exactly 3 interviewer questions per interview; follow-up comments don't count.

## Audio pipeline

- `tts.py`: `POST /v1/audio/speech {model: "phonon", voice, input}` streamed via
  httpx; the first 44 bytes (WAV header) are discarded; the rest is forwarded as
  binary WS frames (~8 KB chunks) wrapped by `audio_start`/`audio_end`.
- `player.ts`: per-turn FIFO queue; s16le → Float32 → AudioBuffer scheduled
  back-to-back on one AudioContext. Underrun (generation slower than playback)
  simply pauses scheduling until more chunks arrive.
- **pause** → suspend AudioContext + `pause` to server (orchestrator waits between
  turns; in-flight chunks buffer client-side).
- **skip** → drop current turn's queued audio + `skip` to server (orchestrator
  cancels the current turn and advances).
- **stop** → `stop` message + close socket; server cancels the session task.

## Voices

`GET /api/voices` returns the phonon voice list (queried from Ollama `/api/show` at
startup; falls back to a built-in list). UI has two selects; defaults: host
`Preston`, guest `Maeve`.

## Error handling

- Ollama unreachable → `POST /api/interviews` returns 503 with a clear message;
  setup screen shows an error banner.
- Persona generation malformed → one retry, then generic-expert fallback.
- TTS failure on a turn → `audio_error{turn_id}` event; transcript and interview
  continue without that turn's audio.
- LLM timeout/empty mid-interview → orchestrator retries once, then emits a short
  filler line ("Let's move on.") to keep the interview going.
- WS disconnect → orchestrator task cancelled; nothing lingers server-side.
- Ollama timeouts set generously (first-call model load ~10 s observed).

## Testing

- `test_orchestrator.py`: scripted fake agents drive the full state machine —
  intro, 3 rounds with/without follow-ups, closing; asserts turn order, event
  sequence, question counting, skip/stop behavior. No Ollama required.
- `test_tts.py`: WAV header stripping and chunk boundaries (respx-mocked stream).
- `test_api.py`: REST endpoints + WS protocol handshake via FastAPI TestClient.
- Frontend: vitest for the PCM→Float32 conversion, per-turn queue ordering, and
  the transcript reducer.
- Manual E2E: run against real Ollama for one full interview.

## UI (layout A — speaker cards + chat transcript)

Single page, two screens:

- **Setup**: subject input, optional guest-hint input, host/guest voice selects,
  Start button.
- **Interview**: top bar (title + subject + controls); two speaker cards side by
  side (🎙 interviewer, 👤 guest persona) with a live "speaking" indicator and
  per-turn audio progress; chat transcript below — interviewer bubbles left, guest
  bubbles right, streamed text rendered token-by-token, auto-scroll.
