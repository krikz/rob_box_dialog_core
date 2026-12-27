"""«Говори нормальным мужиком» — обычный голос без слова «голос» (rob_box_project#5492).

Живой ход 12.12.2026 08:25Z: анекдот прозвучал детским и женским телом Химеры, Шифу попросил «робот говори нормальным
мужиком». Слова «голос» в реплике нет, Tier-1 её не взял, модель ответила «Ну, нормальный мужик на связи» — голос не
сменился. Следующей репликой Шифу назвал голос по имени.

Реестр голосов — настоящий (``tts_voice_registry``), как в ходе на роботе.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.grammar import Tier1Command, match
from rob_box_dialog.session import SessionSnapshot
from rob_box_dialog_host import tts_voice_registry as registry

IDLE = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0)
DEFAULT = Tier1Command("set_voice", {"voice": kn.VOICE_DEFAULT_ARG})


def _voices(active):
    return registry.named_voices_for(active) + registry.named_voices_elsewhere(active)


PLAIN = [
    "робот говори нормальным мужиком",  # дословно из живого хода
    "говорит нормальным мужиком",  # STT путает окончание глагола
    "говори обычным человеком",
    "заговори нормальным роботом",
    "давай говори нормальным мужчиной",
    "разговаривай обычным парнем, пожалуйста",
]


@pytest.mark.parametrize("text", PLAIN)
@pytest.mark.parametrize("active", ["chimera", "minimax"])
def test_speak_as_a_plain_person_is_the_default_voice(active, text):
    assert match(text, IDLE, _voices(active)) == DEFAULT, text


NOT_A_VOICE = [
    "говори с нормальным мужиком",  # разговор с человеком
    "поговори со мной как с нормальным человеком",
    "расскажи про нормального мужика",
    "найди нормального мужика",  # нет речевого глагола и формы «кем»
    "говори как нормальный мужик",  # именительный падеж в таблицу не входит: решает модель
    "будь мужиком",
    "говори мужиком",  # признака «обычного» нет
]


@pytest.mark.parametrize("text", NOT_A_VOICE)
@pytest.mark.parametrize("active", ["chimera", "minimax"])
def test_other_phrases_do_not_change_the_voice(active, text):
    command = match(text, IDLE, _voices(active))
    assert command is None or command.kind != "set_voice", (text, command)


@pytest.mark.parametrize("text", ["говори нормально", "робот, говори как обычно", "разговаривай нормально, пожалуйста"])
def test_speak_normally_drops_the_pace_and_the_pitch_or_the_chimera(text):
    """«Говори нормально» — темп и тон (``prosody_normal``). У Химеры их нет, и просят вернуть обычный голос: живой робот
    27.12.2026, 14:45 UTC, ответил ею же «У этого голоса скорость не регулируется — речь не изменилась»."""
    assert match(text, IDLE, _voices("minimax")).kind == kn.PROSODY_NORMAL_KIND
    assert match(text, IDLE, _voices("chimera")) == DEFAULT


@pytest.mark.parametrize("text", ["говори с нормальной скоростью", "говори обычным тоном", "верни обычный темп речи"])
def test_the_named_pace_or_pitch_is_not_the_voice(text):
    """Назвали скорость или тон — речь о них, какой бы голос ни звучал."""
    assert {match(text, IDLE, _voices(active)).kind for active in ("minimax", "chimera")} == {kn.PROSODY_NORMAL_KIND}


def test_the_voice_word_path_is_unchanged():
    assert match("говори нормальным голосом", IDLE, _voices("chimera")) == DEFAULT
    assert match("верни свой обычный голос", IDLE, _voices("minimax")) == DEFAULT
