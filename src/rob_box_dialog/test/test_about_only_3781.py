"""rob_box_project#3781, ADR-0164 §4.1: кличка человека - только рассказ О нём, в обращение она не идёт.

Робот даёт безымянным голосам и лицам клички («Бородач в синем») и зовёт ими людей, когда рассказывает о них другим;
самому человеку его кличка не говорится (решение владельца 23.10). Здесь: в данных модели кличка лежит под своим ключом
``about_only``, рядом с именем её нет; обращение кличкой - нарушение ``VIOLATION_FOREIGN_NAME`` с одним повтором, после
повтора её вычищает код; рассказ о человеке, ответ на «кто тут был?» и слова самого человека код не трогает.
"""

import asyncio
from dataclasses import replace

import pytest

from rob_box_dialog import foreign_name as fn
from rob_box_dialog import knowledge as kn
from rob_box_dialog.about_only import about_only, nickname_of, nicknames
from rob_box_dialog.address import BACKLOG_PICKUP, VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.pickup_parties import phrase_author, pickup_section
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SpeakerRef
from rob_box_dialog.speaker_adapter import phrase_speaker, speaker_block, speaker_ref, voice_tag
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, background_section, foreign_nicknames

BEARD, WAGNER = "Бородач в синем", "Любитель Вагнера"
#: Свой профиль голоса без имени - так его отдаёт биометрия (``SpeakerResult``).
NAMELESS_PHRASE = {"is_known": True, "speaker_id": "spk-1", "name": None, "confidence": 0.9, "epithet": BEARD,
                   "utterance_id": "u-1"}
STRANGER = SpeakerRef(person_ref="spk-1", name=None, name_state="unknown", epithet=BEARD)
SASHA = SpeakerRef(person_ref="spk-2", name="Саша", name_state="confirmed", epithet=WAGNER)
NICKS = fn.nickname_keys([BEARD, WAGNER, "Кулибин", "Философ"])
NAMES = fn.name_keys(["Саша", "Борис"])


# -- кличка в данных модели: один ключ, и не рядом с именем ---------------------------------------------------------


def test_the_nickname_lives_under_its_own_key():
    assert about_only(BEARD) == {"about_only": {"nickname": BEARD}}
    assert about_only("  Бородач   в синем ") == about_only(BEARD)
    assert about_only("") == about_only(None) == about_only("  ") == {}, "клички нет - нет и ключа"


def test_the_nickname_is_read_back_and_garbage_is_not_one():
    assert nickname_of({"name": None, **about_only(BEARD)}) == BEARD
    for entry in (None, "about_only", {}, {"about_only": None}, {"about_only": BEARD}, {"about_only": {}},
                  {"about_only": {"nickname": None}}, {"nickname": BEARD}):
        assert nickname_of(entry) == "", entry


def test_nicknames_are_collected_at_any_depth_in_order_and_once():
    seen = {"faces": [{"name": None, **about_only(BEARD)}, {"name": "Саша"}],
            "shift_log": {"nicknamed": ({"visits": 1, **about_only(WAGNER)}, {"visits": 2, **about_only(BEARD)})}}
    assert nicknames(seen) == (BEARD, WAGNER)
    assert nicknames([{"data": seen}], about_only("Кулибин")) == (BEARD, WAGNER, "Кулибин")
    assert nicknames(None, "Бородач в синем", 5, []) == ()


def test_the_speaker_section_keeps_the_nickname_apart_from_the_name():
    """Раздел ``speaker`` снимка хода: безымянный профиль - имени нет, кличка - под ``about_only``; имени «Бородач в
    синем» модель не видит."""
    ref = speaker_ref(NAMELESS_PHRASE, now=1.0)
    assert speaker_block(ref) == {"name": None, "name_state": "unknown", "about_only": {"nickname": BEARD}}
    assert speaker_block(SASHA) == {"name": "Саша", "name_state": "confirmed", "about_only": {"nickname": WAGNER}}
    assert "about_only" not in speaker_block(None) and "about_only" not in speaker_block(replace(STRANGER, epithet=""))


