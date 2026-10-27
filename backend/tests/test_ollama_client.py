from app import ollama_client


def test_parse_chat_line_content():
    line = '{"model":"m","message":{"role":"assistant","content":"Hello"},"done":false}'
    assert ollama_client.parse_chat_line(line) == "Hello"


def test_parse_chat_line_done():
    line = '{"done":true,"message":{"role":"assistant","content":""}}'
    assert ollama_client.parse_chat_line(line) is None


def test_parse_chat_line_blank():
    assert ollama_client.parse_chat_line("") is None
    assert ollama_client.parse_chat_line("   ") is None


def test_build_chat_payload_json_mode():
    p = ollama_client.build_chat_payload([{"role": "user", "content": "hi"}], json_mode=True)
    assert p["format"] == "json" and p["stream"] is True
    p2 = ollama_client.build_chat_payload([{"role": "user", "content": "hi"}])
    assert "format" not in p2


def test_build_speech_payload_voice():
    p = ollama_client.build_speech_payload("hello", "Maeve")
    assert p == {"model": "phonon", "input": "hello", "voice": "Maeve"}
    p2 = ollama_client.build_speech_payload("hello", None)
    assert "voice" not in p2
