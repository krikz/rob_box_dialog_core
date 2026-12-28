"""«Забудь»: человек велит стереть записанное о нём (rob_box_project#7152).

До 0.7.332 «забудь всё, что ты обо мне знаешь» была новой сессией: робот говорил «Ок, забыл всё!», а записи о человеке
оставались; «забудь, что я люблю чай» сделать было нечем.
"""

from __future__ import annotations

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import forget_ask, knowledge as kn, phrases
from rob_box_dialog.command import Form, Invalid, ToolCall, parse, validate
from rob_box_dialog.grammar import match
from rob_box_dialog.memory import bind_person
from rob_box_dialog.respond import ActionResult, asks, phrase_from_result
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import requested_groups

FORGET = kn.MEMORY_FORGET_TOOL
SLICE = ("speak_text", "memory_save", "memory_search", FORGET)
FACT = "Любит зелёный чай"


def _kind(text):
    command = match(text, Session("personality").snapshot)
    return command.kind if command else None


def _said(status, data, reason=None, agent="personality"):
    result = ActionResult("t", 1, agent, FORGET, "action.local", status, reason, data)
    return phrase_from_result(result).text


@pytest.mark.parametrize("text", [
    "Робот, забудь всё, что ты обо мне знаешь", "сотри всё, что знаешь про меня", "забудь меня", "забудь всё обо мне",
    "забудь все, что я тебе рассказывал", "удали всё, что ты про меня помнишь",
])
def test_forget_me_is_not_a_new_session(text):
    """Стереть просят человека, а не разговор: Tier-1 не отвечает «забыл», ход идёт к модели с тулом стирания."""
    assert forget_ask.about_person(text) and forget_ask.due(text)
    assert _kind(text) is None
    assert "forget" in requested_groups(text)


@pytest.mark.parametrize("text", ["забудь всё", "забудь всё, начнём сначала", "забудь, что я говорил, новая сессия",
                                  "сотри историю"])
def test_the_talk_is_still_a_new_session(text):
    assert not forget_ask.due(text) and _kind(text) == "new_session"


@pytest.mark.parametrize("text", ["забудь, что я люблю чай", "забудь про мою аллергию", "забудь, где я работаю",
                                  "забудьте, что у меня завтра день рождения"])
def test_one_fact_is_due(text):
    assert forget_ask.due(text) and "forget" in requested_groups(text)


@pytest.mark.parametrize("text,opens", [
    ("ты ошибся, я не инженер, забудь это", True), ("забудь, что я сказал про отпуск", True),
    ("забудь про аллергию и про собаку", True), ("можешь забыть про чай?", True),
    ("удали из памяти, что у Саши есть собака", True), ("удали точку кухня", False),
    ("не забудь, что у меня завтра день рождения", False), ("ладно, забудь", False), ("удали мою песню", False),
])
def test_forget_beside_the_words_about_oneself_opens_the_tool(text, opens):
    """Живая модель на «я не инженер, забудь это»: «стереть не могу, такой кнопки нет» - тула не было в срезе."""
    assert not forget_ask.due(text)
    assert ("forget" in requested_groups(text)) is opens


@pytest.mark.parametrize("text", [
    "не забудь, что у меня завтра день рождения", "не забудь про меня", "ладно, забудь", "ты меня не забудешь?",
    "удали точку кухня", "удали мою песню", "забудь, что я сказал",
])
def test_other_words_ask_for_nothing_to_forget(text):
    """«Не забудь» - просьба запомнить, «ладно, забудь» - ни о чём, точки и песни стирают свои тулы."""
    assert not forget_ask.due(text)


def test_words_instead_of_the_tool_are_a_violation():
    """«Забыл» словами память не чистит: команда без тула стирания - нарушение, с тулом - ответ."""
    form = Form(forget_due=True)
    said = validate(parse({"speech": "Хорошо, забыл."}), SLICE, form=form)
    assert isinstance(said, Invalid) and said.reason == kn.VIOLATION_FORGET_DUE
    done = {"actions": [{"tool": FORGET, "args": {"fact": FACT}}]}
    assert not isinstance(validate(parse(done), SLICE, form=form), Invalid)
    assert not isinstance(validate(parse({"speech": "Хорошо."}), SLICE), Invalid), "не просили - не судим"


def test_without_the_tool_in_the_slice_words_are_an_answer():
    """Робот старого набора тула не знает: повтор «позови memory_forget» был бы невыполним."""
    known = tuple(tool for tool in SLICE if tool != FORGET)
    assert not isinstance(validate(parse({"speech": "Стирать я не умею."}), known, form=Form(forget_due=True)), Invalid)


def test_told_about_what_was_erased_is_not_a_lie():
    """«Что ты обо мне знаешь?» сразу после стирания: «ничего, я всё стёр» - правда и без тула в этой команде."""
    said = parse({"speech": "Ничего: я всё стёр, как ты просил."})
    lie = validate(said, SLICE)
    assert isinstance(lie, Invalid) and lie.reason == kn.VIOLATION_DONE_CLAIM
    assert not isinstance(validate(said, SLICE, form=Form(forgot=True)), Invalid)
    other = validate(parse({"speech": "Запомнил твой голос."}), SLICE, form=Form(forgot=True))
    assert isinstance(other, Invalid), "о других делах без тула судим как раньше"


