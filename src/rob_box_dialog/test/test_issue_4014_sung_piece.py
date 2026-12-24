"""«Сыграй X и спой»: название отделяет код, заказ идёт нотами, а не стишком (rob_box_project#4014).

Проверка 11.12.2026 на «сыграй Полёт валькирий и спой его»: ``choose_sing`` увёл реплику в живое пение, форма закрыла
``request_music``, робот пел своё под случайный бит, название никто не искал. Разбор - :mod:`rob_box_dialog.sung_piece`,
судит вторую просьбу по словам о вещи - :func:`rob_box_dialog.code_order.asks_more`.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.choir_ask import choir_asked
from rob_box_dialog.code_order import asks_more
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.sung_piece import SUNG_TAILS, sung_piece
from rob_box_dialog.turn import Answer, TurnEngine

NAMED = f"{kn.PLAY_ROUTE}:named"
LIVE = "live:song"
SAID = "Раскладываю «Калинка» на голоса."


# --- название без слов о пении ---


@pytest.mark.parametrize(
    "text, name",
    [
        ("сыграй полёт валькирий и спой его", "полет валькирий"),
        ("Робот, сыграй калинку и спой!", "калинку"),
        ("сыграй калинку и спой её женским голосом", "калинку"),
        ("сыграй калинку и спой эту же песню вслух", "калинку"),
        ("сыграй калинку и спой ее хором", "калинку"),
        ("можешь сыграть калинку и спеть?", "калинку"),
        ("сыграй нам, пожалуйста, песню калинка и спой её, робот", "калинка"),
        ("сыграй калинку, а ты спой", "калинку"),
        ("сыграй калинку, потом спой её", "калинку"),
        ("спой калинку и сыграй её", "калинку"),
        ("сыграй и спой калинку", "калинку"),
        ("спой и сыграй калинку", "калинку"),
        ("сыграй калинку на балалайке и спой", "калинку на балалайке"),
    ],
)
def test_the_name_is_cut_from_the_request_to_sing_it(text, name):
    piece = sung_piece(text)
    assert piece is not None and piece.name == name
    assert piece.order == f"сыграй {name}"
    assert piece.only_music


@pytest.mark.parametrize(
    "text, name",
    [
        ("сыграй расцветали яблони и груши и спой", "расцветали яблони и груши"),
        ("сыграй я и ты и спой", "я и ты"),
    ],
)
def test_the_name_keeps_its_own_and(text, name):
    """Мутация: резать всё до первого «и» - «расцветали яблони»."""
    assert sung_piece(text).name == name


@pytest.mark.parametrize(
    "text, name, voice",
    [
        (
            "сгенерируй Running Up That Hill на балалайке и гуслях и спой женским голосом молодой китаянки",
            "running up that hill на балалайке и гуслях",
            "женским голосом молодой китаянки",
        ),
        ("сыграй калинку и спой её женским голосом", "калинку", "женским голосом"),
        ("сыграй калинку и спой низким мужским голосом, пожалуйста", "калинку", "низким мужским голосом"),
        ("сыграй калинку и спой голосом старого пирата её", "калинку", "голосом старого пирата"),
        ("сыграй калинку и спой голосом Виктора Цоя", "калинку", "голосом виктора цоя"),
        ("сыграй калинку и спой голосом левитана", "калинку", "голосом левитана"),
        ("сыграй калинку и спой басом", "калинку", "басом"),
        ("сыграй калинку и спой с красивым вокалом под эту музыку", "калинку", "с красивым вокалом"),
        ("сыграй калинку и спой её хором детским голосом", "калинку", "детским голосом"),
        ("спой калинку женским голосом молодой китаянки и сыграй её", "калинку", "женским голосом молодой китаянки"),
        ("спой женским голосом и сыграй калинку", "калинку", "женским голосом"),
        ("сыграй и спой калинку голосом доброй бабушки", "калинку", "голосом доброй бабушки"),
        ("сыграй и спой женским голосом яблони и груши", "яблони и груши", "женским голосом"),
        ("сыграй и спой мне женским голосом яблони и груши", "яблони и груши", "женским голосом"),
        ("сыграй калинку и спой голосом", "калинку", ""),
        ("сыграй калинку и спой её с вокалом", "калинку", ""),
        ("сыграй калинку и спой", "калинку", ""),
    ],
)
def test_how_to_sing_is_not_a_part_of_the_name(text, name, voice):
    """Живой вброс 24.12.2026 14:40:52Z, первая фраза: «молодой китаянки» осталось чужой просьбой, ход ушёл модели.

    Мутация: искать «чьим голосом», когда вещь ещё не названа, - от «яблони и груши» осталось бы «груши».
    """
    piece = sung_piece(text)
    assert (piece.name, piece.voice) == (name, voice)


def test_the_verb_says_whether_only_music_is_asked():
    """«Включи свет и спой» - тоже глагол и «и спой»: вещь ли это, узнаёт хост в библиотеке."""
    light = sung_piece("включи свет и спой")
    assert (light.name, light.order, light.only_music) == ("свет", "включи свет", False)
    cover = sung_piece("сгенерируй running up that hill и спой женским голосом")
    assert (cover.name, cover.order, cover.only_music) == ("running up that hill", "сыграй running up that hill", True)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "спой",
        "и спой",
        "сыграй калинку",
        "спой калинку",
        "сыграй и спой",
        "сыграй и спой её",
        "сыграй калинку, но не пой",
        "сыграй калинку и спой катюшу",
        "сыграй калинку и спой погромче",
        "сыграй калинку и спой женским голосом катюшу",
        "сыграй калинку и спой женским голосом включи мигалки",
        "сыграй калинку и спой женским голосом и включи мигалку",
        "сыграй калинку и спой голосом молодой китаянки и поезжай на кухню",
        "сыграй калинку и спой женским голосом иди сюда",
        "сыграй калинку и спой женским голосом погромче",
        "сыграй калинку и спой, а потом включи мигалку",
        "спой калинку и включи свет",
        "сыграй пой ласточка пой",
        "сыграй что-нибудь и спой",
        "сыграй музыку и спой",
        "сыграй свою любимую песню и спой",
        "сыграй песню для мамы и спой",
        "сыграй песню про кота и спой",
        "сочини песню и спой",
        "сделай песню и спой её",
        "расскажи сказку и спой",
    ],
)
def test_another_request_is_not_cut(text):
    """Просят другое, что-то ещё или вещь не названа - решают прежние пути."""
    assert sung_piece(text) is None


def test_a_long_tail_goes_before_its_part():
    """Иначе от «эту же песню» осталось бы «же песню», и заказ ушёл бы модели."""
    for at, form in enumerate(SUNG_TAILS):
        assert not [short for short in SUNG_TAILS[:at] if f" {short} " in f" {form} "], form


# --- вторая просьба ---


@pytest.mark.parametrize(
    "text, more",
    [
        ("сыграй полёт валькирий и спой его", False),
        ("сыграй калинку и спой её женским голосом", False),
        ("сыграй калинку и спой женским голосом молодой китаянки", False),
        ("сыграй калинку и спой её хором", False),
        ("сыграй калинку погромче и спой", True),
        ("сыграй калинку, включи мигалку и спой", True),
        ("включи свет, сыграй калинку и спой", True),
        ("сыграй калинку и спой, а потом включи мигалку", True),
        ("сыграй калинку и спой катюшу", True),
        ("сыграй калинку и спой женским голосом и включи мигалку", True),
    ],
)
def test_to_sing_the_same_piece_is_not_a_second_request(text, more):
    """Мутация: судить по всей реплике - «спой» и «голосом» снова отдают заказ модели."""
    assert asks_more(text) is more


# --- ход целиком ---


class _Ports:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([tool.name for tool in tools])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [(call.tool, dict(call.args)) for call in actions]
        return [
            ActionResult(
                f"{turn_id}/{at}",
                snapshot.epoch,
                snapshot.agent,
                call.tool,
                kn.TOOL_CLASSES[call.tool],
                "done",
                None,
                {"source_message": SAID},
            )
            for at, call in enumerate(actions)
        ]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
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


def _turn(ports, text, route):
    engine = TurnEngine(
        Session("personality", owners=OWNERS),
        ports,
        system_prompt="Ты робот.",
        sing=lambda text, recent, playing: route,
    )
    return asyncio.run(engine.run(Addressed(text, VOICE)))


@pytest.mark.parametrize(
    "text, route",
    [
        ("робот сыграй полёт валькирий и спой его", NAMED),
        ("робот сыграй калинку и спой её женским голосом", NAMED),
        ("сгенерируй running up that hill на балалайке и спой женским голосом молодой китаянки", NAMED),
        ("робот сыграй калинку и спой её хором", LIVE),
    ],
)
def test_the_order_is_built_without_the_model(text, route):
    """Заказ несёт слова человека целиком: петь ли хором, решает тул."""
    ports = _Ports()
    done = _turn(ports, text, route)
    assert ports.asked == []
    assert ports.executed == [("request_music", {"intent": "melody", "text": text})]
    assert ports.said == [SAID]
    assert (done.llm_calls, done.reason) == (0, "code_order")


def test_a_second_piece_goes_to_the_model():
    text = "робот сыграй калинку и спой катюшу"
    ports = _Ports([Answer(Command(actions=(ToolCall("request_music", {"intent": "melody", "text": "калинка"}),)))])
    done = _turn(ports, text, NAMED)
    assert len(ports.asked) == 1 and done.llm_calls == 1


def test_the_choir_words_stay_a_choir_request():
    assert choir_asked("сыграй калинку и спой её хором")
    assert not choir_asked("сыграй калинку и спой её")
