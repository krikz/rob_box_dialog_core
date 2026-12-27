"""Предметы карты в ходе (rob_box_project#4369, ADR-0169 §2.7): поездка к предмету, вопрос «к какому?», кличка.

Фразу об исходе строит тул робота из данных слоя (``summary``) - ядро говорит её как есть; без неё - фраза класса.
Поездка к предмету - цель Nav2: итог через минуты, как у поездки к точке (rob_box_project#5632). Несколько предметов с
одним словом - вопрос «К какому ехать?»: не беда и не конец просьбы, ответ «к тому, что у окна» - ход и без «робот».
Снимок предмета («покажи Барсика») уходит в чат Telegram отдельным выводом, как снимок лица (#4469).

LLM нет: ответы модели - заготовки, владельцы тулов - заглушки. В каталоге пакета тулы голоса скрыты (видимость - данные
робота), здесь они видны.
"""

import asyncio
import json
from unittest.mock import patch

import pytest

from rob_box_core.tool_catalog import get_tool, telegram_visible_tools
from rob_box_dialog import action_chain, ask_reply, phrases, respond, tools_view, trip_ask
from rob_box_dialog import knowledge as kn
from rob_box_dialog import turn as turn_module
from rob_box_dialog.address import ASK_REPLY, SOURCE_TELEGRAM, VOICE, Addressed, decide_in_session
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.chats import PHOTO_KIND, ChatPorts
from rob_box_dialog.command import HINTS, ToolCall, parse
from rob_box_dialog.execute import ActionRequest, wait_s
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, settle, trip_view
from robot_wake_fixture import ROBOT_WAKE  # noqa: E402 - тестовый профиль робота
from stop_stand import Ports, engine_for, words  # noqa: E402
from test_issue_5632_long_trips import Ports as TripPorts  # noqa: E402
from test_issue_5632_long_trips import _answer, _engine, _on_the_way, _texts, short_window  # noqa: E402,F401

ITEMS, GO, NAME = kn.MAP_ITEMS_TOOL, kn.MAP_ITEM_TRIP_TOOL, kn.MAP_ITEM_NAME_TOOL
PHOTO = kn.MAP_ITEM_PHOTO_TOOL
#: Тулы предметов, что робот даёт и голосу: снимок - только чату.
SPOKEN = tuple(tool for tool in kn.MAP_ITEM_TOOLS if tool != PHOTO)
ARRIVED = "Подъехал к предмету «диван Барсик»."
WHICH = "Знаю несколько таких предметов: диван Барсик, диван Пушок. К какому ехать?"
WHICH_TO_NAME = "Знаю несколько таких предметов: диван Барсик, диван Пушок. Какой назвать?"
WHICH_TO_SHOW = "Знаю несколько таких предметов: диван Барсик, диван Пушок. Какой показать?"
#: Предмет карты: id слоя, под ним и снимок.
SOFA = "3f1c8a52-7d0e-4b6a-9c11-52d0e8a7f3b4"
SNAPSHOT = {"id": SOFA, "photo_id": SOFA, "photo_kind": "map_item", "caption": "диван Барсик: рыжая обивка"}


