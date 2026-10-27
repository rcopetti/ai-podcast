import os

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "gemma4:e2b")
TTS_MODEL = os.environ.get("TTS_MODEL", "phonon")
DEFAULT_HOST_VOICE = os.environ.get("HOST_VOICE", "Preston")
DEFAULT_GUEST_VOICE = os.environ.get("GUEST_VOICE", "Maeve")
QUESTIONS_PER_INTERVIEW = 3
SAMPLE_RATE = 24000
AUDIO_CHUNK_SIZE = 8192
REQUEST_TIMEOUT = 180.0

VOICE_SAMPLE_TEXT = "Hi! I'm {voice}. This is how I'll sound in the interview."

FALLBACK_VOICES = [
    "Alfie", "Bryony", "Delia", "Easton", "Edwin", "Everly", "Freya",
    "Hadley", "Harper", "Hugh", "Imogen", "Juniper", "Lottie", "Maeve",
    "Micah", "Miles", "Pippa", "Preston", "Russell", "Spencer", "Teddy",
    "Toby", "Trevor", "Zoey", "default",
]
