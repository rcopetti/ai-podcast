import asyncio
import json
import logging
import uuid

import httpx
from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import agents, config, ollama_client, orchestrator, protocol

app = FastAPI(title="AI Interview Simulation")
app.add_middleware(CORSMiddleware, allow_origins=["http://0.0.0.0:5173"],
                   allow_methods=["*"], allow_headers=["*"])

logger = logging.getLogger(__name__)

sessions: dict[str, dict] = {}
# module-level for test seam: patch main.deps, not ollama_client attrs
deps = orchestrator.default_deps()


@app.get("/api/voices")
async def voices():
    try:
        v = await ollama_client.list_voices()
        if v:
            return {"voices": v}
    except Exception:
        logger.exception("list_voices failed; using fallback voices")
    return {"voices": config.FALLBACK_VOICES}


@app.get("/api/voices/{voice}/sample")
async def voice_sample(voice: str):
    text = config.VOICE_SAMPLE_TEXT.format(voice=voice)
    try:
        wav = b"".join([c async for c in ollama_client.speech_bytes(text, voice)])
    except (httpx.HTTPError, RuntimeError) as e:
        raise HTTPException(status_code=503, detail=f"Ollama unavailable: {e}")
    return Response(content=wav, media_type="audio/wav")


@app.post("/api/interviews", response_model=protocol.CreateInterviewResponse)
async def create_interview(req: protocol.CreateInterviewRequest):
    msgs = agents.persona_messages(req.subject, req.guest_hint)
    persona = None
    try:
        for _ in range(2):
            persona = agents.parse_persona(await ollama_client.chat_text(msgs, json_mode=True))
            if persona:
                break
    except (httpx.HTTPError, RuntimeError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=503, detail=f"Ollama unavailable: {e}")
    persona = persona or agents.fallback_persona(req.subject)
    iid = uuid.uuid4().hex[:12]
    sessions[iid] = {
        "subject": req.subject,
        "persona": persona,
        "voice_host": req.voice_host or config.DEFAULT_HOST_VOICE,
        "voice_guest": req.voice_guest or config.DEFAULT_GUEST_VOICE,
        "questions": req.questions,
        "level": req.level,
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

    orch = orchestrator.Orchestrator(
        sess["subject"], sess["persona"],
        sess["voice_host"], sess["voice_guest"], send, deps=deps,
        questions=sess.get("questions", config.QUESTIONS_PER_INTERVIEW),
        level=sess.get("level", "general"))
    run_task: asyncio.Task | None = None
    recv_task = asyncio.create_task(ws.receive_text())
    try:
        while True:
            wait_on = {recv_task} | ({run_task} if run_task else set())
            done, _ = await asyncio.wait(wait_on, return_when=asyncio.FIRST_COMPLETED)
            if run_task and run_task in done:
                run_task.exception()  # retrieve so asyncio doesn't warn "never retrieved"
                break
            exc = recv_task.exception()
            if exc is not None:
                break  # WebSocketDisconnect or other receive failure → teardown
            try:
                msg = protocol.ClientMessage.model_validate_json(recv_task.result())
            except Exception:
                await send(protocol.ev_error("bad message"))
                recv_task = asyncio.create_task(ws.receive_text())
                continue
            recv_task = asyncio.create_task(ws.receive_text())
            if msg.type == "start" and run_task is None:
                run_task = asyncio.create_task(orch.run())
            elif msg.type == "revoice" and run_task is None:
                run_task = asyncio.create_task(orch.revoice(
                    msg.turns or [],
                    msg.voice_host or sess["voice_host"],
                    msg.voice_guest or sess["voice_guest"]))
            elif msg.type == "pause":
                orch.pause()
                await send(protocol.ev_status("paused"))
            elif msg.type == "resume":
                orch.resume()
                await send(protocol.ev_status("running"))
            elif msg.type == "skip":
                orch.skip(msg.turn_id)
            elif msg.type == "stop":
                orch.stop()
    except WebSocketDisconnect:
        pass
    finally:
        recv_task.cancel()
        if run_task and not run_task.done():
            run_task.cancel()
        await asyncio.gather(recv_task, return_exceptions=True)
        if run_task:
            await asyncio.gather(run_task, return_exceptions=True)
        # sessions[iid] is retained: a later stream connection may send
        # 'revoice' to regenerate this interview's audio with new voices
