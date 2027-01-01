"""Живой снимок с камеры в чат: «пришли фото», «покажи, что видишь», «когда кто-нибудь придёт, пришли фото» (ADR-0182).

Кадр берёт и отправляет бот, здесь - что решает ядро: когда модель видит тул, что уходит в чат и чему из слов робота верить.
Модели нет: ответы - заготовки, тул отвечает как у робота.
"""

import asyncio
import json

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import action_chain, tools_view
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.agents import agent_spec, tools_for
from rob_box_dialog.chats import PHOTO_KIND, ChatPorts
from rob_box_dialog.command import Command, Form, Invalid, ToolCall, parse, validate
from rob_box_dialog.execute import ActionResult
from rob_box_dialog.later import Due, due_turn
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import phrase_from_result
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, carried_groups, settle
from rob_box_dialog.words import done_claims
from stop_stand import Ports, engine_for, words

PHOTO, LOOK, TRIP = kn.CAMERA_PHOTO_TOOL, "get_perception_context", "navigate_to_waypoint"
SNAPSHOT = {"id": "front", "photo_id": "front", "photo_kind": kn.CAMERA_PHOTO_KIND, "caption": "Фронтальная камера"}
CHAT = kn.TEXT_CHANNEL_AGENT


def offered(text, agent=CHAT, **more):
    snapshot = Session(agent, owners=OWNERS).snapshot
    return [tool.name for tool in tools_view.available_tools(snapshot, agent=agent, text=text, **more)]


def calls(*tools, speech=None):
    rows = [{"tool": tool, "args": args} for tool, args in tools]
    return Answer(parse({"speech": speech, "actions": rows}), "stub")


class CameraPorts(Ports):
    """Тул снимка отвечает как у робота, порядок вызовов - в ``called``."""

    def __init__(self, answers):
        super().__init__(answers)
        self.called = []

    async def execute(self, actions, snapshot, turn_id):
        self.called += [call.tool for call in actions]
        done = await super().execute(actions, snapshot, turn_id)
        return [ActionResult(one.turn_id, one.epoch, one.agent, one.tool, one.cls, "done", None, SNAPSHOT) if one.tool == PHOTO else one
                for one in done]


def chat(ports, *turns):
    """Реплики чата (или дела на потом) в одном движке: что ушло в чат - ``(вид, текст)``."""
    sent = []

    async def main():
        robot = ChatPorts(ports, 7, lambda ref, text, speech_id, **more: sent.append((more.get("kind", ""), text)), lambda line: None)
        engine = engine_for(robot, Session(CHAT, owners=OWNERS))
        for turn in turns:
            await engine.run(due_turn(turn) if isinstance(turn, Due) else Addressed(turn, SOURCE_TELEGRAM))
            await settle(engine)

    asyncio.run(main())
    return [(kind, json.loads(text) if kind == PHOTO_KIND else text) for kind, text in sent if kind in ("", PHOTO_KIND)]


# --- тул -------------------------------------------------------------------------------------------------------------


def test_who_may_ask_for_a_photo():
    """Из чата снимок приходит туда же, вслух - хозяину."""
    schema = get_tool(PHOTO)
    assert schema.telegram_visible and schema.llm_visible and not schema.operator_visible and schema.read_only
    assert all(PHOTO in tools_for(agent_spec(agent), OWNERS) for agent in (CHAT, "personality"))
    assert owner_of(PHOTO) == "perception" and PHOTO in kn.PHOTO_TOOLS and kn.CAMERA_PHOTO_KIND in kn.PHOTO_KINDS


# --- когда модель его видит ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "пришли фото", "сфоткай и скинь", "сфотографируй, кто там", "пришли фото с потолочной камеры", "покажи, что видишь", "покажи комнату",
    "что там дома? покажи", "дай картинку с камеры", "пришли фото Маши", "когда кто-нибудь придёт, пришли мне фото",
    "включи музыку и пришли фото", "поезжай на кухню и пришли фото", "каждый час присылай фото",
])
def test_words_about_a_photo_show_the_tool(text):
    names = offered(text)
    assert PHOTO in names and LOOK in names, "«и скажи, кто там» - рядом со снимком взгляд"