@pytest.mark.parametrize("doubt", [
    {"tentative_conf": 0.76, "tentative_kind": "contested"},
    {"tentative_name": "Саша", "tentative_conf": 0.6},
    {"is_known": False, "speaker_id": None},
], ids=["contested", "tentative", "unknown"])
def test_a_doubtful_voice_has_no_nickname(doubt):
    """Чей голос, не решено: кличка профиля, на который он похож, - выдумка о собеседнике."""
    phrase = {**NAMELESS_PHRASE, **doubt}
    assert "about_only" not in speaker_block(speaker_ref(phrase, now=1.0))
    assert "about_only" not in phrase_speaker(voice_tag(phrase))


def test_the_author_of_a_phrase_carries_the_nickname():
    """Фраза фона и фраза подхвата: автор без имени - словами кода («голос без имени»), а кличка - отдельно."""
    label = {"speaker": phrase_speaker(voice_tag(NAMELESS_PHRASE)), "speaker_id": "spk-1", "text": "а где тут чай",
             "age_s": 4.0}
    assert nickname_of(label["speaker"]) == BEARD
    told = background_section(Addressed("робот привет", VOICE, background=(label,)))
    picked = pickup_section([label], [kn.NAMELESS_SPEAKER_LABEL], None, None)["phrases"]
    assert told == ({"who": kn.NAMELESS_SPEAKER_LABEL, "speaker_id": "spk-1", "about_only": {"nickname": BEARD},
                     "text": "а где тут чай", "age_s": 4.0},)
    assert [nickname_of(phrase) for phrase in picked] == [BEARD]
    assert phrase_author(label).epithet == BEARD, "собеседник подхвата - автор фразы, со своей кличкой"
    assert "epithet" not in str([told, picked, label]), "второго имени у клички нет"


# -- что считается обращением кличкой ------------------------------------------------------------------------------


@pytest.mark.parametrize("text,called,clean", [
    ("Привет, Бородач в синем!", ("Бородач в синем",), "Привет!"),
    ("Привет, бородач в синем!", ("бородач в синем",), "Привет!"),
    ("Привет, «Бородач в синем»!", ("Бородач в синем",), "Привет!"),
    ("Бородач в синем, ты сегодня рано!", ("Бородач в синем",), "Ты сегодня рано!"),
    ("Рад тебя видеть, Кулибин. Как дрон?", ("Кулибин",), "Рад тебя видеть. Как дрон?"),
    ("Привет Кулибин!", ("Кулибин",), "Привет!"),
    ("Саша, Борис, привет!", ("Саша", "Борис"), "Привет!"),
    ("Привет, Саша и Борис!", ("Саша", "Борис"), "Привет!"),
    ("Саша, Борис просил передать привет.", ("Саша",), "Борис просил передать привет."),
    ("Саша, Бородач в синем заходил утром.", ("Саша",), "Бородач в синем заходил утром."),
    ("Я видел Сашу, Борис.", ("Борис",), "Я видел Сашу."),
])
def test_an_address_by_a_nickname_is_an_address(text, called, clean):
    keys = NICKS | NAMES
    assert (fn.addressed(text, keys), fn.without_address(text, keys)) == (called, clean)


@pytest.mark.parametrize("text", [
    "Утром были Саша, Бородач в синем, Любитель Вагнера.",
    "Утром были Саша, Бородач в синем, Любитель Вагнера и Борис.",
    "Бородач в синем, Любитель Вагнера и Саша.",
    "Заходили двое: Саша, Бородач в синем.",
    "Помнишь, Бородач в синем говорил про чай?",
    "Утром тут был тот, кого я зову Бородач в синем.",
    "Кулибин чинил тут дрон.",
    "Саша, Борис и Кулибин заходили утром.",
    "Привет, философ.",
    "Я люблю Вагнера, и любитель я настоящий.",
])
def test_a_story_about_a_person_is_not_an_address(text):
    keys = NICKS | NAMES
    assert (fn.addressed(text, keys), fn.without_address(text, keys)) == ((), text)


