import asyncio
import contextlib
import logging
from dataclasses import dataclass
from typing import AsyncIterator, Awaitable, Callable

from . import agents, config, ollama_client, protocol, tts
from .protocol import Persona

logger = logging.getLogger(__name__)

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
                 voice_guest: str, send: SendFunc, deps: Deps | None = None,
                 questions: int = config.QUESTIONS_PER_INTERVIEW,
                 level: str = "general"):
        self.subject = subject
        self.persona = persona
        self.voice_host = voice_host
        self.voice_guest = voice_guest
        self.questions = questions
        self.level = level
        self._send = send
        self.deps = deps or default_deps()
        self.history: list[dict] = []
        self.turn_id = 0
        self._pause = asyncio.Event()
        self._pause.set()
        self._skip = False
        self._stopped = False
        self._active_turn: int | None = None

    def pause(self):
        self._pause.clear()

    def resume(self):
        self._pause.set()

    def skip(self, turn_id: int | None = None) -> None:
        # Only cancels generation of the turn that is currently in flight;
        # a skip aimed at an older (already forwarded) turn is ignored.
        # Does NOT release the pause checkpoint: a parked orchestrator has
        # _active_turn None, so skip while paused simply stays paused.
        if (self._active_turn is not None
                and (turn_id is None or turn_id == self._active_turn)):
            self._skip = True

    def stop(self):
        self._stopped = True
        self._pause.set()

    async def run(self):
        try:
            await self._send(protocol.ev_status("running"))
            await self._interviewer_turn("intro", 0, agents.intro_messages)
            for r in range(1, self.questions + 1):
                if self._stopped:
                    break
                await self._interviewer_turn("question", r,
                    lambda s, p, h, l, r=r: agents.question_messages(
                        s, p, h, n=r, total=self.questions, level=l))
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
            logger.exception("interview failed")
            with contextlib.suppress(Exception):
                await self._send(protocol.ev_error(str(e)))
            with contextlib.suppress(Exception):
                await self._send(protocol.ev_status("error"))

    async def _interviewer_turn(self, phase: str, round_: int, build):
        await self._checkpoint()
        if self._stopped:
            return
        msgs = build(self.subject, self.persona, self.history, self.level)
        text = await self._speak_turn("interviewer", agents.HOST_LABEL, phase,
                                      round_, msgs, self.voice_host)
        if text:
            self.history.append({"speaker": "interviewer", "text": text})

    async def _guest_turn(self, phase: str, round_: int, build):
        await self._checkpoint()
        if self._stopped:
            return
        msgs = build(self.subject, self.persona, self.history, self.level)
        text = await self._speak_turn("guest", self.persona.name, phase,
                                      round_, msgs, self.voice_guest)
        if text:
            self.history.append({"speaker": "guest", "text": text})

    async def _speak_turn(self, speaker: str, label: str, phase: str,
                          round_: int, messages: list[dict], voice: str) -> str:
        if self._skip:
            # stale skip surviving between turns: consume it and emit no turn
            # (avoids an empty bubble + a wasted LLM call)
            self._skip = False
            return ""
        self.turn_id += 1
        tid = self.turn_id
        self._active_turn = tid
        try:
            return await self._speak_turn_body(tid, speaker, label, phase,
                                               round_, messages, voice)
        finally:
            self._active_turn = None

    async def _speak_turn_body(self, tid: int, speaker: str, label: str,
                               phase: str, round_: int, messages: list[dict],
                               voice: str) -> str:
        await self._send(protocol.ev_phase(phase, round_))
        await self._send(protocol.ev_turn_start(tid, speaker, label, phase, round_))
        parts: list[str] = []
        for attempt in (1, 2):
            stream = self.deps.chat_stream(messages)
            failed = False
            try:
                while True:
                    try:
                        delta = await stream.__anext__()
                    except StopAsyncIteration:
                        break
                    except Exception:
                        logger.exception("chat stream failed (turn %s, attempt %s)",
                                         tid, attempt)
                        failed = True
                        break
                    if self._stopped or self._skip:
                        break
                    parts.append(delta)
                    await self._send(protocol.ev_text_delta(tid, delta))
            finally:
                try:
                    await stream.aclose()
                except Exception:
                    logger.exception("failed to close chat stream (turn %s)", tid)
            # retry once on failure, but only before any delta was emitted —
            # replaying a fresh stream after partial deltas would duplicate text
            if not failed or parts or self._stopped or self._skip:
                break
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

    async def _should_followup(self) -> bool:
        await self._checkpoint()
        if self._stopped:
            return False
        try:
            msgs = agents.followup_decision_messages(self.subject, self.persona,
                                                     self.history, self.level)
            return agents.parse_decision(await self.deps.decide(msgs)) == "FOLLOWUP"
        except Exception:
            logger.exception("followup decision failed")
            return False

    async def _checkpoint(self):
        await self._pause.wait()
