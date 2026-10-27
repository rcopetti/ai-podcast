import json

from .protocol import Persona, Speaker

HOST_LABEL = "Host"

SPEECH_LEVELS = {
    "kids": {
        "style": ("as if explaining to a curious 8-year-old — everyday words only, "
                  "warm and fun, relate every idea to things kids know like toys, "
                  "games, animals, or school"),
        "depth": ("Ask one simple question at a time; answers take a single idea and "
                  "make it concrete with a familiar example — never use a grown-up "
                  "word without explaining it in kid words."),
    },
    "teen": {
        "style": "as if speaking to teenagers — casual and relatable, explain any jargon you use",
        "depth": "Questions stay concrete and relatable; answers are brief and punchy, avoiding dense detail.",
    },
    "general": {
        "style": "for a general audience — friendly plain language, minimal jargon",
        "depth": "Questions stay broad and accessible; answers cover the gist concisely, without fine detail.",
    },
    "curious": {
        "style": "for curious beginners — accessible but substantive, briefly explain technical terms",
        "depth": "Questions invite explanation; answers give a clear overview with one concrete example.",
    },
    "student": {
        "style": "for university students — correct terminology, moderate depth",
        "depth": "Questions probe understanding; answers give solid explanations with relevant detail.",
    },
    "professional": {
        "style": "for industry professionals — fluent jargon and practical depth",
        "depth": "Questions dig into practice and trade-offs; answers are detailed and grounded in real experience.",
    },
    "technical": {
        "style": "for technical experts — precise and dense, assume deep background",
        "depth": "Questions are precise and probing, drilling into mechanisms; answers are detailed and technically exact.",
    },
    "academic": {
        "style": "in a highly formal academic register — rigorous, hedged, precise",
        "depth": "Questions are rigorous and nuanced; answers are thorough, carefully qualified, and formally structured.",
    },
}


def _level_line(level: str) -> str:
    lv = SPEECH_LEVELS.get(level, SPEECH_LEVELS["general"])
    return f"Speak {lv['style']}. {lv['depth']}"


def persona_messages(subject: str, hint: str | None) -> list[dict]:
    base = f'You are casting a guest for a podcast interview about "{subject}".'
    if hint:
        base += f' The producer suggested: "{hint}". Expand this hint into a full persona.'
    else:
        base += " Invent an expert guest who fits the subject."
    base += ' Reply with ONLY a JSON object: {"name": "...", "role": "...", "bio": "2-3 sentences"}'
    return [{"role": "user", "content": base}]


def parse_persona(text: str) -> Persona | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
        return Persona(name=str(data["name"]), role=str(data["role"]), bio=str(data["bio"]))
    except Exception:
        return None


def fallback_persona(subject: str) -> Persona:
    return Persona(name="Alex Morgan", role=f"Expert on {subject}",
                   bio=f"Alex Morgan is a seasoned expert on {subject}.")


def parse_decision(text: str) -> str:
    return "FOLLOWUP" if "FOLLOWUP" in text.upper() else "NEXT"


def _interviewer_system(subject: str, persona: Persona, level: str) -> str:
    return (f'You are the host of a podcast interview about "{subject}". '
            f"Your guest is {persona.name}, {persona.role}. {persona.bio} "
            "Be warm, curious, and concise. Speak in short paragraphs suitable for "
            "text-to-speech. Never use emojis, markdown, or stage directions. "
            f"{_level_line(level)}")


def _guest_system(subject: str, persona: Persona, level: str) -> str:
    return (f"You are {persona.name}, {persona.role}. {persona.bio} "
            f'You are being interviewed on a podcast about "{subject}". '
            "Answer in character: confident, specific, conversational. "
            "Short paragraphs suitable for text-to-speech. No emojis or markdown. "
            f"{_level_line(level)}")


def history_for(speaker: Speaker, history: list[dict]) -> list[dict]:
    out = []
    for m in history:
        if m["speaker"] == speaker:
            out.append({"role": "assistant", "content": m["text"]})
        else:
            label = HOST_LABEL if m["speaker"] == "interviewer" else "Guest"
            out.append({"role": "user", "content": f"{label}: {m['text']}"})
    return out


def _interviewer_msgs(subject, persona, history, instruction, level="general"):
    return ([{"role": "system", "content": _interviewer_system(subject, persona, level)}]
            + history_for("interviewer", history)
            + [{"role": "user", "content": instruction}])


def _guest_msgs(subject, persona, history, instruction, level="general"):
    return ([{"role": "system", "content": _guest_system(subject, persona, level)}]
            + history_for("guest", history)
            + [{"role": "user", "content": instruction}])


def intro_messages(subject: str, persona: Persona, history: list[dict],
                   level: str = "general") -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "Open the show: welcome listeners and introduce your guest. 2-3 sentences.",
                             level)


def question_messages(subject: str, persona: Persona, history: list[dict],
                      n: int, total: int, level: str = "general") -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             f"Ask question number {n} of {total}. Build on the conversation so far. One question only.",
                             level)


def followup_decision_messages(subject: str, persona: Persona, history: list[dict],
                               level: str = "general") -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "Decide your next move. Reply with exactly one word: FOLLOWUP if you want to react "
                             "to the guest's last answer with a comment they can confirm or argue with, or NEXT "
                             "to move on to the next question.", level)


def followup_messages(subject: str, persona: Persona, history: list[dict],
                      level: str = "general") -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "React to the guest's last answer with a brief comment they can confirm or argue "
                             "with. 1-2 sentences, ending in a way that invites a response.", level)


def closing_messages(subject: str, persona: Persona, history: list[dict],
                     level: str = "general") -> list[dict]:
    return _interviewer_msgs(subject, persona, history,
                             "Thank the guest warmly and close the show. 2 sentences.", level)


def guest_answer_messages(subject: str, persona: Persona, history: list[dict],
                          level: str = "general") -> list[dict]:
    return _guest_msgs(subject, persona, history,
                       "Answer the host's question in character. 2-4 sentences.", level)


def guest_reply_messages(subject: str, persona: Persona, history: list[dict],
                         level: str = "general") -> list[dict]:
    return _guest_msgs(subject, persona, history,
                       "Respond to the host's comment — confirm it or push back. 1-3 sentences.", level)
