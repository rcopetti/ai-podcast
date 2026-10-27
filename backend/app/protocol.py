from typing import Literal
from pydantic import BaseModel, Field

from . import config

Speaker = Literal["interviewer", "guest"]
Phase = Literal["intro", "question", "answer", "followup", "followup_answer", "closing"]
Status = Literal["running", "paused", "done", "stopped", "error"]
Level = Literal["kids", "teen", "general", "curious", "student",
                "professional", "technical", "academic"]


class Persona(BaseModel):
    name: str
    role: str
    bio: str


class CreateInterviewRequest(BaseModel):
    subject: str
    guest_hint: str | None = None
    voice_host: str | None = None
    voice_guest: str | None = None
    questions: int = Field(default=config.QUESTIONS_PER_INTERVIEW, ge=3, le=10)
    level: Level = "general"


class CreateInterviewResponse(BaseModel):
    id: str
    persona: Persona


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
