"""Просьба о битбоксе — форма хода ``beatbox`` (rob_box_project#5492, #5542).

Слово Шифу 12.12.2026: «хочу раскрыть потенциал химеры в акапелле, битбоксе». Живой ход 08:21Z: «робот зачитай
битбокс кайфовый» — путь пения пуст, слово «битбокс» открыло группу музыки (начинается с «бит»). Модель ответила
``perform{kind: rap}``, и Химера прочитала буквы «Бум, тк, бум-бум, тк, пщщ, пщщ».

Форма решает структурой (ADR-0148): просьба о битбоксе — семья ``beatbox``, выступления в ней нет. Заказывает код:
``request_music`` со словами человека, а номер поёт движок голосов робота. «Зачитай рэп под битбокс» — другая просьба:
читает робот, битбокс — его подложка (семья ``live_beatbox``). «Сделай битбокс, я зачитаю» — бит для самого человека.
"""

import asyncio

import pytest

from rob_box_dialog import beatbox_ask as ba
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.code_order import asks_more, code_order
from rob_box_dialog.command import Command, current_form, form_schema, parse, turn_form, validate
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.tools_view import available_tools, groups_for
from rob_box_dialog.turn import TurnEngine, command_form, form_tools

HEARD = "робот зачитай битбокс кайфовый"  # так STT отдал реплику Шифу
#: Ответ модели из живого хода (первые строки): рэп, в котором битбокс — буквы.
RAP = {"perform": {"kind": "rap", "backing": "none", "segments": [
    "Бум, тк, бум-бум, тк, пщщ, пщщ", "Бум, тк, бум-бум, тк, пщ, пщ, кайф",
    "Справа колёса шуршат, слева плата гудит", "Голосом рта бью по биту, как молоток"]}}


def _snap() -> SessionSnapshot:
    return SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)


def _form(text: str, sing: str = ""):
    from rob_box_dialog.turn import _Turn

    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=sing)


def _ordered(text: str):
    """Заказ, который собрал код: тул и аргументы; ход идёт модели — ``None``."""
    command = code_order(_form(text), _snap())
    return None if command is None else [(action.tool, dict(action.args)) for action in command.actions]


ASKED = [
    HEARD,
    "Робот, сделай битбокс",
    "давай битбокс",
    "Робот, битбокс!",
    "кексик битбокс давай",
    "покажи битбокс",
    "а ты умеешь битбокс",
    "можешь битбокс?",
    "спой битбокс",
    "включи битбокс",
    "робот побитбоксь",
    "битбоксни что-нибудь",
    "зачитай битбоксом быстрый",
    "хочу быстрый битбокс",
    "изобрази битбокс химерой",
    "сыграй химерой битбокс",
    "робот быстрый битбокс на минуту",  # без глагола, но со сроком
    "битбокс на тридцать секунд",
]


@pytest.mark.parametrize("text", ASKED)
def test_a_request_for_beatbox_is_recognised(text):
    assert kn.beatbox_asked(text), text
    assert kn.sing_family("", text=text) == "beatbox", text


NOT_ASKED = [
    "что такое битбокс",  # вопрос
    "робот что такое битбокс",  # вопросительное слово после вейка: вейк здесь не снят
    "как делать битбокс",
    "кто придумал битбокс",
    "расскажи про битбокс",  # тема разговора
    "расскажи историю битбокса",  # родительный падеж: говорят о нём, не просят его
    "хочу послушать историю битбокса",
    "зачитай рэп про битбокс",
    "зачитай рэп под битбокс",  # подложка под чтение робота
    "зачитай рэп под кайфовый битбокс",
    "не надо битбокс",
    "хватит битбокса",
    "выключи битбокс",
    "робот без битбокса пожалуйста",
    "я вчера слушал битбокс на концерте",  # глагола просьбы нет, реплика длинная
    "я вчера на минуту слышал битбокс",
    "зачитай рэп",
    "включи бит",
    "сделай бит потяжелее",
]


@pytest.mark.parametrize("text", NOT_ASKED)
def test_talk_about_beatbox_and_refusals_are_not_a_request(text):
    assert not kn.beatbox_asked(text), text
    assert kn.sing_family("", text=text) != "beatbox", text


