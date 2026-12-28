"""Голос существа Химеры — форма хода ``creature`` (rob_box_project#5542).

Живой ход 12.12.2026 08:15Z: «робот зачитай что нибудь аллигатором» — модель ответила ``perform{kind: rap, backing:
beat}`` про аллигатора, само существо не прозвучало. Слово Шифу 13.12: «чтобы она порычала прикольно аллигатором или
птицей, она же умеет, пусть просто попытается … не надо от этого какой-то точности».

Просьба голосом зверя — семья ``creature``: крик заказывает код, как битбокс и хор. Рядом просят ещё что-то — ход у
модели, а форма держит её структурой (ADR-0148): крик обязателен, зверь в перечне один, выступления и заказа музыки нет.
Глагол пения просит не крик, а мелодию: это семья ``choir`` (:mod:`rob_box_dialog.beast_ask`).
"""

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE
from rob_box_dialog.code_order import code_order
from rob_box_dialog.command import Command, form_schema, parse, tool_schema, turn_form, validate
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.plan.cries import BEASTS
from rob_box_dialog.respond import ActionResult, phrase_from_result
from rob_box_dialog.session import SessionSnapshot
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import command_form, form_tools, sing_label

HEARD = "робот зачитай что нибудь аллигатором"  # так STT отдал реплику Шифу
CALL = {"tool": kn.CHIMERA_TOOL, "args": {"creature": "аллигатор", "text": HEARD}}
#: Ответ модели из живого хода: рэп про аллигатора под бит.
RAP = {"perform": {"kind": "rap", "backing": "beat", "segments": [
    "Аллигатор в камышах, зубы в два ряда,", "Он не слушает рэп, он жуёт провода.",
    "Я качу по берегу, фары горят,", "Аллигатор смотрит, будто тоже рад."]}}


def _snap() -> SessionSnapshot:
    return SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)


def _form(text: str, sing: str = ""):
    from rob_box_dialog.turn import _Turn

    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=sing)


def _offered(text: str, form):
    return [tool.name for tool in form_tools(available_tools(_snap(), text=text), form, "personality", OWNERS)]


ASKED = [
    (HEARD, "аллигатор"),
    ("Робот, скажи что-нибудь птицей", "птица"),
    ("робот говори химера аллигатор", "аллигатор"),  # живой ход 12.12 08:16Z: рык тогда прозвучал
    ("химера аллигатор", "аллигатор"),
    ("изобрази птицу", "птица"),
    ("изобрази птицу химерой", "птица"),
    ("изобрази большого злого аллигатора", "аллигатор"),
    ("покажи слона", "слон"),
    ("скажи как аллигатор", "аллигатор"),
    ("робот порычи как аллигатор", "аллигатор"),
    ("порычи крокодилом", "аллигатор"),
    ("порычи что нибудь аллигатором", "аллигатор"),
    ("голосом аллигатора скажи привет", "аллигатор"),
    ("включи звук птицы", "птица"),
    ("как говорит слон", "слон"),
    ("робот а как кричит тюлень", "тюлень"),
    ("покажи как рычит аллигатор", "аллигатор"),
    ("Робот, аллигатором!", "аллигатор"),
    ("скажи привет маленькой птичкой", "птица"),
    ("зачитай рэп слоником", "слон"),
    # звери сказок: голоса у них появились 28.12.2026
    ("изобрази кошку", "кошка"),
    ("покажи петуха", "петух"),
    ("скажи что-нибудь котом", "кошка"),
    ("порычи львом", "медведь"),
    ("повой волком", "волк"),
    ("Робот, волком!", "волк"),
    ("изобрази змею", "змея"),
    ("как говорит корова", "корова"),
    ("робот а как собачка лает", "собака"),  # зверь раньше глагола: так спрашивают дети
    ("как коровка мычит", "корова"),
    ("как кричит сова ночью", "сова"),
    # глагол называет зверя сам
    ("робот помяукай", "кошка"),
    ("погавкай", "собака"),
    ("Робот, порычи!", "медведь"),
    ("порычи на кота", "медведь"),
    ("покукарекай нам", "петух"),
    ("мяукни ещё раз", "кошка"),
    # дети у колонки 28.12.2026: вместо петуха модель прочитала «ку-ка-ре-ку»
    ("покукарекай немножко", "петух"),
    ("покугарекай 100 раз", "петух"),
    ("Робот, помяукай сто раз!", "кошка"),
    ("погавкай пару раз", "собака"),
    ("похрюкай три раза, пожалуйста", "свинья"),
    ("робот как кудахчет курочка", "курица"),
    ("изобрази гуся", "гусь"),
    ("как говорит индюк", "индюк"),
    ("как кричит осёл", "ослик"),
    ("покажи мартышку", "обезьяна"),
    ("как стрекочет кузнечик", "сверчок"),
    ("покудахтай", "курица"),
]


