from app import agents
from app.protocol import Persona


P = Persona(name="Dr. Ada Reyes", role="Compiler engineer", bio="Builds toolchains.")


def test_parse_persona_valid_json():
    p = agents.parse_persona('{"name": "Ada", "role": "Eng", "bio": "stuff"}')
    assert p and p.name == "Ada"


def test_parse_persona_wrapped_in_text():
    p = agents.parse_persona('Here you go! {"name": "Ada", "role": "Eng", "bio": "b"} hope it helps')
    assert p and p.role == "Eng"


def test_parse_persona_invalid():
    assert agents.parse_persona("no json here") is None
    assert agents.parse_persona('{"name": "only"}') is None


def test_fallback_persona():
    p = agents.fallback_persona("compilers")
    assert "compilers" in p.role


def test_parse_decision():
    assert agents.parse_decision("FOLLOWUP") == "FOLLOWUP"
    assert agents.parse_decision("followup.") == "FOLLOWUP"
    assert agents.parse_decision("NEXT") == "NEXT"
    assert agents.parse_decision("gibberish") == "NEXT"


def test_persona_messages_with_and_without_hint():
    with_hint = agents.persona_messages("rust", "a grumpy veteran")
    without = agents.persona_messages("rust", None)
    assert "grumpy veteran" in with_hint[0]["content"]
    assert "Invent an expert" in without[0]["content"]


def test_history_for_labels_and_roles():
    history = [
        {"speaker": "interviewer", "text": "Welcome!"},
        {"speaker": "guest", "text": "Thanks!"},
    ]
    guest_view = agents.history_for("guest", history)
    assert guest_view[0]["role"] == "user" and guest_view[0]["content"].startswith("Host: ")
    assert guest_view[1]["role"] == "assistant"
    host_view = agents.history_for("interviewer", history)
    assert host_view[0]["role"] == "assistant"
    assert host_view[1]["content"].startswith("Guest: ")


def test_question_message_includes_round():
    msgs = agents.question_messages("rust", P, [], n=2, total=3)
    assert "question number 2 of 3" in msgs[-1]["content"].lower()


def test_level_directive_in_system_prompts():
    kids = agents.intro_messages("s", P, [], level="kids")
    assert "young children" in kids[0]["content"]
    assert "single idea" in kids[0]["content"]  # granularity guidance
    academic = agents.guest_answer_messages("s", P, [], level="academic")
    assert "formal academic" in academic[0]["content"]
    assert "thorough" in academic[0]["content"]  # granularity guidance
    technical = agents.question_messages("s", P, [], n=1, total=3, level="technical")
    assert "probing" in technical[0]["content"]
    default = agents.question_messages("s", P, [], n=1, total=3)
    assert "general audience" in default[0]["content"]
    assert len(agents.SPEECH_LEVELS) >= 8


def test_all_builders_return_message_lists():
    for msgs in [
        agents.intro_messages("s", P, []),
        agents.followup_decision_messages("s", P, []),
        agents.followup_messages("s", P, []),
        agents.closing_messages("s", P, []),
        agents.guest_answer_messages("s", P, []),
        agents.guest_reply_messages("s", P, []),
    ]:
        assert msgs[0]["role"] == "system"
        assert msgs[-1]["role"] == "user"
