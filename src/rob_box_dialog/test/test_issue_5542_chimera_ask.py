"""Просьба голосом Химеры (rob_box_project#5542): поёт ею хор, говорит она сама, «про химеру» — тема.

До 27.12.2026 «спой химерой калинку» и «скажи химерой привет» требовали от ``chimera_perform`` пения и речи, которых в
поставке нет, и робот отвечал «Это Химера сейчас не умеет». Туда же уходила «спой песню про химеру».
"""

import asyncio
from dataclasses import replace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.cast import Role
from rob_box_dialog.chimera_ask import chimera_order, chimera_voice
from rob_box_dialog.choir_ask import choir_asked, choir_name, choir_new
from rob_box_dialog.command import Command, Performance
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.plan.perform import PerformBlock
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, asked_voice, says_as_chimera, user_text

MALE, FEMALE, CHILD = (kn.CHIMERA_VOICES[body] for body in ("male", "female", "child"))
#: Реестр хоста робота: звучит MiniMax, голоса Химеры — ссылками на другого провайдера.
ROBOT_VOICES = (("Russian_ReliableMan", "Надёжный мужик"), (f"chimera:{MALE}", "Химера"))


@pytest.mark.parametrize("route", ["", "live:song", "generate:robot_song:V6", "play:named"])
@pytest.mark.parametrize("text, name", [
    ("Робот, спой химерой калинку", "калинку"), ("спой калинку голосом химеры", "калинку"),
    ("спой голосом детской химеры катюшу", "катюшу"), ("химера, спой калинку", "калинку"),
    ("спой химерой женской подмосковные вечера", "подмосковные вечера"), ("пусть химера споёт катюшу", "катюшу"),
    ("спой калинку хором химер", "калинку"), ("сыграй химерой калинку", "калинку"),
    ("спой химеры калинку", "калинку"),  # так слышит распознаватель
    ("спой химерой песню про енота", "про енота"), ("спой химерой", ""), ("робот, спой нам химерой что-нибудь", ""),
])
def test_singing_by_chimera_is_the_choir(text, name, route):
    assert choir_asked(text) and choir_name(text) == name
    assert kn.sing_family(route, text=text) == "choir"


def test_a_new_song_by_chimera_is_composed_like_for_the_choir():
    assert choir_new("придумай песню про кота и спой химерой") == "про кота"


@pytest.mark.parametrize("text, voice, order", [
    ("Робот, скажи химерой привет", MALE, "Робот, скажи привет"),
    ("скажи голосом детской химеры доброе утро", CHILD, "скажи доброе утро"),
    ("скажи химерой женской, что всё готово", FEMALE, "скажи что всё готово"),
    ("химера, расскажи анекдот", MALE, "расскажи анекдот"),
    ("пусть химера скажет привет всем", MALE, "скажи привет всем"),
    ("расскажи химерой про химеру", MALE, "расскажи про химеру"),
    ("поздравь химерой Машу с днём рождения", MALE, "поздравь Машу с днём рождения"),
])
def test_what_chimera_says_is_an_ordinary_turn_in_her_voice(text, voice, order):
    """Голос выбирает код, а модель имени Химеры не видит: принимала его за тему."""
    assert chimera_voice(text) == voice and chimera_order(text) == order
    assert kn.sing_family("", text=text) == "" and not choir_asked(text)


@pytest.mark.parametrize("text", [
    "расскажи про химеру", "что такое химера", "покажи химеру", "расскажи сказку о химере", "он был химерой",
    "не пой химерой", "хватит петь химерой", "что ты умеешь химерой", "как ты поёшь химерой",
    "говори химерой", "говори химерой детским", "ты говоришь химерой?", "переключись на химеру", "",  # голос робота
])
def test_chimera_is_named_but_nothing_is_asked_of_her(text):
    assert not chimera_voice(text) and chimera_order(text) == text
    assert not choir_asked(text) and kn.sing_family("", text=text) == ""