def test_the_family_wins_on_an_empty_and_a_live_route_only():
    """«Спой битбокс» хост считает пением (``live:song``), «зачитай битбокс» — нет: номер должен звучать один и тот
    же. Генерацию и правку играющего семья не перебивает; «химер» рядом её не отменяет."""
    assert kn.sing_family("", text=HEARD) == "beatbox"
    assert kn.sing_family("live:song", text="спой битбокс") == "beatbox"
    assert kn.sing_family("live:rap", over_music=True, text="зачитай битбокс") == "beatbox"
    assert kn.sing_family("generate:song:V6", text="сгенерируй песню, давай битбокс") == "generate"
    assert kn.sing_family("edit:rap+faster", text="сделай битбокс") == "edit"
    assert kn.sing_family("", text="сыграй химерой битбокс") == "beatbox"
    # прежние семьи на месте
    assert kn.sing_family("live:rap", text="зачитай рэп про битбокс") == "live"
    assert kn.sing_family("live:song", text="спой химерой песню") == "chimera"
    assert kn.sing_family("", text="скажи химерой привет") == "chimera"
    assert kn.sing_family("", text="покажи химеру") == ""


def test_the_word_opens_the_sound_group():
    """Основа «битбокс» — в ``SOUND_STEMS``: группа ``sound`` открыта рядом с музыкой, которую открывает «бит»."""
    assert kn.BEATBOX_STEM in kn.SOUND_STEMS
    assert {"sound", "music"} <= set(groups_for(_snap(), HEARD))


# ── номер заказывает код ────────────────────────────────────────────────────────────────────────────────────────

def test_the_form_orders_the_number_and_closes_performance():
    form = _form(HEARD)
    sing = form.sing_form
    assert form.sing == "" and sing is kn.SING_FORMS["beatbox"]
    assert sing.needs_tool == "request_music" and sing.perform_closed
    assert form.closed_tools() == ("generate_music", "dj_set")
    assert kn.sing_kinds(form.sing, form.text) == ()

    command = form_schema(kn.command_schema("json"), form)
    assert "perform" not in command["properties"]  # выступления модель не видит
    assert "perform" not in command.get("required", [])


@pytest.mark.parametrize("text", [text for text in ASKED if "химер" not in text])
def test_the_code_orders_the_number_with_the_words_of_the_man(text):
    """Темп, срок, «ещё раз» и просьбу о файле читает робот из самих слов — они уходят дословно."""
    assert _ordered(text) == [("request_music", {"intent": "melody", "text": text})], text


@pytest.mark.parametrize("text", [
    "сделай битбокс и включи мигалку",
    "включи мигалку и сделай битбокс",
    "зачитай битбокс и расскажи анекдот",
    "давай битбокс и поезжай на кухню",
])
def test_another_request_beside_the_beatbox_goes_to_the_model(text):
    assert kn.beatbox_asked(text) and asks_more(text), text
    assert _ordered(text) is None, text


@pytest.mark.parametrize("text", [
    "сделай битбокс и пришли сюда файл",  # файл присылает сам заказ
    "сделай битбокс а я зачитаю рэп",
    "сделай битбокс и погромче",  # громкость заказа меняет тот же тул
    "забомби битбокс про себя",
])
def test_words_about_the_same_beatbox_are_not_another_request(text):
    assert not asks_more(text), text


def test_the_validator_takes_the_order_and_rejects_the_rap_of_letters():
    form = _form(HEARD)
    offered = [tool.name for tool in form_tools(available_tools(_snap(), text=HEARD), form, "personality", OWNERS)]
    order = {"actions": [{"tool": "request_music", "args": {"intent": "melody", "text": "битбокс"}}]}
    assert "request_music" in offered and not {"generate_music", "dj_set"} & set(offered)
    assert isinstance(validate(parse(order), offered, form=form), Command)

    with turn_form(form):  # мост разбирает ответ в форме хода: выступление отброшено, нужен заказ
        rap = validate(parse(RAP), offered, form=form)  # живой ответ модели 12.12 08:21Z
    assert rap.reason == kn.VIOLATION_SING_ROUTE and "request_music" in rap.detail and "beatbox" in rap.detail
    assert rap.violations[0].allowed == ("request_music",)
    words = validate(parse({"speech": "Бум, тк, пщщ!"}), offered, form=form)
    assert words.reason == kn.VIOLATION_SING_ROUTE and "request_music" in words.detail


def test_forms_without_a_performance():
    """Без выступления — номер битбокса, голос существа, хор по нотам (rob_box_project#5542) и просьбы об идущем сете:
    играть дальше вживую или готовым, следующий трек (rob_box_project#6949). Остальные формы поле не потеряли."""
    live = _form("Робот, спой песню", "live:song")
    assert "perform" in form_schema(kn.command_schema("json"), live)["properties"]
    assert {name for name, form in kn.SING_FORMS.items() if form.perform_closed} == {
        "beatbox", "creature", "choir", "render", "next"}


