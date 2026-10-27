import pytest
from app import tts


async def collect(gen):
    return [c async for c in gen]


async def aiter(chunks):
    for c in chunks:
        yield c


@pytest.mark.asyncio
async def test_strips_44_byte_header():
    header = b"H" * 44
    pcm = b"\x01\x02\x03\x04"
    out = await collect(tts.strip_wav_header(aiter([header + pcm])))
    assert out == [pcm]


@pytest.mark.asyncio
async def test_header_split_across_chunks():
    chunks = [b"H" * 20, b"H" * 24 + b"\xAA", b"\xBB\xCC"]
    out = await collect(tts.strip_wav_header(aiter(chunks)))
    assert out == [b"\xAA", b"\xBB\xCC"]


@pytest.mark.asyncio
async def test_stream_shorter_than_header_yields_nothing():
    out = await collect(tts.strip_wav_header(aiter([b"short"])))
    assert out == []