@pytest.mark.parametrize("text", [
    "покажи fff371fe", "склей фото Маши и Кати", "найди похожих на это фото", "покажи CPU", "покажи анимацию радости", "как дела?",
    "пришли последнюю песню", "покажи лица", "какой hz у камеры",
])
def test_other_requests_do_not(text):
    assert PHOTO not in offered(text)


def test_a_trip_and_a_photo_fit_together():
    """Тулы движения занимают срез почти целиком: снимок стоит раньше остальных групп."""
    names = offered("поезжай на кухню и пришли фото")
    assert TRIP in names and PHOTO in names and len(names) <= kn.TOOLS_VISIBLE_MAX


def test_once_more_needs_no_word_about_a_photo():
    assert carried_groups([PHOTO]) == (kn.CAMERA_GROUP,) and carried_groups(["get_current_time"]) == ()
    assert PHOTO in offered("а сейчас?", carry=(kn.CAMERA_GROUP,)) and PHOTO not in offered("а сейчас?")


@pytest.mark.parametrize("text, seen", [("сфотографируй меня", True), ("сфоткай нас и пришли мне в телеграм", True),
                                        ("покажи, как ты радуешься", False), ("расскажи анекдот", False)])
def test_the_voice_is_offered_it_by_the_same_words(text, seen):
    assert (PHOTO in offered(text, agent="personality")) is seen


# --- ход чата --------------------------------------------------------------------------------------------------------


def test_the_photo_goes_to_the_chat_and_is_the_whole_answer():
    """Снимок с подписью - сам ответ: ни «Готово», ни второго вызова модели."""
    ports = CameraPorts([calls((PHOTO, {"camera": "front"}))])
    assert chat(ports, "пришли фото") == [(PHOTO_KIND, {"id": "front", "caption": "Фронтальная камера", "kind": "camera"})]
    assert len(ports.asked) == 1
    assert phrase_from_result(ActionResult("t/0", 0, CHAT, PHOTO, kn.TOOL_CLASSES[PHOTO], "done", None, SNAPSHOT)) is None


def test_a_photo_and_what_is_on_it():
    ports = CameraPorts([calls((PHOTO, {}), (LOOK, {})), words("Передо мной один человек.")])
    sent = chat(ports, "пришли фото и скажи, кто перед тобой")
    assert [kind for kind, _ in sent] == [PHOTO_KIND, ""] and sent[-1][1] == "Передо мной один человек."


def test_the_photo_of_this_turn_is_on_its_way():
    """«Отправляю снимок» по данным взгляда - правда: снимок ушёл прошлой командой хода. Код считал это словами без тула и говорил
    «ответ не сложился» - 2 хода из 12 (сухой стенд 28.12.2026)."""
    ports = CameraPorts([calls((PHOTO, {}), (LOOK, {})), words("Отправляю снимок. Передо мной один человек.")])
    assert chat(ports, "покажи, что видишь")[-1] == ("", "Отправляю снимок. Передо мной один человек.")
    assert len(ports.asked) == 2


def test_the_same_photo_goes_once():
    """После взгляда модель зовёт тул снова, уже с камерой по умолчанию."""
    again = calls((PHOTO, {"camera": "front", "people": True}), speech="Передо мной один человек.")
    sent = chat(CameraPorts([calls((PHOTO, {}), (LOOK, {})), again]), "покажи, что видишь")
    assert [kind for kind, _ in sent] == [PHOTO_KIND, ""]
    other = calls((PHOTO, {"camera": "ceiling"}))
    assert [kind for kind, _ in chat(CameraPorts([calls((PHOTO, {}), (LOOK, {})), other]), "покажи, что видишь")] == [PHOTO_KIND] * 2


def test_a_photo_alone_does_not_tell_a_joke():
    """Просили и рассказать: одно фото - половина ответа, модель повторяет со словами."""
    checked = validate(calls((PHOTO, {})).result, [PHOTO], Session(CHAT, owners=OWNERS).snapshot, form=Form(needs_speech=True))
    assert isinstance(checked, Invalid) and checked.reason == kn.VIOLATION_SPEECH_ASKED
    assert tools_view.speech_asked("пришли фото и расскажи анекдот") and not tools_view.speech_asked("пришли фото")