# ── битбокс подложкой ───────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, route", [
    ("зачитай рэп под битбокс", "live:rap"),
    ("зачитай рэп про енота с битбоксом", "live:rap"),
    ("робот читай рэп под свой битбокс", "live:rap"),
    ("спой песню про кота под кайфовый битбокс", "live:song"),
    ("давай рэп под битбокс", ""),  # хост пути пения этих фраз не узнаёт
    ("робот забомби рэп под битбокс", ""),
    ("зачитай под битбокс", ""),
])
def test_rap_over_beatbox_is_read_by_the_robot_over_its_own_beatbox(text, route):
    assert ba.over_beatbox(text) and not kn.beatbox_asked(text), text
    assert kn.sing_family(route, text=text) == "live_beatbox", text
    assert kn.sing_family(route, over_music=True, text=text) == "live_beatbox", text
    schema = form_schema(kn.command_schema("json"), _form(text, route))
    assert "perform" in schema["required"]
    assert schema["properties"]["perform"]["properties"]["backing"]["enum"] == ["beatbox"]
    kinds = schema["properties"]["perform"]["properties"]["kind"]["enum"]
    assert kinds == ([route.split(":")[1]] if route else list(kn.SING_PERFORM_KINDS))


@pytest.mark.parametrize("text", [
    "мой друг читает рэп под битбокс",
    "люблю рэп под битбокс",
    "как читать рэп под битбокс",
    "не читай рэп под битбокс",
    "расскажи сказку под битбокс",  # вид выступления — сказка: его и подложку выбирает модель
])
def test_talk_and_tales_keep_their_own_form(text):
    assert kn.sing_family("", text=text) == "", text


def test_the_choir_has_its_own_beatbox():
    assert kn.sing_family("live:song", text="спой хором нирвану под битбокс") == "choir"


def test_the_model_may_ask_for_a_beatbox_only_when_a_man_did():
    """В обычном рэпе подложку выбирают из синтовых: битбокс — по просьбе."""
    assert kn.SING_FORMS["live"].backings == ("beat", "calm")
    assert set(kn.PERFORM_BACKING_MOODS) | {"none"} == set(kn.PERFORM_BACKINGS)
    assert kn.PERFORM_BACKING_MOODS["beatbox"][0] == kn.BEATBOX_MOOD
    # петли ещё нет — обычный бит
    assert set(kn.PERFORM_BACKING_MOODS["beatbox"][1:]) <= set(kn.PERFORM_BACKING_MOODS["beat"])


# ── бит для человека ────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "сделай битбокс я зачитаю рэп",
    "робот побитбоксь под мою песню",
    "битбокс под мой рэп",
    "робот битбокс под рэп",
    "я зачитаю рэп под твой битбокс",
])
def test_a_beat_for_the_man_who_reads(text):
    assert ba.beat_for_reader(text) and kn.beatbox_asked(text), text
    assert kn.sing_family("live:rap", text=text) == "beatbox", text


@pytest.mark.parametrize("text", [
    "зачитай рэп под битбокс", "зачитай битбокс", "хватит я зачитаю без битбокса", "я зачитаю рэп"])
def test_no_beat_for_the_man_who_did_not_ask(text):
    assert not ba.beat_for_reader(text), text


class _Ports:
    def __init__(self):
        self.asked, self.forms, self.done = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([t.name for t in tools])
        raise AssertionError("модель на эту просьбу не нужна")

    async def execute(self, actions, snapshot, turn_id):
        self.forms.append(current_form())
        self.done += [(a.tool, dict(a.args)) for a in actions]
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, a.tool, kn.TOOL_CLASSES[a.tool], "done",
                             None, dict(a.args)) for n, a in enumerate(actions)]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        return "sp"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return {"status": "pending"}


def test_the_whole_turn_orders_the_number_without_the_model():
    """Ход целиком с хостом пути пения, который на эту реплику отвечает пустым путём, как на роботе."""
    ports = _Ports()
    engine = TurnEngine(Session("personality", owners=OWNERS), ports, system_prompt="Ты робот.",
                        sing=lambda text, recent, playing: "")
    asyncio.run(engine.run(Addressed(HEARD, VOICE)))
    assert ports.asked == []
    assert ports.done == [("request_music", {"intent": "melody", "text": HEARD})]
