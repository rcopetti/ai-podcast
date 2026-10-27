import json
from typing import AsyncIterator

import httpx

from . import config


def parse_chat_line(line: str) -> str | None:
    if not line.strip():
        return None
    data = json.loads(line)
    if err := data.get("error"):
        raise RuntimeError(f"ollama chat error: {err}")
    return (data.get("message") or {}).get("content") or None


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