@pytest.mark.parametrize("text,clean", [
    ("Привет, Саша, Бородач в синем!", "Привет, Саша!"),
    ("Привет, Саша и Бородач в синем!", "Привет, Саша!"),
    ("Бородач в синем и Саша, привет!", "Саша, привет!"),
])
def test_only_the_nickname_leaves_a_row_of_names(text, clean):
    """Узнанного Сашу зовут Сашей - из обращения уходит одна кличка."""
    assert (fn.addressed(text, NICKS), fn.without_address(text, NICKS)) == (("Бородач в синем",), clean)


def test_words_of_the_person_himself_are_not_a_nickname():
    """«Меня зовут Кулибин» - имя назвал он сам: робот зовёт его так честно, хотя кличка та же."""
    assert fn.nickname_keys(["Кулибин", BEARD], ["меня зовут кулибин"]) == fn.nickname_keys([BEARD])
    assert fn.nickname_keys(["Кулибин", BEARD], ["я бородач в синем, а ты?"]) == fn.nickname_keys(["Кулибин"])
    assert fn.nickname_keys([BEARD], ["у меня борода и синяя куртка"]) == fn.nickname_keys([BEARD])
    assert fn.nickname_keys(["", None, "  "]) == frozenset()


# -- ход целиком: что услышит человек и что получит модель ----------------------------------------------------------


class Ports:
    """Модель отвечает по списку ``answers``; тул кадра отдаёт ``faces``."""

    def __init__(self, answers, faces=()):
        self.answers, self.faces, self.asked, self.said = list(answers), list(faces), [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append(list(messages))
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, a.tool, kn.TOOL_CLASSES[a.tool], "done",
                             None, {"faces": self.faces} if self.faces else dict(a.args))
                for n, a in enumerate(actions)]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return f"sp{len(self.said)}"

    def stage(self, *args, **kwargs):
        return None

    def cancel_speech(self, *args, **kwargs):
        return None

    def stop_perform(self, how):
        return False

    def intent(self, *args, **kwargs):
        return None

    def perform(self, turn_id, epoch, perf, edit):
        return None

    def told_the_violation(self):
        """Модель получила вторую попытку с нарушением «обращение не тем именем»."""
        return any(kn.VIOLATION_FOREIGN_NAME in str(message.get("content")) for message in self.asked[-1])


def _run(speech, speaker, text="робот привет", look=False, sections=None, addressed=None, faces=()):
    """Ход: говорит ``speaker``, модель оба раза отвечает ``speech`` (после повтора - тем же, вычищает код);
    ``look`` - сначала смотрит в камеру; ``sections`` - разделы снимка кроме ``speaker``."""
    answers = [Answer(Command(speech=speech), "x")] * 2
    if look:
        answers.insert(0, Answer(Command(actions=(ToolCall("get_perception_context", {}),)), "x"))
    ports = Ports(answers, faces)
    session = Session("personality")
    engine = TurnEngine(session, ports, system_prompt="Ты робот.",
                        sections=lambda snap, _text: {"speaker": speaker_block(snap.speaker), **(sections or {})})
    session.set_speaker(speaker)
    asyncio.run(engine.run(addressed or Addressed(text, VOICE)))
    return ports


def test_the_model_sees_the_nickname_and_may_not_say_it_to_the_person():
    """Кличка в снимке есть, но под ``about_only``; «Привет, Бородач в синем!» - нарушение, а после повтора код
    оставляет «Привет!»."""
    ports = _run("Привет, Бородач в синем!", STRANGER)
    assert ('<speaker>{"name":null,"name_state":"unknown","about_only":{"nickname":"Бородач в синем"}}</speaker>'
            in ports.asked[0][-1]["content"])
    assert len(ports.asked) == 2 and ports.told_the_violation()
    assert ports.said == ["Привет!"]


def test_a_named_person_is_called_by_the_name_only():
    """Сашу зовут Сашей, а не «Любителем Вагнера»: подтверждённое имя кличку в обращение не пускает."""
    assert _run("Привет, Любитель Вагнера!", SASHA).said == ["Привет!"]
    named = _run("Привет, Саша!", SASHA)
    assert named.said == ["Привет, Саша!"] and len(named.asked) == 1