@pytest.mark.parametrize("text, creature", ASKED)
def test_a_request_in_a_creature_voice_is_recognised(text, creature):
    assert kn.creature_asked(text) == creature, text
    assert kn.sing_family("", text=text) == "creature", text


def test_a_beast_that_cannot_sing_answers_with_its_cry():
    """Мелодию ведут четверо; «спой котом» — мяуканье, а песню, которую назвали, споют как обычно."""
    assert kn.sing_family("", text="спой котом") == "creature"
    assert kn.sing_family("live:song", text="спой калинку котом") == "live"


@pytest.mark.parametrize("text", ["спой слоном", "пой как птица", "пропой мелодию аллигатором"])
def test_a_singing_verb_asks_the_creature_for_a_tune(text):
    """Слово Шифу 26.12: «попросил пропеть мелодию аллигатором, но он этого не умеет»."""
    assert kn.creature_asked(text)
    assert kn.sing_family("", text=text) == kn.sing_family("live:song", text=text) == "choir"


NOT_ASKED = [
    "расскажи про аллигатора",  # тема разговора
    "расскажи про химеру и аллигатора",
    "зачитай рэп про аллигатора",
    "спой песню про слона",
    "расскажи сказку о птичке",
    "расскажи басню слон и моська",
    "что ест слон",  # вопрос
    "скажи что ест слон",
    "какие птицы живут в лесу",
    "расскажи как живет слон",
    "как зовут слона",
    "что случилось с тюленем",
    "робот ты видел птицу в окне",  # глагола просьбы рядом нет
    "мой сын был слоном на утреннике",  # сказуемое, а не голос
    "ты как слон",
    "слон большой",
    "не надо аллигатором",  # отказ
    "хватит птицей",
    "скажи аллигатором или птицей",  # два существа: код молча не выбирает
    "зачитай рэп",
    "робот послушай птицеферма закрылась",  # основа похожа, формы нет
    "включи птичку",  # название песни: заказ музыки остаётся открыт
    "сыграй слона",
    "спой птичку",
    "поставь песню птица",
    "расскажи как волк ходил в школу",  # рассказ о звере, а не его голос
    "расскажи как кот в сапогах победил людоеда",
    "расскажи сказку как царь обернулся волком",
    "расскажи сказку о том как царевна стала лягушкой",
    "зови меня Львом",  # имя
    "меня зовут Лев",
    "помычи калинку",  # мелодия
    "спой калинку котом",  # кот петь не умеет: песня обычная
    "поиграй с котом",
    "позови кота",
    "ты козёл",
    "не мяукай",
    "нарисуй кошку",
    "как поёт Лев Лещенко",  # за зверем — имя
    "как говорит кот Матроскин",
    "упрямый как осёл",
    "как приготовить гуся",
    "как курица лапой",
    "как с гуся вода",
    "как поймать сверчка",
]