def test_a_song_about_chimera_is_sung_as_any_other():
    assert kn.sing_family("live:song", text="спой песню про химеру") == "live"
    assert kn.sing_family("live:song", text="спой про химеру хором") == "choir"
    assert choir_name("спой про химеру хором") == "про химеру"


def test_the_cries_of_her_beasts_stay_in_the_slice():
    """«Покажи химеру» формы не выбирает, но крики зверей модель видит."""
    snapshot = Session("personality", owners=OWNERS).snapshot
    assert kn.CHIMERA_TOOL in {tool.name for tool in available_tools(snapshot, text="Робот, покажи химеру")}


class _Ports:
    """Порты хода: что сказано и каким голосом, что показали модели."""

    def __init__(self, answer):
        self.answer, self.said, self.shown = answer, [], []

    async def ask(self, messages, tools, timeout_s):
        self.shown.append(str(messages[-1]["content"]))
        return self.answer

    async def execute(self, actions, snapshot, turn_id):
        return []

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append((text, voice))
        return "sp"

    def __getattr__(self, name):
        if name in ("stage", "cancel_speech", "intent"):
            return lambda *args, **kwargs: None
        raise AttributeError(name)


def _heard(text, voices):
    ports = _Ports(Answer(Command(speech="Привет!"), "deepseek"))
    engine = TurnEngine(Session("personality", owners=OWNERS), ports, system_prompt="Ты робот.", voices=lambda: voices)
    asyncio.run(engine.run(Addressed(text, VOICE)))
    return ports


def test_the_reply_sounds_in_her_voice_and_the_voice_of_the_robot_stays():
    ports = _heard("Робот, скажи химерой привет", ROBOT_VOICES)
    assert ports.said == [("Привет!", MALE)]
    assert ports.shown[0].endswith("скажи привет")
    assert _heard("Робот, скажи привет", ROBOT_VOICES).said == [("Привет!", None)]


@pytest.mark.parametrize("voices", [(), ROBOT_VOICES[:1]])
def test_a_product_without_her_voices_leaves_her_to_the_model(voices):
    """У колонки голосов Химеры в реестре нет: ею говорит её тул, и звать его модели - имя она видит."""
    ports = _heard("Робот, скажи химерой привет", voices)
    assert ports.said == [("Привет!", None)] and ports.shown[0].endswith("Робот, скажи химерой привет")
    rap = Command(perform=Performance(kind="rap", segments=("Раз.", "Два."), backing="none"))
    assert asked_voice(rap, "зачитай рэп химерой", voices) == rap


def test_the_chat_is_answered_in_writing():
    """Голос реплики в чате стал бы подписью «кто говорит», поэтому там его нет, а модель видит просьбу целиком."""
    said = Command(speech="Привет!")
    assert says_as_chimera(said, "скажи химерой привет", ROBOT_VOICES, kn.TEXT_CHANNEL_AGENT) == said
    asked = _Turn("t1", 0, "скажи химерой привет", SOURCE_TELEGRAM, deadline=None)
    assert user_text(asked, ROBOT_VOICES) == "скажи химерой привет"
    rap = _Turn("t2", 0, "зачитай рэп химерой про кота", SOURCE_TELEGRAM, deadline=None)  # рэп и из чата звучит вслух
    assert user_text(rap, ROBOT_VOICES) == "зачитай рэп про кота"


def test_a_poem_by_chimera_is_read_by_her_and_the_roles_of_a_tale_stay():
    poem = Command(perform=Performance(kind="poem", segments=("Раз.", "Два."), backing="none"))
    assert asked_voice(poem, "расскажи стих химерой", ROBOT_VOICES).perform.voice_per_segment == (MALE, MALE)
    tale = Performance(kind="tale", segments=("Жил кот.",), backing="none", voice_per_segment=("alena",))
    roles = Command(perform=tale)
    assert asked_voice(roles, "расскажи сказку химерой", ROBOT_VOICES) == roles


