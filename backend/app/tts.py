from typing import AsyncIterable, AsyncIterator

from . import ollama_client

WAV_HEADER_SIZE = 44


async def strip_wav_header(chunks: AsyncIterable[bytes]) -> AsyncIterator[bytes]:
    it = chunks.__aiter__()
    try:
        buf = bytearray()
        try:
            while len(buf) < WAV_HEADER_SIZE:
                buf.extend(await it.__anext__())
        except StopAsyncIteration:
            return
        if len(buf) > WAV_HEADER_SIZE:
            yield bytes(buf[WAV_HEADER_SIZE:])
        async for chunk in it:
            yield chunk
    finally:
        if aclose := getattr(it, "aclose", None):
            await aclose()


async def speech_pcm(text: str, voice: str | None = None) -> AsyncIterator[bytes]:
    inner = strip_wav_header(ollama_client.speech_bytes(text, voice))
    try:
        async for chunk in inner:
            yield chunk
    finally:
        await inner.aclose()
