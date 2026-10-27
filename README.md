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