def test_the_records_are_of_the_one_who_speaks():
    """Чьи записи стирать, решает код по голосу; что написала модель, не важно."""
    class Speaker:
        person_ref, name_state = "spk_sasha", "confirmed"

    class Snapshot:
        agent, speaker = "personality", Speaker()

    call = ToolCall(FORGET, {"everything": True, "speaker_id": "spk_boris"})
    assert bind_person(call, Snapshot())[kn.PERSON_ARG] == "spk_sasha"


def test_forget_me_asks_about_the_person_and_not_the_records():
    """«Забудь меня» - имя, голос и лицо вместе с записями (ADR-0123 §11): вопрос свой, ответ - тот же «да, забудь»."""
    from rob_box_dialog import tool_ask

    question = kn.TOOL_QUESTIONS[(FORGET, kn.FORGET_ME_CONFIRM_REASON)]
    result = ActionResult("t", 1, "personality", FORGET, "action.local", "rejected", kn.FORGET_ME_CONFIRM_REASON, {})
    assert asks(result) and phrase_from_result(result).text == (
        "Забыть тебя совсем: имя, голос, лицо и записи? Скажи «да, забудь».")
    assert all(tool_ask.answer(said, question) for said in ("да, забудь меня", "да, сотри моё имя и голос"))
    assert tool_ask.answer("нет", question) is False


@pytest.mark.parametrize("text", ["забудь меня", "забудь моё имя", "сотри мой голос", "удали моё лицо"])
def test_words_about_the_person_are_due(text):
    assert forget_ask.due(text) and "forget" in requested_groups(text)


def test_everything_asks_first():
    """«Да, забудь», «да, стирай всё» - согласие; «нет» и чужие слова - нет."""
    from rob_box_dialog import tool_ask

    question = kn.TOOL_QUESTIONS[(FORGET, kn.FORGET_CONFIRM_REASON)]
    result = ActionResult(
        "t", 1, "personality", FORGET, "action.local", "rejected", kn.FORGET_CONFIRM_REASON, {"count": 7})
    assert asks(result)
    assert phrase_from_result(result).text == "Стереть всё, что я записал о тебе? Записей: 7. Скажи «да, забудь»."
    agreed = ("да", "да, забудь", "да, забудь всё", "стирай", "забудь обо мне")
    assert all(tool_ask.answer(said, question) for said in agreed)
    assert tool_ask.answer("нет, не надо", question) is False
    assert tool_ask.answer("да, и включи музыку", question) is None


@pytest.mark.parametrize("status,data,reason,said", [
    ("done", {"forgot": [FACT], "fact": FACT}, None, f"Забыл: {FACT}."),
    ("done", {"forgot": [FACT, "Инженер"], "everything": True, "count": 2}, None,
     "Стёр всё, что записал о тебе, записей: 2. Имя и голос помню — скажи «забудь меня», сотру и их."),
    ("done", {"forgot": ["имя", "голос", "записи"], "me": True, "erased": "имя, голос и записи"}, None,
     "Забыл тебя: стёр имя, голос и записи. Встретимся — познакомимся заново."),
    ("done", {"forgot": ["записи"], "me": True, "everything": False, "partly": True, "erased": "записи",
              "left": "лицо"}, None, "Стёр записи. А лицо — не вышло, попроси ещё раз чуть позже."),
    ("rejected", {}, kn.NOTHING_TO_FORGET_REASON, "Такой записи о тебе у меня нет."),
    ("rejected", {}, kn.NOTHING_RECORDED_REASON,
     "Записей о тебе нет. Имя и голос помню — скажи «забудь меня», сотру и их."),
    ("rejected", {}, "owner_unavailable",
     "Не вышло: хозяева памяти не ответили, и я всё ещё помню тебя. Попроси ещё раз чуть позже."),
    ("rejected", {}, kn.NO_PERSON_REASON, "Не узнаю твой голос, а чужие записи не стираю."),
    ("rejected", {}, kn.VOICE_UNCONFIRMED_REASON, "Голос знакомый, но не уверен чей — стирать не буду."),
])
def test_the_code_says_what_was_erased(status, data, reason, said):
    assert _said(status, data, reason) == said


def test_erased_is_said_only_by_the_list_of_the_owner():
    from rob_box_dialog.memory import has_evidence

    assert not has_evidence(FORGET, {"event": "forgot"}) and has_evidence(FORGET, {"forgot": [FACT]})


def test_the_new_session_does_not_claim_a_clean_memory():
    """Новая сессия чистит разговор, а не память о людях: «память чиста» было неправдой."""
    variants = phrases.catalog()[kn.NEW_SESSION_PHRASE]
    assert variants and not any("память" in phrase.lower() or "забыл всё" in phrase.lower() for phrase in variants)


def test_four_owners_are_waited_for_longer_than_one():
    """«Забудь меня» стирают биометрия, камера на другой плате, журнал встреч и память: срок класса - на одного."""
    from rob_box_dialog.execute import wait_s

    assert wait_s(FORGET, "action.local") == 10.0 and wait_s("memory_save", "action.local") == 3.0


def test_the_catalog_knows_the_tool():
    tool = get_tool(FORGET)
    assert set(tool.parameters["properties"]) == {"fact", "everything", "me", "confirm", kn.PERSON_ARG}
    assert not tool.parameters["required"] and "memory_save" in tool.description
