"""Рэп словами человека (rob_box_project#5542, шаг 4): без подложки и голосом Химеры.

Слово Шифу 12.12.2026: «я попросил его химерой почитать рэпчик, но я хотел бы раскрыть потенциал химеры в акапелле».
До этого «зачитай акапеллу рэп» уходило в хор, на «без бита» форма ставила бит, а «зачитай рэп химерой» требовало от
тула пения, которого в поставке нет.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE
from rob_box_dialog.chimera_ask import chimera_order, chimera_voice
from rob_box_dialog.command import Command, Form, Performance
from rob_box_dialog.rap_ask import acapella_rap, chimera_rap
from rob_box_dialog.turn import _Turn, asked_voice, user_text

ACAPELLA = (
    "зачитай рэп акапелла", "зачитай акапеллу рэп", "акапельно зачитай рэп", "зачитай рэп а капелла", "рэп без бита",
    "робот, прочитай рэп про енота без музыки", "давай рэпчик без подложки", "порепь без бита",
)
#: Реестр хоста, у которого Химера есть: голос её реплик ставит код.
ROBOT_VOICES = (("chimera:chimera_male", "Химера"),)
CHIMERA = (
    "зачитай рэп химерой", "химерой зачитай рэп про енота", "прочитай рэп голосом химеры", "почитай рэпчик химерой",
    "давай рэп химерой", "робот, рэп химерой", "а можешь химерой рэп зачитать", "порепь химерой",
)


@pytest.mark.parametrize("route", ["", "live:rap"])
@pytest.mark.parametrize("text", ACAPELLA)
def test_a_rap_without_backing_is_read_and_not_sung_by_the_choir(text, route):
    assert acapella_rap(text)
    form = Form(sing=route, text=text).sing_form
    assert form is kn.SING_FORMS["live_acapella"] and form.needs_perform
    schema = kn.with_sing(kn.command_schema(), route, text=text)["properties"]["perform"]["properties"]
    assert schema["backing"]["enum"] == ["none"] and schema["kind"]["enum"] == ["rap"]


@pytest.mark.parametrize("text", [
    "спой акапелла калинку", "спой хором рэп акапелла", "зачитай рэп хором без музыки",  # хор
    "как читать рэп без бита", "не надо рэп без бита", "хватит рэп без музыки",
    "включи рэп без слов", "включи рэп без музыки", "сгенерируй рэп акапелла",  # чужая запись и генерация
    "мне вчера понравился один рэп без бита", "зачитай рэп", "зачитай стих без музыки",
])
def test_what_is_not_an_acapella_rap(text):
    assert not acapella_rap(text)


def test_acapella_of_a_song_stays_with_the_choir():
    assert kn.sing_family("live:song", text="спой акапелла калинку") == "choir"
    assert kn.sing_family("live:rap", text="зачитай рэп") == "live"
    assert kn.sing_family("generate:robot_song:V6", text="сгенерируй рэп акапелла") == "generate"


@pytest.mark.parametrize("route", ["", "live:rap"])
@pytest.mark.parametrize("text", CHIMERA)
def test_a_rap_in_the_chimera_voice_goes_over_her_own_beatbox(text, route):
    """Тула с действием пения у Химеры нет — рэп читает выступление, а голос и подложку выбирает код."""
    assert chimera_rap(text)
    assert kn.sing_family(route, text=text) == "live_beatbox"
    assert kn.sing_family(route, over_music=True, text=text) == "live_over"  # играет музыка — она и есть подложка


def test_a_rap_of_chimera_without_backing():
    text = "зачитай рэп химерой акапелла"
    assert kn.sing_family("live:rap", text=text) == "live_acapella" and chimera_voice(text) == "chimera_male"


@pytest.mark.parametrize("route, text, family", [
    ("live:song", "спой химерой песню про енота", "choir"), ("", "скажи химерой привет", ""),
    ("", "расскажи про химеру", ""), ("", "включи рэп про химеру", ""), ("", "что такое рэп химерой", ""),
    ("live:rap", "зачитай рэп про химеру", "live"),  # тема, а не голос
])
def test_other_words_about_chimera_go_the_way_they_went(route, text, family):
    assert kn.sing_family(route, text=text) == family and not chimera_rap(text)


@pytest.mark.parametrize("text, voice", [
    ("зачитай рэп химерой", "chimera_male"), ("зачитай рэп детской химерой", "chimera_child"),
    ("прочитай рэп голосом женской химеры", "chimera_female"), ("зачитай рэп", ""), ("", ""),
])
def test_the_body_is_named_by_the_person(text, voice):
    assert chimera_voice(text) == voice


@pytest.mark.parametrize("text, order", [
    ("Робот, зачитай рэп химерой про кота", "Робот, зачитай рэп про кота"),
    ("прочитай рэп голосом женской химеры про енота.", "прочитай рэп про енота."),
    ("химерой зачитай рэп про енота", "зачитай рэп про енота"),
    ("зачитай рэп химерой про химеру", "зачитай рэп про химеру"),  # тема остаётся темой
    ("зачитай рэп химерой про детскую химеру", "зачитай рэп про детскую химеру"),
    ("зачитай рэп про мужской голос", "зачитай рэп про мужской голос"), ("расскажи про химеру", "расскажи про химеру"),
    ("", ""),
])
def test_the_model_does_not_take_the_voice_for_a_theme(text, order):
    """Набор №27: «зачитай рэп химерой про кота» — «я зову его химерой — наполовину он»."""
    assert chimera_order(text) == order


def test_only_the_model_hears_the_order_without_the_voice():
    turn = _Turn("t1", 0, "зачитай рэп химерой про кота", VOICE, deadline=None)
    assert user_text(turn, ROBOT_VOICES) == "зачитай рэп про кота"
    assert chimera_voice(turn.text) == "chimera_male", "голос код берёт из реплики, как она сказана"


def test_the_voices_are_those_of_the_catalog():
    registry = pytest.importorskip("rob_box_dialog_host.tts_voice_registry")
    assert set(kn.CHIMERA_VOICES.values()) == set(registry.voices_for("chimera"))


def test_every_verse_of_the_rap_is_read_by_chimera_and_the_robot_keeps_its_voice():
    rap = Command(perform=Performance(kind="rap", segments=("Раз.", "Два."), backing="beatbox"))
    said = asked_voice(rap, "зачитай рэп химерой", ROBOT_VOICES)
    assert said.perform.voice_per_segment == ("chimera_male", "chimera_male") and not said.voice
    assert asked_voice(rap, "зачитай рэп", ROBOT_VOICES) == rap
    tale = Command(perform=Performance(kind="tale", segments=("Жила-была химера.", "Конец."), backing="none"))
    assert asked_voice(tale, "расскажи сказку про химеру", ROBOT_VOICES) == tale
    named = Command(voice="alena", perform=rap.perform)
    assert asked_voice(named, "спой голосом алёны").perform.voice_per_segment == ("alena", "alena")
