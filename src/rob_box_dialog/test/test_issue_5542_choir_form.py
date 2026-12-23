"""«Спой хором …» — форма хода ``choir`` (rob_box_project#5542).

Слово Шифу 23.12.2026: «я говорю на пример спой хором инспектор гаджет, он почему-то в этом случае не берет мелодию
инспектор гаджета, хотя она у него точно есть». Живой ход 16:11:37Z: путь ``live:song``, тулы музыки закрыты, модель
отдала ``perform{kind: song}`` со своим стишком, подложкой встал случайный бит; название никто не искал.

Форма решает структурой (ADR-0148): просьба о хоре — семья ``choir``; заказ музыки обязателен, выступления в схеме нет,
генерация и сет закрыты. Ноты под названием ищет тул, хор поёт их же.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE
from rob_box_dialog.choir_ask import CHOIR_FORMS, choir_asked, choir_name, without_choir
from rob_box_dialog.command import Command, form_schema, parse, turn_form, validate
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.session import SessionSnapshot
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import _Turn, command_form, form_tools, sing_label

HEARD = "робот спой хором инспектор гаджет"  # так STT отдал реплику Шифу
ORDER = {"tool": "request_music", "args": {"intent": "melody", "text": HEARD}}
#: Ответ модели из живого хода: свои слова вместо нот.
SONG = {"perform": {"kind": "song", "backing": "beat", "segments": [
    "Инспектор Гаджет идёт по следу", "Пальто раскрылось, и вот победа"]}}


def _snap() -> SessionSnapshot:
    return SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)


def _form(text: str, sing: str = ""):
    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=sing)


def _offered(form):
    return [tool.name for tool in form_tools(available_tools(_snap(), text=form.text), form, "personality", OWNERS)]


#: Реплика и то, что от неё остаётся поиску названия.
ASKED = [
    (HEARD, "робот спой инспектор гаджет"),
    ("робот спой хором розовую пантеру", "робот спой розовую пантеру"),
    ("Робот, спой, пожалуйста, инспектора Гаджета хором", "Робот, спой, пожалуйста, инспектора Гаджета"),
    ("хором спой калинку", "спой калинку"),
    ("спой калинку на разные голоса", "спой калинку"),
    ("спой калинку на четыре голоса", "спой калинку"),
    ("спой а капелла катюшу", "спой катюшу"),
    ("спой акапельно катюшу", "спой катюшу"),
    ("спой нам большим хором полюшко поле", "спой нам полюшко поле"),
    ("спой хоровую версию калинки", "спой калинки"),
    ("сыграй хором нирвану", "сыграй нирвану"),
    ("разложи калинку на голоса", "разложи калинку"),
    ("спой что нибудь хором", "спой что нибудь"),  # «что» перед «нибудь» — не вопрос
    ("а ты умеешь петь хором?", "а ты умеешь петь ?"),
    ("давай хор", "давай"),
    ("Робот, хор!", "Робот, !"),
    ("а теперь хором", "а теперь"),  # глагола нет, реплика короткая
    ("робот, хором инспектор гаджет", "робот, инспектор гаджет"),
    ("нет, спой хором калинку", "нет, спой калинку"),  # ближнее к хору слово — просьба
    ("стоп, спой хором калинку", "стоп, спой калинку"),
    ("спой хором не слышны в саду даже шорохи", "спой не слышны в саду даже шорохи"),  # «не» — из названия
    ("спой не плачь девчонка хором", "спой не плачь девчонка"),
    ("спой расцветали яблони и груши хором", "спой расцветали яблони и груши"),
    ("хочу чтобы ты спел хором калинку", "хочу чтобы ты спел калинку"),
    ("спой это хором", "спой это"),  # «это» мешает только «это хор»
    ("робот а теперь хором инспектор гаджет", "робот а теперь инспектор гаджет"),  # обращение в длину не идёт
]


@pytest.mark.parametrize("text, title", ASKED)
def test_a_request_for_a_choir_is_recognised_and_the_title_is_left(text, title):
    assert choir_asked(text), text
    assert without_choir(text) == title


@pytest.mark.parametrize("text, name", [
    (HEARD, "инспектор гаджет"),
    ("Робот, спой, пожалуйста, инспектора Гаджета хором", "инспектора гаджета"),
    ("спой нам большим хором песню полюшко поле", "полюшко поле"),
    ("робот спой мне хором тему из инспектора гаджета", "инспектора гаджета"),
    ("калинку хором спой, пожалуйста", "калинку"),
    ("хочу чтобы ты спел хором калинку", "калинку"),
    ("спой хором не слышны в саду даже шорохи", "не слышны в саду даже шорохи"),  # «не» — из названия
    ("спой хором музыка нас связала", "музыка нас связала"),  # «музыка» — из названия, «музыку» — слово просьбы
    ("спой нам хором из-за острова на стрежень", "из-за острова на стрежень"),
    ("спой хором Smells Like Teen Spirit", "smells like teen spirit"),
    # названия нет: берётся то, что играет, или готовый хор
    ("спой хором", ""),
    ("робот а теперь хором", ""),
    ("спой это хором", ""),
    ("спой её хором ещё раз", ""),
    ("спой то же самое хором", ""),
    ("спой что нибудь хором", ""),
    ("спой что-нибудь хором", ""),
    ("а ты умеешь петь хором?", ""),
    ("Робот, хор!", ""),
])
def test_the_name_is_what_is_left_without_the_words_of_the_request(text, name):
    assert choir_name(text) == name


NOT_ASKED = [
    "спой инспектор гаджет",  # хора не просили: поёт сам, как раньше
    "не пой хором",
    "не надо петь хором",
    "хором не надо",
    "хватит петь хором",
    "хор выключи",
    "спой калинку, не хором",
    "ты не умеешь петь хором",
    "расскажи про хор",  # тема
    "что такое хор",  # вопрос
    "как петь хором",
    "кто поёт хором",
    "покажи что такое хор",
    "почему ты не поёшь хором",
    "мы вчера пели хором",  # рассказ
    "дети поют хором",
    "надо было детям петь хором",
    "мы вчера пели хором в школе а теперь включи свет",
    "классный хор",  # похвала после песни
    "красиво поёшь хором",
    "это хор",
    "включи хор турецкого",  # имя коллектива
    "включи хор пятницкого",
    "спой песню хора мальчиков",
    "сочини песню и спой хором",  # новой песни в библиотеке нет — путь генерации
    "сгенерируй песню хором",
    "включи хоровод",
    "",
]


@pytest.mark.parametrize("text", NOT_ASKED)
def test_talk_refusals_and_ensembles_are_not_a_request(text):
    assert not choir_asked(text), text
    assert kn.sing_family("", text=text) != "choir", text


def test_longer_forms_go_before_the_shorter_ones_they_contain():
    """Мутация: поставить «хором» раньше «большим хором» — в названии останется «большим»."""
    for at, form in enumerate(CHOIR_FORMS):
        contained = [other for other in CHOIR_FORMS[:at] if other != form and f" {other} " in f" {form} "]
        assert not contained, (form, contained)


@pytest.mark.parametrize("route", ["", "live:song", "live:rap", "generate:song:V6", "cache:42"])
def test_the_family_wins_on_every_route_of_a_new_order(route):
    assert kn.sing_family(route, text=HEARD) == "choir"
    assert kn.sing_family(route, over_music=True, text=HEARD) == "choir"


def test_edits_beatbox_and_plain_singing_keep_their_families():
    assert kn.sing_family("edit:rap+faster", text="сделай хором") == "edit"
    assert kn.sing_family("", text="зачитай битбокс хором") == "beatbox"
    assert kn.sing_family("live:song", text="спой хором аллигатором") == "creature"
    assert kn.sing_family("live:song", text="спой химерой песню") == "chimera"
    assert kn.sing_family("live:song", text="спой инспектор гаджет") == "live"
    assert kn.sing_family("generate:song:V6", text="спой про кота") == "generate"


def test_the_form_requires_the_order_and_closes_the_performance():
    form = _form(HEARD, "live:song")
    assert form.sing_form is kn.SING_FORMS["choir"]
    assert form.closed_tools() == ("generate_music", "dj_set")
    assert kn.sing_kinds(form.sing, form.text) == ()
    assert "perform" not in form_schema(kn.command_schema("json"), form)["properties"]
    offered = _offered(form)
    assert "request_music" in offered
    assert not {"generate_music", "dj_set"} & set(offered)
    assert sing_label(_form(HEARD)) == "семья:choir"


def test_the_validator_takes_the_order_and_rejects_made_up_verses():
    form = _form(HEARD, "live:song")
    offered = _offered(form)
    assert isinstance(validate(parse({"actions": [ORDER]}), offered, form=form), Command)
    with turn_form(form):  # мост разбирает ответ в форме хода: выступление отброшено, нужен заказ
        song = validate(parse(SONG), offered, form=form)  # живой ответ модели 16:11Z
    assert song.reason == kn.VIOLATION_SING_ROUTE and song.violations[0].allowed == ("request_music",)
    words = validate(parse({"speech": "Сейчас спою хором!"}), offered, form=form)
    assert words.reason == kn.VIOLATION_SING_ROUTE and "request_music" in words.detail


def test_words_beside_the_order_are_dropped():
    """Слова рядом с заказом: о старте говорит код по исходу тула, второй вызов модели не нужен."""
    form = _form(HEARD)
    cmd = validate(parse({"speech": "Сейчас спою хором!", "actions": [ORDER]}), _offered(form), form=form)
    assert isinstance(cmd, Command), cmd
    assert cmd.speech is None and "speech" in cmd.dropped
    assert [action.tool for action in cmd.actions] == ["request_music"]