def test_the_joke_is_asked_for_once_more():
    """Мост отбил одно фото: чат ждёт слов так же, как человек у робота, - модель зовут ещё раз."""
    alone = Answer(Invalid(kn.VIOLATION_SPEECH_ASKED, salvage=(ToolCall(PHOTO, {}),)))
    ports = CameraPorts([alone, calls((PHOTO, {}), speech="Встречаются два робота…")])
    sent = chat(ports, "пришли фото и расскажи анекдот")
    assert ports.called == [PHOTO] and ("", "Встречаются два робота…") in sent and len(sent) == 2


@pytest.mark.parametrize("answer", [
    calls((PHOTO, {}), speech="Встречаются два робота…"),
    calls((PHOTO, {}), (kn.ALOUD_TOOL, {"text": "Встречаются два робота…"})),
])
def test_a_joke_beside_the_photo_is_not_lost(answer):
    """Сухой стенд 28.12.2026: анекдот модель клала и в ``say_aloud``. Вслух не просили - слова идут в чат."""
    sent = chat(CameraPorts([answer]), "пришли фото и расскажи анекдот")
    assert sorted(kind for kind, _ in sent) == ["", PHOTO_KIND] and ("", "Встречаются два робота…") in sent


def test_go_there_first_and_then_shoot():
    """«Съезди в столовую и пришли фото»: снимок - шаг после поездки, а не рядом с ней."""
    trip, photo = ToolCall(TRIP, {"waypoint": "столовая"}), ToolCall(PHOTO, {"camera": "front"})
    assert action_chain.runs_as_chain((trip, photo))
    assert action_chain.code_plan(action_chain.chain_of((trip, photo))) == "Еду: столовая. Делаю: снимок."
    ports = CameraPorts([calls((TRIP, dict(trip.args)), (PHOTO, dict(photo.args)), speech="Еду в столовую, пришлю фото оттуда.")])
    sent = chat(ports, "съезди в столовую и пришли фото оттуда")
    assert ports.called == [TRIP, PHOTO] and ("", "Еду в столовую, пришлю фото оттуда.") in sent
    assert [text["id"] for kind, text in sent if kind == PHOTO_KIND] == ["front"]


@pytest.mark.parametrize("text, shot", [
    ("съезди в столовую и пришли фото", True), ("съезди в столовую и сфоткай, что там", True), ("съезди в столовую", False),
    ("съезди в столовую, фото не надо", False), ("съезди в столовую к камере", False),
])
def test_a_photo_the_model_forgot_is_taken_at_the_end_of_the_way(text, shot):
    """«Найди, где пищит, и пришли фото»: поехать модель не забывает, а снять - раз из девяти (живая проба 01.01.2027)."""
    ports = CameraPorts([calls((TRIP, {"waypoint": "столовая"}))])
    sent = chat(ports, text)
    assert ports.called == [TRIP] + [PHOTO] * shot and [kind for kind, _ in sent].count(PHOTO_KIND) == shot


@pytest.mark.parametrize("text, photos", [("покажи, что видишь", 1), ("что ты видишь?", 0), ("кто перед тобой?", 0)])
def test_show_me_what_you_see_is_a_photo(text, photos):
    """Модель посмотрела и пересказала, а просили показать: снимок добавляет код - один раз."""
    ports = CameraPorts([calls((LOOK, {})), calls((LOOK, {})), words("Передо мной один человек.")])
    sent = chat(ports, text)
    assert [kind for kind, _ in sent].count(PHOTO_KIND) == photos and sent[-1] == ("", "Передо мной один человек.")


# --- вслух -----------------------------------------------------------------------------------------------------------


def test_nobody_to_send_it_to_is_said_in_the_words_of_the_tool():
    refused = ActionResult("t/0", 0, "personality", PHOTO, kn.TOOL_CLASSES[PHOTO], "rejected", "photo_no_bot", {"summary": "Слать некуда."})
    assert phrase_from_result(refused).text == "Слать некуда."


