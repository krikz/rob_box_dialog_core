"""Человек на остановке маршрута ответил роботу - робот отвечает словами, а не одной записью (rob_box_project#7152).

Живой робот 23.12.2026, 12:36Z и 22:24-22:40Z: пять ходов ``stop_reply`` кончились одним ``memory_save`` без речи. Свою
книжку маршрута робот вслух не читает (``turn.unsaid_notes``, rob_box_project#6270), и люди, что назвали имя или
отказались, не услышали ничего. Здесь: команда из одной записи возвращается модели за словами
(``knowledge.VIOLATION_REPLY_UNSAID``), а повтор кончился - вежливое слово говорит код; записей по-прежнему не слышно,
и сделанное дважды не делается.

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``).
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases, stop_notes
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import AFTER_QUERY_HINTS, HINTS, Ask, Command, Invalid, ToolCall, parse
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer
from stop_stand import LOOK, Checked, asks, engine_for, look, words  # noqa: E402 — стенд рядом
from test_issue_6270_stop_notes import (  # noqa: E402 — этаж с людьми, книжка маршрута
    BYE, PITCH, SAVE, Floor, _quick, drive, note, route, saving, silent, sold)

SEARCH = "memory_search"
FACT = "столовая: Галина от газеты отказалась"
REFUSED = "Нет, спасибо."
GONE = "Пошёл продавать газеты."
ARRIVED = "Готово. Доехал"
PLACES = ("столовая", "холл")
POLITE = phrases.catalog()[kn.STOP_REPLY_PHRASE]

__all__ = ["_quick"]  # автофикстура соседа: окна ответа и опрос речи - быстрые


def record(fact=FACT, count=None, **more):
    """Ответ модели, как на роботе: одна запись в книжку, слов нет."""
    raw = {"actions": [{"tool": SAVE, "args": {"fact": fact}}], **more}
    if count is not None:
        raw[kn.GOAL_DONE_FIELD] = count
    return Answer(parse(raw), "stub")


def reading(query="столовая", *more):
    """Ответ модели, которая ещё читает книжку (и делает ``more``)."""
    return Answer(parse({"actions": [*more, {"tool": SEARCH, "args": {"query": query}}]}), "stub")


def face(**more):
    return Answer(parse({"expression": {"emotion": "happy"}, **more}), "stub")


def drive_up(*more):
    """Ответ модели: сначала подъехать к человеку."""
    return Answer(parse({"actions": [*more, {"tool": kn.STOP_MOTION_TOOLS[0], "args": {}}]}), "stub")


def readings():
    """Чтения книжки, после которых остаётся одна - последняя - итерация хода."""
    return [reading(f"запрос {n}") for n in range(kn.LLM_QUERY_ITERATIONS_MAX)]


def broken(reason, *salvage):
    """Невалидная команда: что из неё можно исполнить - ``salvage``."""
    return Answer(Invalid(reason, salvage=salvage), "stub")


def at_the_stop(monkeypatch, *answers, said=(REFUSED,), notes=None, goal=None, floor=Floor):
    """Маршрут «столовая → холл»: в столовой робот предложил газету, люди сказали ``said``, а модель на это отвечает
    ``answers``."""
    ports = floor(monkeypatch, [route("столовая", goal=goal), words(PITCH), *answers], {"столовая": list(said)},
                  notes=notes)
    drive(ports)
    assert [name for name in ports.went() if name in PLACES] == list(PLACES), "маршрут едет дальше"
    return ports


def spoken(ports):
    """Всё, что робот сказал, кроме итога маршрута («Готово. Доехал: холл.»)."""
    return [text for kind, text in ports.log if kind == "say" and not text.startswith(ARRIVED)]


def replies(ports):
    """Что робот сказал людям после своего предложения."""
    said = spoken(ports)
    assert said[:2] == [GONE, PITCH]
    return said[2:]


def told(ports, call):
    """Последнее сообщение вызова модели номер ``call`` (с нуля)."""
    return asks(ports)[call][0][-1]["content"]


# --- модели - повтор за словами ---------------------------------------------------------------------------------------


def test_the_record_alone_goes_back_to_the_model_for_words(monkeypatch):
    ports = at_the_stop(monkeypatch, record(), saving(FACT, BYE))
    assert replies(ports) == [BYE]
    assert ports.noted() == [FACT], "запись одна: первая команда не исполнялась"
    hint = told(ports, 3)
    assert kn.VIOLATION_REPLY_UNSAID in hint and HINTS[kn.VIOLATION_REPLY_UNSAID] in hint
    assert kn.REPLY_UNSAID_HINT in hint, "не роботу сказано - можно промолчать"


def test_a_record_with_a_face_is_still_without_words(monkeypatch):
    first = record(actions=[{"tool": SAVE, "args": {"fact": FACT}},
                            {"tool": kn.INAUDIBLE_TOOLS[0], "args": {"emotion": "happy"}}])
    ports = at_the_stop(monkeypatch, first, saving(FACT, BYE))
    assert replies(ports) == [BYE] and ports.noted() == [FACT]


def test_words_beside_the_record_sound_at_once(monkeypatch):
    ports = at_the_stop(monkeypatch, saving(FACT, BYE))
    assert replies(ports) == [BYE] and ports.noted() == [FACT]
    assert len(asks(ports)) == 3, "лишнего вызова модели нет"


def test_the_words_of_the_person_are_kept_when_the_model_does_not_repeat_the_record(monkeypatch):
    ports = at_the_stop(monkeypatch, record(), words(BYE))
    assert replies(ports) == [BYE]
    assert ports.noted() == [note("столовая", REFUSED)], "слова человека при отъезде записал код"


def test_the_model_may_say_after_all_that_it_was_not_for_the_robot(monkeypatch):
    ports = at_the_stop(monkeypatch, record(), silent("not_addressed"))
    assert replies(ports) == [] and ports.noted() == []


@pytest.mark.parametrize("again", [sold(BYE, 1), words(BYE)], ids=["повторила счёт", "счёта не повторила"])
def test_what_was_sold_is_counted_once(monkeypatch, again):
    ports = at_the_stop(monkeypatch, record("столовая: взяли одну", count=1), again, said=["Возьму одну."], goal=1)
    assert replies(ports) == [BYE]
    assert ports.noted() == [note("столовая", "Возьму одну.", done="; продано 1 (газета)")]


def test_after_reading_the_notebook_the_hint_does_not_ask_to_act_again(monkeypatch):
    ports = at_the_stop(monkeypatch, reading(), record(), words(BYE), notes={"столовая": ["Галина не читает газет"]})
    assert replies(ports) == [BYE]
    hint = told(ports, 4)
    assert AFTER_QUERY_HINTS[kn.VIOLATION_REPLY_UNSAID] in hint and HINTS[kn.VIOLATION_REPLY_UNSAID] not in hint


def test_the_bridge_passes_the_record_and_the_answer(monkeypatch):
    """Валидатор моста в ходе на остановке принимает и одну запись, и запись рядом со словами."""
    class CheckedFloor(Floor, Checked):
        """Этаж, где ответы модели проходят проверку моста."""

    ports = at_the_stop(monkeypatch, record(), saving(FACT, BYE), floor=CheckedFloor)
    assert replies(ports) == [BYE] and ports.noted() == [FACT]
    assert len(ports.judged) >= 4 and not any(ports.judged)


# --- повтор кончился - говорит код ------------------------------------------------------------------------------------


def test_the_record_alone_again_is_made_once_and_the_code_answers(monkeypatch):
    ports = at_the_stop(monkeypatch, record(), record())
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT] and len(asks(ports)) == 4


def test_no_time_for_one_more_call_and_the_code_answers_at_once(monkeypatch):
    monkeypatch.setattr(kn, "SPEECH_PUSH_MIN_LEFT_S", 10 * kn.TURN_CEILING_S)
    ports = at_the_stop(monkeypatch, record())
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT] and len(asks(ports)) == 3


def test_a_different_record_after_the_first_one_was_made(monkeypatch):
    """Чтение рядом с записью: запись исполнена, данные ушли модели, а она снова только пишет."""
    ports = at_the_stop(monkeypatch, reading("столовая", {"tool": SAVE, "args": {"fact": FACT}}),
                        record("столовая: ещё один факт"), record("столовая: ещё один факт"))
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT, "столовая: ещё один факт"]


def test_the_model_only_repeats_the_record_already_made(monkeypatch):
    ports = at_the_stop(monkeypatch, reading("столовая", {"tool": SAVE, "args": {"fact": FACT}}), record())
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT]


def test_looking_around_before_the_record_is_not_an_answer(monkeypatch):
    ports = at_the_stop(monkeypatch, look(), record(), record())
    said = replies(ports)
    assert ("look", LOOK) in ports.log
    assert len(said) == 1 and said[0] in POLITE


def test_the_last_iteration(monkeypatch):
    """Модель всё читала и на последней итерации только записала: повтора нет, говорит код."""
    ports = at_the_stop(monkeypatch, *readings(), record())
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT]


def test_the_record_after_driving_up_is_answered(monkeypatch):
    """Подъехал и записал: человек по-прежнему ждёт ответа на свои слова."""
    ports = at_the_stop(monkeypatch, drive_up(), record(), record())
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT]


def test_driving_up_on_the_last_iteration_is_told_once(monkeypatch):
    """Итог подъезда код говорит сам - второй реплики («Понял, спасибо.») после неё нет."""
    ports = at_the_stop(monkeypatch, *readings(), drive_up())
    said = replies(ports)
    assert len(said) == 1 and said[0] not in POLITE


def test_what_the_person_asked_to_find_is_the_answer(monkeypatch):
    """Спросил человек, а модель до последней итерации только искала: найденное говорит код, вежливого слова нет."""
    glances = [look() for _ in range(kn.LLM_QUERY_ITERATIONS_MAX + 1)]
    ports = at_the_stop(monkeypatch, *glances, said=["Кто это рядом с вами?"])
    said = replies(ports)
    assert len(said) == 1 and said[0] not in POLITE


def test_the_code_answers_with_the_face_of_the_command(monkeypatch):
    class Faces(Floor):
        """Этаж, что помнит эмоцию каждой реплики."""

        def say(self, turn_id, epoch, text, voice=None, emotion=None):
            self.faces = [*getattr(self, "faces", []), (text, emotion)]
            return super().say(turn_id, epoch, text, voice, emotion)

    kind = {"expression": {"emotion": "happy"}}
    ports = at_the_stop(monkeypatch, record(**kind), record(**kind), floor=Faces)
    assert [emotion for text, emotion in ports.faces if text in POLITE] == ["happy"]


# --- книжку робот вслух не читает -------------------------------------------------------------------------------------

BOOK = {"столовая": ["Галина не читает газет"]}


def test_reading_the_notebook_over_and_over_is_not_read_aloud(monkeypatch):
    ports = at_the_stop(monkeypatch, reading(), reading(), reading(), notes=BOOK)
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE


def test_the_notebook_read_until_the_last_iteration_is_not_read_aloud(monkeypatch):
    ports = at_the_stop(monkeypatch, *readings(), reading("ещё запрос"), notes=BOOK)
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE


def test_the_record_beside_the_reading_is_not_told(monkeypatch):
    ports = at_the_stop(monkeypatch, reading("столовая", {"tool": SAVE, "args": {"fact": FACT}}), words(BYE))
    assert replies(ports) == [BYE] and ports.noted() == [FACT]


@pytest.mark.parametrize("salvage", [
    (ToolCall(SAVE, {"fact": FACT}),),
    (ToolCall(SAVE, {"fact": FACT}), ToolCall(kn.INAUDIBLE_TOOLS[0], {"emotion": "happy"})),
], ids=["запись", "запись и лицо"])
def test_the_record_saved_from_a_broken_command_is_not_told(monkeypatch, salvage):
    ports = at_the_stop(monkeypatch, broken("bad_args", *salvage))
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert ports.noted() == [FACT]


def test_a_broken_command_after_reading_the_notebook(monkeypatch):
    ports = at_the_stop(monkeypatch, reading(), broken("bad_args"), notes=BOOK)
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE


def test_a_broken_command_with_nothing_to_do_says_so(monkeypatch):
    """Нечего ни исполнить, ни прочитать: честная фраза, как в любом ходе."""
    ports = at_the_stop(monkeypatch, broken("bad_args"))
    said = replies(ports)
    assert len(said) == 1 and said[0] in phrases.catalog()[kn.INVALID_COMMAND_PHRASE]


# --- одно лицо в ответ ------------------------------------------------------------------------------------------------


def test_only_a_face_twice_is_answered_politely(monkeypatch):
    """«Угу, я тут.» отвечает на оклик, а не на «нет, спасибо»."""
    ports = at_the_stop(monkeypatch, face(), face())
    said = replies(ports)
    assert len(said) == 1 and said[0] in POLITE
    assert not set(POLITE) & set(phrases.catalog()[kn.SILENT_ANSWER_PHRASE])


# --- где молчать законно ----------------------------------------------------------------------------------------------


def test_words_not_for_the_robot_stay_without_an_answer(monkeypatch):
    ports = at_the_stop(monkeypatch, silent("not_addressed"))
    assert replies(ports) == [] and len(asks(ports)) == 3


def test_a_sound_is_an_answer_of_its_own(monkeypatch):
    actions = [{"tool": SAVE, "args": {"fact": FACT}}, {"tool": kn.SOUND_TOOL, "args": {"sound": "happy"}}]
    ports = at_the_stop(monkeypatch, record(actions=actions))
    assert replies(ports) == [] and ports.noted() == [FACT]
    assert ("go", kn.SOUND_TOOL) in ports.log


def test_the_person_asked_to_do_it_without_words(monkeypatch):
    ports = at_the_stop(monkeypatch, record(), said=["Молча запиши: не беру."])
    assert replies(ports) == [] and ports.noted() == [FACT] and len(asks(ports)) == 3


def test_silence_was_asked_for_while_the_model_was_thinking(monkeypatch):
    class Hushed(Floor):
        """Этаж, где робота просят помолчать, пока модель думает над ответом человеку."""

        async def ask(self, messages, tools, timeout_s):
            answer = await super().ask(messages, tools, timeout_s)
            if len(self.asked) == 3:
                self.engine.session.push_scene("Silence", "user")
            return answer

    ports = at_the_stop(monkeypatch, record(), floor=Hushed)
    assert replies(ports) == [] and ports.noted() == [FACT] and len(asks(ports)) == 3


def test_a_record_on_arrival_is_not_an_answer_to_anyone(monkeypatch):
    """Приехал, никого нет, записал - промолчать у пустого места законно."""
    ports = Floor(monkeypatch, [route("столовая"), record("столовая: никого")])
    drive(ports)
    assert spoken(ports) == [GONE]
    assert ports.noted() == ["столовая: никого"] and len(asks(ports)) == 2


def test_a_talk_outside_the_route_is_as_before(monkeypatch):
    """«Запомни» в обычном разговоре: об исходе записи говорит код, повтора за словами нет."""
    async def main():
        ports = Floor(monkeypatch, [record("любит чай")])
        engine = engine_for(ports, Session("personality"))
        await engine.run(Addressed("Робот, запомни, что я люблю чай.", VOICE))
        return ports

    ports = asyncio.run(main())
    assert len(asks(ports)) == 1
    said = spoken(ports)
    assert len(said) == 1 and said[0] not in POLITE


# --- чистые функции и каталог -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("raw, alone", [
    ({"actions": [{"tool": SAVE, "args": {"fact": FACT}}]}, True),
    ({"actions": [{"tool": SAVE, "args": {"fact": FACT}}, {"tool": SAVE, "args": {"fact": "ещё"}}]}, True),
    ({"actions": [{"tool": SAVE, "args": {"fact": FACT}}], "speech": BYE}, False),
    ({"actions": [{"tool": SAVE, "args": {"fact": FACT}}, {"tool": SEARCH, "args": {"query": "столовая"}}]}, False),
    ({"actions": [{"tool": SEARCH, "args": {"query": "столовая"}}]}, False),
    ({"expression": {"emotion": "happy"}}, False),
    ({"passed": "not_addressed"}, False),
    ({"passed": "not_addressed", "actions": [{"tool": SAVE, "args": {"fact": FACT}}]}, False),
    ({"speech": BYE}, False),
])
def test_a_command_of_one_record(raw, alone):
    assert stop_notes.wordless(parse(raw)) is alone


def test_a_question_or_a_performance_beside_the_record_is_heard():
    saved = (ToolCall(SAVE, {"fact": FACT}),)
    assert stop_notes.wordless(Command(actions=saved))
    assert not stop_notes.wordless(Command(actions=saved, ask=Ask(expects="name", text="Как вас зовут?")))
    performed = parse({"perform": {"kind": "rap", "segments": ["Раз.", "Два."]}})
    assert not stop_notes.wordless(Command(actions=saved, perform=performed.perform))


@pytest.mark.parametrize("tools, silent_turn", [
    ((SAVE,), True), ((SAVE, SEARCH, LOOK, kn.INAUDIBLE_TOOLS[0]), True), ((kn.STOP_MOTION_TOOLS[0], SAVE), True),
    ((SAVE, kn.SOUND_TOOL), False), ((SAVE, "dj_set"), False), ((), False),
])
def test_what_of_the_turn_is_heard(tools, silent_turn):
    assert stop_notes.unheard(tools) is silent_turn


def test_the_polite_word_asks_nothing_and_does_not_repeat():
    """После неё маршрут едет дальше: вопрос звал бы человека ответить."""
    assert len(set(POLITE)) >= 3 and not any("?" in text for text in POLITE)
    assert kn.STOP_REPLY_PHRASE in kn.PHRASE_KEYS


def test_the_rule_of_a_stop_asks_for_the_answer_in_speech():
    [rule] = [rule for rule in kn.PROMPT_RULES if rule.key == "stop"]
    assert "answer briefly in `speech`, as in a talk" in rule.text