def test_a_name_that_is_the_nickname_too_stays_a_name():
    """Человек назвался своей кличкой и записан под ней: звать его так - звать по имени."""
    kulibin = SpeakerRef(person_ref="spk-3", name="Кулибин", name_state="confirmed", epithet="Кулибин")
    ports = _run("Привет, Кулибин!", kulibin)
    assert ports.said == ["Привет, Кулибин!"] and len(ports.asked) == 1


def test_a_person_who_calls_himself_so_is_called_so():
    ports = _run("Понял, Кулибин.", replace(STRANGER, epithet="Кулибин"), text="робот меня зовут кулибин")
    assert ports.said == ["Понял, Кулибин."] and len(ports.asked) == 1


JOURNAL = {"shift_log": {"nicknamed": [{**about_only(WAGNER), "visits": 1}]}}


@pytest.mark.parametrize("speech,said", [
    ("Привет, Любитель Вагнера!", "Привет!"),
    ("Утром заходил Любитель Вагнера, спрашивал про чай.", "Утром заходил Любитель Вагнера, спрашивал про чай."),
])
def test_a_nickname_from_the_journal_is_for_the_story(speech, said):
    """Кличка другого человека из журнала смены: собеседника ею не зовут, а рассказать о том человеке - можно."""
    assert _run(speech, STRANGER, sections=JOURNAL).said == [said]


@pytest.mark.parametrize("speech,said", [
    ("Вижу тебя, Любитель Вагнера.", "Вижу тебя."),
    ("В кадре Любитель Вагнера, до него метр.", "В кадре Любитель Вагнера, до него метр."),
])
@pytest.mark.parametrize("speaker", [STRANGER, SASHA, None], ids=["nameless", "named", "no-speaker"])
def test_a_nickname_from_the_camera_is_for_the_story(speaker, speech, said):
    """Лицо в кадре - не говорящий (#4388): кличка лица из исхода тула - такое же чужое имя."""
    faces = [{"name": None, "distance_m": 1.1, **about_only(WAGNER)}]
    assert _run(speech, speaker, text="робот что ты видишь", look=True, faces=faces).said == [said]


def test_the_answer_to_who_was_here_may_be_one_nickname():
    """«Кто тут был?» - «Любитель Вагнера!»: по виду обращение, по смыслу ответ. Своей кличкой человека не зовут и
    тогда."""
    ports = _run("Любитель Вагнера!", STRANGER, text="робот кто тут был утром", sections=JOURNAL)
    assert ports.said == ["Любитель Вагнера!"] and len(ports.asked) == 1
    assert _run("Привет, Бородач в синем!", STRANGER, text="робот кто тут был", sections=JOURNAL).said == ["Привет!"]


def test_the_author_of_a_picked_up_phrase_is_not_called_by_the_nickname():
    """Подхват: собеседник хода - автор фразы, а «Робот» сказал Саша; кличка автора в обращение не идёт."""
    label = {"speaker": phrase_speaker(voice_tag(NAMELESS_PHRASE)), "speaker_id": "spk-1", "text": "а где тут чай",
             "age_s": 4.0}
    addressed = Addressed("а где тут чай", BACKLOG_PICKUP, pickup=True, picked=(label,))
    assert _run("Чай на кухне, Бородач в синем.", SASHA, addressed=addressed).said == ["Чай на кухне."]


def test_words_of_the_errand_are_not_words_of_the_person():
    """Ход на остановке маршрута: текст хода - поручение («найди Кулибина»), а не слова того, с кем робот говорит:
    кличка из него обращением не становится. В обычном ходе те же слова человек сказал о себе сам."""
    snapshot = replace(Session("personality").snapshot, speaker=replace(STRANGER, epithet="Кулибин"))
    words = "[приехал: Кухня] передай, что меня зовут Кулибин"
    arrival = _Turn("t1", 0, words, kn.STOP_SOURCE, deadline=None)
    assert foreign_nicknames(arrival, snapshot) == fn.nickname_keys(["Кулибин"])
    assert foreign_nicknames(replace(arrival, source=VOICE), snapshot) == frozenset()