#: Тот же реестр со всеми её телами, как на роботе.
ALL_BODIES = (*ROBOT_VOICES, (f"chimera:{FEMALE}", "Химера женская"), (f"chimera:{CHILD}", "Химера детская"))
#: Сказка живого робота 27.12.2026, 14:41 UTC: рассказчик, енот и сова; голоса ролям код дал из каталога MiniMax.
RACCOON = Performance(
    kind="tale", segments=("Жил в лесу енот Тимоша.", "Ух ты, радио!", "Угу, оно говорит.", "Так и слушали."),
    cast=(Role("Енот", "male"), Role("Сова", "female")), role_per_segment=("", "Енот", "Сова", ""),
    voice_per_segment=("", "Russian_ReliableMan", "Russian_BrightHeroine", ""), backing="none")


@pytest.mark.parametrize("text, voices", [
    ("Робот, расскажи химерой сказку про енота", (MALE, CHILD, FEMALE, MALE)),
    ("Робот, расскажи голосом детской химеры сказку", (CHILD, MALE, FEMALE, CHILD)),
    ("Робот, расскажи химерой женской сказку", (FEMALE, MALE, CHILD, FEMALE)),
])
def test_a_tale_by_chimera_is_told_in_her_own_voices(text, voices):
    """Рассказывает она, героям — другие её тела: на роботе рассказчиком оставался обычный голос."""
    assert asked_voice(Command(perform=RACCOON), text, ALL_BODIES).perform.voice_per_segment == voices
    assert asked_voice(Command(perform=RACCOON), "Робот, расскажи сказку", ALL_BODIES).perform is RACCOON


def test_heroes_beyond_her_bodies_speak_in_the_voice_of_the_teller():
    crowd = replace(RACCOON, segments=("Раз.", "Два.", "Три.", "Четыре."),
                    cast=tuple(Role(name, "male") for name in ("Енот", "Волк", "Лис")),
                    role_per_segment=("", "Енот", "Волк", "Лис"), voice_per_segment=("", "a", "b", "c"))
    told = asked_voice(Command(perform=crowd), "расскажи химерой сказку", ALL_BODIES).perform.voice_per_segment
    assert told[0] == told[3] == MALE and set(told[1:3]) == {CHILD, FEMALE}


def test_an_edit_of_the_tale_keeps_the_heroes_and_the_teller():
    """Правка идущей сказки героев не перекрашивает; просьбу о Химере в ней не повторяют, а рассказчик остаётся."""
    edit = replace(RACCOON, voice_per_segment=("", CHILD, FEMALE, ""))
    asked = asked_voice(Command(perform=edit, edit_pending=True), "химерой женской расскажи", ALL_BODIES).perform
    assert asked.voice_per_segment == (FEMALE, CHILD, FEMALE, FEMALE)
    block = PerformBlock(asked_voice(Command(perform=RACCOON), "расскажи химерой сказку", ALL_BODIES).perform, "b",
                         log=lambda _: None)
    block.start(0.0)
    block.edit(replace(RACCOON, from_segment=3, segments=("Пришёл волк.", "Беги!"), role_per_segment=("", "Енот"),
                       voice_per_segment=("", CHILD)), 0.0)
    assert [line.voice for line in block.lines.lines if line.no and line.state == "pending"][-2:] == [MALE, CHILD]


def test_a_song_in_the_asked_voice_is_edited_in_the_same_voice():
    """«Спой голосом Алисы» — и правка куплета её же голосом, а не голосом робота."""
    song = Performance(kind="song", segments=("Раз.", "Два.", "Три."), backing="none", voice_per_segment=("alice",) * 3)
    block = PerformBlock(song, "b", log=lambda _: None)
    block.start(0.0)
    block.edit(Performance(kind="song", segments=("Иначе.",), backing="none", from_segment=3), 0.0)
    assert [line.voice for line in block.lines.lines if line.text == "Иначе."] == ["alice"]