@pytest.mark.parametrize("text, heard", [("Робот, сфотографируй нас", []), ("Робот, сфотографируй нас и расскажи анекдот", ["Снимаю!"])])
def test_aloud_the_tool_speaks_and_not_the_model(text, heard):
    """«Улыбнитесь! Три, два, один!» говорит тул до снимка; слова модели легли бы после. Просили рассказать - они остаются."""
    ports = CameraPorts([calls((PHOTO, {"people": True}), speech="Снимаю!")])

    async def main():
        engine = engine_for(ports, Session("personality", owners=OWNERS))
        await engine.run(Addressed(text, VOICE))
        await settle(engine)

    asyncio.run(main())
    assert ports.called == [PHOTO] and [row[1] for row in ports.log if row[0] == "say"] == heard


# --- «пришлю фото»: обещание, дело и предложение ---------------------------------------------------------------------


@pytest.mark.parametrize("text, claimed", [
    ("Сейчас пришлю фото.", True), ("Секунду, смотрю в камеру и делаю снимок.", True), ("Сфотографирую и пришлю.", True),
    ("Пришлю фото, когда кто-нибудь придёт.", True),
    ("Хочешь, пришлю фото?", False), ("Могу: скажи — и пришлю фото.", False), ("Прислать фото?", False), ("Пришлю ссылку.", False),
    ("Сделаю погромче и сниму паузу.", False), ("Не пришлю фото без разрешения.", False),
])
def test_a_promise_of_a_photo_is_not_an_offer(text, claimed):
    assert done_claims(text) == (("photo_send",) if claimed else ())


@pytest.mark.parametrize("speech, tools, kept", [
    ("Сейчас пришлю фото.", (), False),
    ("Сейчас пришлю фото.", (PHOTO,), True),
    ("Пришлю фото, когда кто-нибудь придёт.", (kn.LATER_TOOL,), True),
    ("Еду в столовую, пришлю фото оттуда.", (TRIP, PHOTO), True),
    ("Еду в столовую, пришлю фото оттуда.", (TRIP, "request_music"), False),
])
def test_a_promise_needs_its_tool(speech, tools, kept):
    """Планом до шагов вереницы «пришлю фото» законно, если снимок в ней есть."""
    args = {TRIP: {"waypoint": "столовая"}, kn.LATER_TOOL: {"do": "act", "when": "когда кто-нибудь придёт", "what": "пришли фото"},
            "request_music": {"intent": "track", "text": "джаз"}}
    command = Command(speech=speech, actions=tuple(ToolCall(tool, args.get(tool, {})) for tool in tools))
    checked = validate(command, tools, Session(CHAT, owners=OWNERS).snapshot)
    assert isinstance(checked, Command) if kept else isinstance(checked, Invalid) and checked.reason == kn.VIOLATION_DONE_CLAIM


# --- дела на потом ---------------------------------------------------------------------------------------------------

MASHA = Due("act", "пришли её фото", chat="telegram:7", asked_at="в 15:20", met="Маша")


def test_the_one_who_came_is_shot_and_not_looked_up():
    """Маша перед камерой, а рядом с пультом по лицам модель искала её имя в базе - 8 раз из 8 (сухой стенд 28.12.2026)."""
    ports = CameraPorts([calls((PHOTO, {}))])
    assert [kind for kind, _ in chat(ports, MASHA)] == [PHOTO_KIND]
    assert PHOTO in ports.asked[0][1] and not set(kn.TOOL_GROUPS[kn.FACES_GROUP].tools) & set(ports.asked[0][1])


def test_an_hour_later_the_faces_are_at_hand():
    ports = CameraPorts([calls((PHOTO, {}))])
    chat(ports, MASHA._replace(met="", text="пришли фото Маши"))
    assert kn.PHOTO_TOOL in ports.asked[0][1]


def test_words_to_the_one_who_came_do_not_go_to_the_chat():
    aloud = (kn.ALOUD_TOOL, {"text": "Маша, сейчас я тебя сфотографирую!"})
    assert [kind for kind, _ in chat(CameraPorts([calls((PHOTO, {}), aloud)]), MASHA)] == [PHOTO_KIND]