@pytest.mark.parametrize("text", NOT_ASKED)
def test_talk_about_a_creature_is_not_a_request_for_its_voice(text):
    assert kn.creature_asked(text) == "", text
    assert kn.sing_family("", text=text) != "creature", text


def test_a_word_belongs_to_one_creature_and_every_verb_has_its_own():
    """Два зверя на одно слово — код выбирал бы по порядку таблицы. Глагол называет зверя, у которого голос есть."""
    forms = [form for forms in kn.CREATURE_FORMS.values() for form in forms]
    assert len(forms) == len(set(forms)) and not any("ё" in form for form in forms)
    assert set(kn.CREATURE_CRY_VERBS.values()) <= set(kn.CREATURE_FORMS)


def test_the_beasts_of_a_tale_are_the_creatures_people_ask_for():
    """Сказка (``plan.cries``) и просьба зовут одного зверя одним именем: крик у них общий."""
    assert {beast.sound for beast in BEASTS} == set(kn.CREATURE_FORMS)


def test_the_family_wins_on_an_empty_and_a_live_route_and_beatbox_goes_first():
    assert kn.sing_family("", text=HEARD) == "creature"
    assert kn.sing_family("live:song", text="скажи слоном") == "creature"
    assert kn.sing_family("live:rap", over_music=True, text="зачитай рэп аллигатором") == "creature"
    assert kn.sing_family("generate:song:V6", text="сгенерируй песню и спой слоном") == "generate"
    assert kn.sing_family("edit:rap+faster", text="скажи птицей") == "edit"
    assert kn.sing_family("", text="зачитай битбокс аллигатором") == "beatbox"
    # прежние семьи на месте
    assert kn.sing_family("live:rap", text="зачитай рэп про аллигатора") == "live"
    assert kn.sing_family("live:song", text="спой химерой песню") == "choir"
    assert kn.sing_family("", text="скажи химерой привет") == ""
    assert kn.sing_family("", text="расскажи про слона") == ""


def test_the_cry_is_ordered_by_code_without_the_model():
    """Зверь назван, слов рядом с криком не бывает: модели выбирать нечего. Слова человека идут тулу - по ним он берёт
    рык или шипение."""
    order = code_order(_form(HEARD), _snap())
    assert [(call.tool, dict(call.args)) for call in order.actions] == [
        (kn.CHIMERA_TOOL, {"creature": "аллигатор", "text": HEARD})]
    assert order.speech is None and order.perform is None


@pytest.mark.parametrize("text", [text for text, _creature in ASKED])
def test_a_plain_request_never_waits_for_the_model(text):
    order = code_order(_form(text), _snap())
    assert order is not None and [call.tool for call in order.actions] == [kn.CHIMERA_TOOL], text


@pytest.mark.parametrize("text", [
    "изобрази слона и поезжай на кухню",
    "поезжай на кухню и порычи аллигатором",
    "изобрази птицу и расскажи анекдот",
    "изобрази слона и включи музыку",
    "изобрази слона погромче",
    "порычи аллигатором, а потом скажи, кто это был",
])
def test_a_second_request_beside_the_cry_goes_to_the_model(text):
    assert kn.sing_family("", text=text) == "creature", text
    assert code_order(_form(text), _snap()) is None, text


def test_the_product_without_the_tool_answers_with_the_model():
    silent = tuple(owner for owner in OWNERS if owner != "sound")
    assert len(silent) < len(OWNERS)
    form = _form(HEARD)
    assert code_order(form, SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0,
                                            owners=silent)) is None