@pytest.fixture
def visible(monkeypatch):
    """Тулы предметов видны агенту, как у робота."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for", lambda spec, owners=None, known=tools_for:
                            (*known(spec, owners), *SPOKEN))


def told(tool, status, reason=None, **data):
    return ActionResult("t1/0", 0, "personality", tool, kn.TOOL_CLASSES[tool], status, reason, data)


def phrase(result):
    said = respond.phrase_from_result(result)
    return None if said is None else said.text


# --- контракт с тулами робота ---------------------------------------------------------------------


def test_the_tools_and_the_reason_are_what_the_robot_calls_them():
    """Имена и причина - контракт с ``rob_box_mcp_tools`` робота: его тест сверяет их со своей стороны."""
    assert (ITEMS, GO, NAME, PHOTO) == ("map_items", "go_to_map_item", "rename_map_item", "map_item_photo")
    assert kn.MAP_ITEM_SEVERAL == "several" and kn.MAP_ITEM_ARG == "target"
    assert [kn.TOOL_CLASSES[tool] for tool in (ITEMS, PHOTO, NAME, GO)] == [
        "query", "query", "action.local", "action.motion"]
    assert {owner_of(tool) for tool in kn.MAP_ITEM_TOOLS} == {"navigation"}
    assert get_tool(GO).parameters["required"] == ["target"] and "near" in get_tool(GO).parameters["properties"]
    assert get_tool(NAME).parameters["required"] == ["new_name"]
    assert not any(get_tool(tool).llm_visible for tool in kn.MAP_ITEM_TOOLS), "открывает их каталог робота"


def test_the_photo_of_an_item_is_a_tool_of_the_chat_only():
    """Голосу и ТАРС снимок не даётся: картинку несёт только чат Telegram."""
    schema = get_tool(PHOTO)
    assert schema.parameters["required"] == ["target"] and set(schema.parameters["properties"]) == {"target", "near"}
    assert schema.telegram_visible and not schema.llm_visible and not schema.operator_visible and schema.read_only
    assert [tool.name for tool in telegram_visible_tools() if tool.name in kn.MAP_ITEM_TOOLS] == [PHOTO]
    assert PHOTO in kn.PHOTO_TOOLS and kn.ITEM_PHOTO_KIND == "map_item" and kn.ITEM_PHOTO_KIND in kn.PHOTO_KINDS


def test_the_trip_to_an_item_is_a_trip_everywhere(monkeypatch):
    """Ходы, вереницы, стоп, обещание и вопрос «Поехать: …?» знают поездку к предмету, как поездку к точке."""
    monkeypatch.undo()  # числа прода, а не окно тестов
    for table in (kn.MOTION_TOOLS, kn.LATE_SPOKEN_TOOLS, kn.TRIP_ASK_TOOLS, kn.CHAIN_TRIP_TOOLS,
                  kn.CHAIN_PLAN_HOLD_TOOLS, kn.TRIP_REPLACES_STOP):
        assert GO in table
    assert wait_s(GO, "action.motion", promise=True) == kn.TRIP_START_WINDOW_S
    assert wait_s(GO, "action.motion") == kn.TRIP_WAIT_S


# --- фразы: готовая фраза тула, без неё - фраза класса --------------------------------------------


@pytest.mark.parametrize("result, said", [
    (told(GO, "pending", target="Барсик"), "Еду: Барсик."),
    (told(GO, "done", target="диван", summary=ARRIVED), ARRIVED),
    (told(GO, "rejected", kn.MAP_ITEM_SEVERAL, target="диван", summary=WHICH), WHICH),
    (told(GO, "rejected", "no_path", summary="К предмету «стол» не проехать."), "К предмету «стол» не проехать."),
    (told(GO, "rejected", "lock_held", target="диван"), "Руль занят, не поеду."),
    (told(GO, "rejected", "server_unavailable", target="диван"), "Не могу поехать."),
    (told(GO, "timeout", target="диван"), "Не доехал — время вышло."),
    (told(NAME, "done", new_name="Барсик", summary="Теперь диван — Барсик."), "Теперь диван — Барсик."),
    (told(NAME, "rejected", kn.MAP_ITEM_SEVERAL, summary=WHICH_TO_NAME), WHICH_TO_NAME),
    (told(NAME, "rejected", "service_unavailable", new_name="Барсик"), "Не вышло."),
    (told(PHOTO, "rejected", kn.MAP_ITEM_SEVERAL, summary=WHICH_TO_SHOW), WHICH_TO_SHOW),
    (told(PHOTO, "rejected", "refused", summary="Снимка этого предмета ещё нет."), "Снимка этого предмета ещё нет."),
    (told(PHOTO, "done", **SNAPSHOT), None),  # снимок ушёл картинкой, «отправил» скажет бот
])
def test_what_is_said_about_the_outcome(result, said):
    assert phrase(result) == said


def test_a_trip_replaced_by_a_new_goal_is_silent():
    """«Поезжай к дивану» - «нет, к столу»: о новой цели говорит новая поездка."""
    assert phrase(told(GO, "rejected", kn.NAV_PREEMPTED, target="диван")) is None


def test_which_one_is_a_question_and_not_a_failure():
    """Дело не сделано (просьба ещё ждёт), но грустить не о чем; рядом с настоящим провалом - грусть."""
    which, lost = told(GO, "rejected", kn.MAP_ITEM_SEVERAL, summary=WHICH), told(GO, "rejected", "no_path", summary="…")
    assert respond.chooses(which) and respond.failed(which) and not respond.asks(which)
    assert not respond.chooses(lost) and not respond.chooses(told(ITEMS, "done"))
    assert respond.chooses(told(PHOTO, "rejected", kn.MAP_ITEM_SEVERAL, summary=WHICH_TO_SHOW))
    assert respond.outcome_emotion((which,), "happy") == "neutral"
    assert respond.outcome_emotion((which, lost)) == respond.outcome_emotion((lost,)) == "sad"
    assert respond.outcome_emotion((told(GO, "done", summary=ARRIVED),), "happy") == "happy"


# --- как поездку к предмету называют другие -------------------------------------------------------


def test_where_the_robot_drives_is_the_item():
    trip = ActionRequest("t1/0", 0, "personality", GO, {"target": " Барсик ", "near": "окно"}, "action.motion", 3.0,
                         True)
    assert trip_view((trip,)) == {"driving": True, "to": "Барсик"}


def test_the_step_of_a_chain_is_the_item_and_not_what_it_stands_by():
    assert action_chain.step_label(ToolCall(GO, {"near": "окно", "target": "диван"})) == "диван"
    assert action_chain.step_label(ToolCall(NAME, {"target": "диван", "new_name": "Барсик"})) == "Барсик"


def test_the_offer_names_the_item():
    cmd = parse({"actions": [{"tool": GO, "args": {"near": "окно", "target": "диван"}}]})
    assert trip_ask.question(cmd) == "Поехать: диван? Скажи «да» — поеду."
    assert trip_ask.answer("да, поезжай к дивану", cmd) is True


def test_a_point_that_is_not_on_the_map_may_be_an_item():
    """Модель позвала поездку к точке «Барсик»: подсказка повтора ведёт к тулу предмета, если он есть в ходе."""
    assert "предмет" in HINTS[kn.VIOLATION_UNKNOWN_WAYPOINT]


# --- ход ------------------------------------------------------------------------------------------


class ItemPorts(Ports):
    """Стенд с реестром кличек. Тулы предметов отвечают исходами ``outcomes`` по порядку: (статус, причина, фраза
    тула[, прочие данные]). ``said`` - реплики с эмоцией."""

    def __init__(self, answers, outcomes=(), nicknames=("Барсик", "Пушок")):
        super().__init__(answers)
        self.outcomes, self.nicknames, self.said, self.calls = list(outcomes), nicknames, [], []

    def map_items(self):
        return self.nicknames

    async def execute(self, actions, snapshot, turn_id):
        done = await super().execute(actions, snapshot, turn_id)
        return [self._item(call, result) if call.tool in kn.MAP_ITEM_TOOLS else result
                for call, result in zip(actions, done)]

    def _item(self, call, result):
        self.calls.append((call.tool, dict(call.args)))
        status, reason, summary, *data = self.outcomes.pop(0)
        return ActionResult(result.turn_id, result.epoch, result.agent, result.tool, result.cls, status, reason,
                            {**call.args, "summary": summary, **(data[0] if data else {})})

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append((text, emotion))
        return super().say(turn_id, epoch, text, voice, emotion)


def _calls(*calls, speech=None):
    return Answer(parse({"speech": speech, "actions": [{"tool": tool, "args": args} for tool, args in calls]}), "stub")


def _run(ports, *turns):
    """Ходы одного разговора - в одном движке: слова просьбы, что ждут ответа, живут в нём. Тулы здесь отвечают сразу:
    окно старта поездки - настоящее, а не сжатое, иначе на загруженной машине обещание обгоняет ответ."""
    sessions = []

    async def main():
        engine = engine_for(ports, Session("personality", owners=OWNERS))
        sessions.append(engine.session)
        for text, source in turns:
            await engine.run(Addressed(text, source))
            await settle(engine)
            await asyncio.sleep(0)

    with patch.object(kn, "TRIP_START_WINDOW_S", 3.0):
        asyncio.run(main())
    return sessions[0]


def _heard(session, text):
    """Чем станет реплика без «робот» через секунду."""
    return decide_in_session(Heard(text=text, t=session.now() + 1, source="respeaker", utterance_id="u1"), Backlog(),
                             ROBOT_WAKE, session.snapshot)


def test_go_to_the_sofa_drives_at_once_and_says_what_the_tool_said(visible):
    ports = ItemPorts([_calls((GO, {"target": "диван"}))], [("done", None, ARRIVED)])
    session = _run(ports, ("Робот, поезжай к дивану", VOICE))
    assert ports.calls == [(GO, {"target": "диван"})], "глагол движения сказан - без «Поехать: …?»"
    assert [text for text, _ in ports.said] == [ARRIVED]
    assert session.snapshot.top(kn.ASK_REPLY_SCENE) is None


def test_which_sofa_waits_for_the_answer_and_the_answer_drives(visible):
    """Два дивана: вопрос тула - нейтрально, окно ответа открыто. «К тому, что у окна» - без «робот», без глагола и без
    предмета: ход идёт по словам просьбы, и поездка - по ним же, без второго вопроса."""
    ports = ItemPorts([_calls((GO, {"target": "диван"}))], [("rejected", kn.MAP_ITEM_SEVERAL, WHICH)])
    session = _run(ports, ("Робот, поезжай к дивану", VOICE))
    assert ports.said == [(WHICH, "neutral")]
    frame = session.snapshot.top(kn.ASK_REPLY_SCENE)
    assert frame is not None and frame.payload["asked_at"] is not None, "вопрос отзвучал - ждём ответа"
    answer = "к тому, что у окна"
    assert _heard(session, answer) == Addressed(answer, ASK_REPLY, utterance_id="u1")

    ports = ItemPorts([_calls((GO, {"target": "диван"})), _calls((GO, {"target": "диван", "near": "окно"}))],
                      [("rejected", kn.MAP_ITEM_SEVERAL, WHICH), ("done", None, ARRIVED)])
    session = _run(ports, ("Робот, поезжай к дивану", VOICE), (answer, ASK_REPLY))
    assert ports.calls[-1] == (GO, {"target": "диван", "near": "окно"})
    assert [text for text, _ in ports.said] == [WHICH, ARRIVED]
    assert session.snapshot.top(kn.ASK_REPLY_SCENE) is None, "ответ закрыл окно"


def test_which_one_to_name_waits_for_the_answer_too(visible):
    ports = ItemPorts([_calls((NAME, {"target": "диван", "new_name": "Мурзик"}))],
                      [("rejected", kn.MAP_ITEM_SEVERAL, WHICH_TO_NAME)])
    session = _run(ports, ("Робот, назови диван Мурзиком", VOICE))
    assert ports.said == [(WHICH_TO_NAME, "neutral")] and _heard(session, "Барсика").source == ASK_REPLY


def test_a_refusal_that_is_not_a_question_opens_no_window(visible):
    ports = ItemPorts([_calls((GO, {"target": "диван"}))], [("rejected", "no_path", "К предмету «диван» не проехать.")])
    session = _run(ports, ("Робот, поезжай к дивану", VOICE))
    assert ports.said == [("К предмету «диван» не проехать.", "sad")]
    assert session.snapshot.top(kn.ASK_REPLY_SCENE) is None


def test_how_is_barsik_and_a_trip_of_the_model_is_an_offer(visible):
    """«Как там Барсик?» - ехать не просили: поездку модели код предлагает вопросом, «да» её исполняет."""
    plan = _calls((GO, {"target": "Барсик"}), speech="Съезжу, посмотрю.")
    ports = ItemPorts([plan], [("done", None, ARRIVED)])
    _run(ports, ("Робот, как там Барсик?", VOICE), ("Робот, да", VOICE))
    texts = [text for text, _ in ports.said]
    assert texts[0] == "Поехать: Барсик? Скажи «да» — поеду."
    assert ports.calls == [(GO, {"target": "Барсик"})]
    assert ports.log.index(("say", texts[0])) < ports.log.index(("go", GO))


def test_no_reply_id_no_window():
    """Реплика вопроса не прозвучала (тишина, срок) - ждать ответа не на что."""
    session = Session("personality")
    ask_reply.offer(session, None)
    assert session.snapshot.top(kn.ASK_REPLY_SCENE) is None


# --- снимок предмета в чат ------------------------------------------------------------------------


def _chat(ports, *lines):
    """Реплики чата Telegram по порядку в одном движке. Возвращает, что ушло в чат: ``(вид, текст)``."""
    sent = []

    def send(ref, message, speech_id, **extra):
        sent.append((extra.get("kind", ""), message))

    async def main():
        chat = ChatPorts(ports, 7, send, log=lambda line: None)
        engine = engine_for(chat, Session(kn.TEXT_CHANNEL_AGENT, owners=OWNERS))
        for line in lines:
            await engine.run(Addressed(line, SOURCE_TELEGRAM))
            await settle(engine)

    asyncio.run(main())
    return sent


def test_show_barsik_sends_his_photo_to_the_chat(visible):
    """Кличку чат узнаёт по реестру хоста, снимок уходит картинкой предмета карты, а не лица."""
    ports = ItemPorts([_calls((PHOTO, {"target": "Барсик"})), words("Вот он, рыжий.")], [("done", None, "", SNAPSHOT)])
    sent = _chat(ports, "покажи Барсика")
    assert PHOTO in ports.asked[0][1] and ports.calls == [(PHOTO, {"target": "Барсик"})]
    [photo] = [json.loads(message) for kind, message in sent if kind == PHOTO_KIND]
    assert photo == {"id": SOFA, "caption": SNAPSHOT["caption"], "kind": "map_item"}
    assert [message for kind, message in sent if kind == ""] == ["Вот он, рыжий."]


def test_which_one_to_show_and_the_answer_shows_it(visible):
    """Два дивана: вопрос задаёт модель словами тула. В ответе «тот, что у стены» нет ни предмета, ни просьбы - тул
    снимка в срезе держат слова просьбы."""
    near_wall = {"target": "диван", "near": "стена"}
    ports = ItemPorts([_calls((PHOTO, {"target": "диван"})), words(WHICH_TO_SHOW), _calls((PHOTO, near_wall)),
                       words("Держи.")],
                      [("rejected", kn.MAP_ITEM_SEVERAL, WHICH_TO_SHOW), ("done", None, "", SNAPSHOT)])
    sent = _chat(ports, "пришли фото дивана", "тот, что у стены")
    assert ports.calls == [(PHOTO, {"target": "диван"}), (PHOTO, near_wall)]
    assert PHOTO in ports.asked[2][1], "ответ без единого слова о снимке"
    assert [kind for kind, _ in sent if kind in ("", PHOTO_KIND)] == ["", PHOTO_KIND, ""]
    assert ("", WHICH_TO_SHOW) in sent


def test_a_refused_photo_sends_words_and_no_picture(visible):
    refusal = "Снимка предмета «диван Барсик» ещё нет."
    ports = ItemPorts([_calls((PHOTO, {"target": "Барсик"})), words(refusal)], [("rejected", "refused", refusal)])
    sent = _chat(ports, "покажи Барсика")
    assert [row for row in sent if row[0] in ("", PHOTO_KIND)] == [("", refusal)]
    asked = json.loads(ports.asked[1][0][-1]["content"].splitlines()[-1])
    assert asked[kn.QUERY_RESULTS_FIELD][0]["data"]["summary"] == refusal, "отказ читает модель - словами тула"


# --- долгая поездка: обещание, потом итог ---------------------------------------------------------


def test_the_trip_is_promised_by_the_item_and_its_outcome_comes_late():
    """«Поезжай к Барсику» через этаж: ход закрыт, через окно старта - «Еду: Барсик.»; по приезде - фраза тула."""

    async def scenario():
        ports = TripPorts([_answer(ToolCall(GO, {"target": "Барсик"}))],
                          {GO: ("done", {"summary": ARRIVED, "nickname": "Барсик"})}, held=(GO,))
        engine = _engine(ports)
        await engine.run(Addressed("Робот, поезжай к Барсику", VOICE))
        await _on_the_way(ports)
        promised = _texts(ports)
        ports.trips.release()
        await settle(engine)
        return promised, _texts(ports)

    promised, said = asyncio.run(scenario())
    assert promised == ["Еду: Барсик."] and said == ["Еду: Барсик.", ARRIVED]


@pytest.mark.parametrize("key", ["map_item.said", "map_item.trip_started"])
def test_the_phrases_are_in_the_catalog(key):
    assert key in phrases.catalog()