def test_beside_another_request_the_model_sees_only_the_named_animal():
    """Рядом просят ещё что-то - ход у модели: зверь в перечне тула один, выступления нет, музыка закрыта."""
    form = _form("порычи аллигатором погромче")
    sing = form.sing_form
    assert form.sing == "" and sing_label(form) == "семья:creature"
    assert sing.needs_tool == kn.CHIMERA_TOOL and sing.perform_closed
    assert form.closed_tools() == ("generate_music", "request_music", "dj_set")
    assert kn.sing_kinds(form.sing, form.text) == ()
    assert "perform" not in form_schema(kn.command_schema("json"), form)["properties"]
    assert tool_schema(kn.CHIMERA_TOOL, form)["properties"]["creature"]["enum"] == ["аллигатор"]
    assert set(tool_schema(kn.CHIMERA_TOOL, _form("привет"))["properties"]["creature"]["enum"]) == set(kn.CREATURE_FORMS)
    assert tool_schema("play_sound", form) == get_tool("play_sound").parameters  # чужой тул форма не трогает


def test_the_static_form_carries_no_creature_and_other_forms_are_untouched():
    assert kn.SING_FORMS["creature"].tool_values == () and kn.SING_FORMS["creature"].code_args is None
    assert _form("робот зачитай битбокс").sing_form is kn.SING_FORMS["beatbox"]
    assert _form("расскажи про аллигатора").sing_form is None


def test_the_slice_gets_the_chimera_tool_and_loses_music_orders():
    form = _form(HEARD)
    plain = [tool.name for tool in available_tools(_snap(), text=HEARD)]
    assert kn.CHIMERA_TOOL not in plain  # как в живом ходе: тула Химеры в срезе не было
    offered = _offered(HEARD, form)
    assert kn.CHIMERA_TOOL in offered
    assert not {"generate_music", "request_music", "dj_set"} & set(offered)


def test_the_validator_takes_the_growl_and_rejects_the_rap_about_the_alligator():
    form = _form(HEARD)
    offered = _offered(HEARD, form)
    assert isinstance(validate(parse({"actions": [CALL]}), offered, form=form), Command)

    with turn_form(form):  # мост разбирает ответ в форме хода: выступление отброшено, нужен крик
        rap = validate(parse(RAP), offered, form=form)  # живой ответ модели 12.12 08:15Z
    assert rap.reason == kn.VIOLATION_SING_ROUTE and kn.CHIMERA_TOOL in rap.detail and "creature" in rap.detail
    assert rap.violations[0].allowed == (kn.CHIMERA_TOOL,)
    words = validate(parse({"speech": "Р-р-р, я аллигатор!"}), offered, form=form)
    assert words.reason == kn.VIOLATION_SING_ROUTE and kn.CHIMERA_TOOL in words.detail
    bird = validate(parse({"actions": [{**CALL, "args": {"creature": "птица"}}]}), offered, form=form)
    assert not isinstance(bird, Command)  # просили аллигатора


def test_words_beside_the_growl_are_dropped_not_bounced_to_the_model():
    form = _form(HEARD)
    cmd = validate(parse({"speech": "Сейчас порычу!", "actions": [CALL]}), _offered(HEARD, form), form=form)
    assert isinstance(cmd, Command), cmd
    assert cmd.speech is None and "speech" in cmd.dropped
    assert [(a.tool, dict(a.args)) for a in cmd.actions] == [(kn.CHIMERA_TOOL, CALL["args"])]


def _outcome(status, reason=None):
    return ActionResult("t1/0", 0, "personality", kn.CHIMERA_TOOL, kn.TOOL_CLASSES[kn.CHIMERA_TOOL], status, reason,
                        {"creature": "слон", "call": "труба"})


def test_the_cry_is_its_own_answer_and_a_failure_is_told():
    assert phrase_from_result(_outcome("pending", "started")) is None
    assert phrase_from_result(_outcome("done")).text == "Вот так."
    assert phrase_from_result(_outcome("rejected", "missing_file")).text == "Крик не нашёлся — изобразить нечем."
    assert phrase_from_result(_outcome("rejected", "busy")).text == "Не вышло изобразить."
    assert phrase_from_result(_outcome("timeout")).text == "Не слышу, чтобы крик зазвучал."
