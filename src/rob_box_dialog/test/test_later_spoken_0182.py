"""Условное слово (``later_spoken``, ADR-0182): «когда я скажу „вечеринка“, включи музыку и танцуй», «на слово „тревога“ мигай красным»."""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog import fact_dictation
from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog import later_events, later_plans, later_spoken
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.command import ToolCall
from rob_box_dialog.later_wait import WAIT_S, Seen
from rob_box_dialog.later_words import is_trip
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import groups_for
from rob_box_dialog.turn import for_later

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=timezone(timedelta(hours=3)))
CHAT = "telegram:7"
PARTY = {"do": "act", "when": "когда я скажу «вечеринка»", "what": "включи музыку и танцуй", "promise": "включу музыку и потанцую"}
RIDE = {"do": "act", "when": "когда я скажу «поехали»", "what": "поезжай в столовую", "promise": "поеду в столовую"}


class Book:
    """Список дел; часы стоят, пока их не двинут."""

    def __init__(self):
        self.now = NOON.timestamp()
        self.later = lt.Later("", lambda: self.now, NOON.tzinfo, steady=lambda: self.now)

    def ask(self, args, heard="", chat="", who=""):
        return self.later.call(args, chat, who, heard).said

    def plans(self, chat=""):
        return [plan.title for plan in lt.planned(self.later.items, self.later._time, chat)]


def key(said, heard="", told=True):
    met = later_events.awaited(said, heard, told)
    return met and met.who


# -- какое слово ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("said, word, told", [
    ("когда я скажу «вечеринка»", "вечеринка", "когда скажешь «вечеринка»"), ("когда я скажу вечеринка", "вечеринка", "когда скажешь «вечеринка»"),
    ("когда ты скажешь «вечеринка»", "вечеринка", "когда скажешь «вечеринка»"), ("если я крикну ура", "ура", "когда скажешь «ура»"),
    ("когда я напишу «вечеринка»", "вечеринка", "когда скажешь «вечеринка»"), ("когда я скажу: спокойной ночи", "спокойной ночи", "когда скажешь «спокойной ночи»"),
    ("когда я скажу слово абракадабра", "абракадабра", "когда скажешь «абракадабра»"), ("когда я скажу, что ушёл", "ушел", "когда скажешь «ушёл»"),
    ("когда я скажу «ёлочка, гори!»", "елочка гори", "когда скажешь «ёлочка, гори»"), ("когда я скажу робот танцуй", "танцуй", "когда скажешь «танцуй»"),
    ("когда кто-нибудь скажет «скучно»", "скучно", "когда услышу «скучно»"), ("когда Маша скажет мороженое", "мороженое", "когда услышу «мороженое»"),
    ("когда услышу слово «тревога»", "тревога", "когда услышу «тревога»"), ("на слово тревога", "тревога", "когда услышу «тревога»"),
    ("на слово пароль", "пароль", "когда услышу «пароль»"), ("по команде «танец»", "танец", "когда услышу «танец»"),
    ("после слова старт", "старт", "когда услышу «старт»"), ("каждый раз, как я говорю ёлка", "елка", "когда скажешь «ёлка»"),
])
def test_the_word(said, word, told):
    met = later_events.awaited(said, told=True)
    assert (met.who, met.said, met.again) == (f"*said {word}", told, True)


@pytest.mark.parametrize("heard, word", [
    ("когда я скажу вечеринка включи музыку и танцуй", "вечеринка"), ("если я скажу фас полай", "фас"), ("полай когда я скажу фас", "фас"),
    ("когда я скажу спокойной ночи выключи музыку", "спокойной ночи"), ("когда я скажу с новым годом запусти салют", "с новым годом"),
    ("когда я скажу смирно а ты замираешь", "смирно"), ("когда я скажу старт то поезжай", "старт"), ("по команде голос полай", "голос"),
    ("когда я скажу как дела отвечай отлично", "как дела"),
])
def test_where_the_word_ends_without_commas(heard, word):
    """Распознавание запятых не ставит: слово кончается там, где начинается просьба."""
    assert key(heard, told=False) == f"*said {word}"


@pytest.mark.parametrize("said", [
    "когда увидишь машу скажи ей привет", "когда придёт маша скажи ей что ужин готов", "когда закончится песня скажи мне", "через пять минут", "",
    "когда я говорю с гостями", "когда я говорю не перебивай", "когда ты говоришь", "если я скажу что-то не то", "когда я скажу куда ехать",
    "когда я скажу как меня зовут", "когда Маша скажет, что она дома", "когда услышишь музыку", "спой песню на слова пушкина", "скажи когда поедем",
    "когда мой сосед дядя вася скажет привет",
])
def test_not_a_word(said):
    met = later_events.awaited(said)
    assert met is None or not later_spoken.is_spoken(met.who)
    assert not later_spoken.waits(f"{said} включи музыку")


def test_the_model_sent_the_word_alone():
    """Из «когда я скажу вечеринка музыку включи» модель взяла слово, а условие потеряла - оно у человека."""
    heard = "когда я скажу вечеринка музыку включи"
    assert (key("вечеринка", heard), key("слово «вечеринка»", heard), key("в пять", heard)) == ("*said вечеринка", "*said вечеринка", None)


@pytest.mark.parametrize("text, waits", [
    ("когда я скажу вечеринка, включи музыку", True), ("включи музыку, когда я скажу вечеринка", True), ("на слово тревога мигай красным", True),
    ("когда я скажу волшебное слово включи музыку", True), ("когда я скажу, включи музыку", True), ("когда услышишь слово ёлка пришли мне фото", True),
    ("когда я скажу вечеринка?", False), ("ты слышал слово вечеринка?", False), ("включи музыку", False), ("я говорю включи музыку а ты спишь", False),
])
def test_the_request_opens_the_tool_and_is_not_done_now(text, waits):
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert (later_events.waits(text), kn.LATER_GROUP in groups_for(snapshot, text), for_later(snapshot, text)) == (waits, waits, waits)


# -- поставить, перечислить, снять ------------------------------------------------------------------------------------


def test_the_word_is_kept_until_it_is_cancelled():
    book = Book()
    assert book.ask(PARTY) == "Когда скажешь «вечеринка», включу музыку и потанцую. Помню, пока не отменишь."
    book.now += 4 * WAIT_S
    assert book.later.tick() == () and book.plans() == ["когда скажешь «вечеринка», включу музыку и потанцую"]
    assert book.ask({"do": "cancel", "what": "слово вечеринка"}, "забудь слово вечеринка") == "Отменил обещание: когда скажешь «вечеринка», включу музыку и потанцую."
    assert book.plans() == []


def test_the_robot_moves_only_when_it_is_called_by_name():
    assert Book().ask(RIDE) == "Когда скажешь «поехали», поеду в столовую. Только начни с имени: «робот, поехали». Помню, пока не отменишь."


@pytest.mark.parametrize("text, moves", [
    ("поезжай в столовую", True), ("покрутись", True), ("веди меня в холл", True), ("ко мне", True), ("замри и не двигайся", False), ("танцуй", False),
])
def test_what_is_a_move(text, moves):
    assert is_trip(lt.Deed(lt.ACT, text)) is moves


def test_the_last_request_wins():
    """«Вечеринка» значит то, что сказали о ней теперь; чужое напоминание в чат остаётся."""
    book = Book()
    book.ask(PARTY)
    book.ask({"do": "remind", "when": "на слово вечеринка", "what": "купить торт"}, "напомни купить торт", CHAT)
    book.ask({**PARTY, "when": "когда я скажу вечеринку", "what": "спой", "promise": "спою"})
    assert book.plans() == ["когда скажешь «вечеринку», спою"]
    assert book.plans(CHAT) == ["когда услышу «вечеринка», напомню тебе: купить торт", "когда скажешь «вечеринку», спою"]


@pytest.mark.parametrize("args, heard, said", [
    ({"do": "remind", "what": "отзыв"}, "на слово пароль говори отзыв", "Когда услышу «пароль», скажу: отзыв. Помню, пока не отменишь."),
    ({"do": "remind", "what": "что ключи у вахтёра"}, "на слово пароль напомни что ключи у вахтёра",
     "Когда услышу «пароль», напомню тебе: ключи у вахтёра. Помню, пока не отменишь."),
    ({"do": "act", "what": "полай, когда услышишь слово «пароль»", "promise": "полаю на слово «пароль»"}, "на слово пароль полай",
     "Когда услышу «пароль», полаю. Помню, пока не отменишь."),
])
def test_what_is_done_on_the_word(args, heard, said):
    assert Book().ask({**args, "when": "на слово пароль"}, heard) == said


@pytest.mark.parametrize("when, what, said", [
    ("когда я скажу", "включи музыку", "На какое слово?"), ("когда я скажу волшебное слово", "включи музыку", "На какое слово?"),
    ("когда я скажу стоп", "остановись", "Это мне и так говорят."), ("когда я скажу «робот»", "спой", "Это мне и так говорят."),
    ("когда я скажу «раз два три четыре пять шесть семь»", "спой", "Длинновато"), ("когда я скажу вечеринка", "", "Не понял, что тогда сделать."),
    ("когда я скажу вечеринка", "когда я скажу вечеринка", "Не понял, что тогда сделать."),
])
def test_a_refusal_says_why(when, what, said):
    book = Book()
    assert book.ask({"do": "act", "when": when, "what": what}).startswith(said) and book.plans() == []


def test_the_word_itself_tells_one_deed_from_another():
    book = Book()
    book.ask(PARTY)
    book.ask({"do": "act", "when": "на слово скучно", "what": "расскажи анекдот", "promise": "расскажу анекдот"})
    book.ask({"do": "act", "when": "когда услышишь «пожар»", "what": "мигай красным", "promise": "буду мигать красным"})
    assert book.ask({"do": "cancel", "when": "на слово «скучно»"}) == "Отменил обещание: когда услышу «скучно», расскажу анекдот."


def test_another_word_instead_of_the_old_one():
    book = Book()
    book.ask(PARTY)
    assert book.ask({"do": "move", "when": "когда я скажу «праздник»", "what": "вечеринка"}) == "Хорошо: когда скажешь «праздник», включу музыку и потанцую."
    assert book.ask({"do": "move", "when": "когда я скажу «стоп»", "what": "праздник"}).startswith("Это мне и так говорят.")


# -- слово сказано ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("phrase, called", [
    ("вечеринка", True), ("Вечеринку!", True), ("ну вот, вечеринка", True), ("давай вечеринку", True), ("какая была вечеринка", False), ("вечер", False),
    ("ну", False), ("", False),
])
def test_only_the_whole_phrase_is_the_word(phrase, called):
    assert later_spoken.called("*said вечеринка", phrase) is called


@pytest.mark.parametrize("word, phrase, called", [
    ("ушел", "я ушла", True), ("ушел", "ну всё мы ушли", False), ("ушел", "я ушёл на работу", False), ("спокойной ночи", "Спокойной ночи!", True), ("фас", "вас", False),
])
def test_the_word_in_other_forms(word, phrase, called):
    assert later_spoken.called(f"*said {word}", phrase) is called


@pytest.mark.parametrize("source, turned", [(VOICE, VOICE), ("ask_reply", VOICE), (SOURCE_TELEGRAM, SOURCE_TELEGRAM)])
def test_the_turn_gets_the_request_itself(source, turned):
    book = Book()
    book.ask(PARTY, who="Саша")
    said = Addressed("вечеринка", source, command="вечеринка", stt_fixes=("а → б",), utterance_id="u1")
    turn = lt.word_turn(book.later.items[0], said, book.later._time)
    assert (turn.text, turn.source, turn.command, turn.stt_fixes, turn.utterance_id) == ("включи музыку и танцуй", turned, "", (), "u1")
    assert turn.later == kn.LATER_WORD_NOTE.format(word="вечеринка", asked="в 12:00", by=" (просит Саша)")


@pytest.mark.parametrize("heard, line", [("на слово пароль говори отзыв", "Отзыв."), ("на слово пароль напомни отзыв", "Напоминаю: отзыв.")])
def test_the_words_are_said_by_code(heard, line):
    book = Book()
    book.ask({"do": "remind", "when": "на слово пароль", "what": "отзыв"}, heard)
    turn = lt.word_turn(book.later.items[0], Addressed("пароль", VOICE), book.later._time)
    assert (turn.text, turn.source, turn.later) == ("", kn.LATER_SAY_SOURCE, line)


@pytest.mark.parametrize("args, chat, there", [
    ({"do": "act", "what": "пришли фото"}, CHAT, True), ({"do": "act", "what": "напиши мне"}, CHAT, True), ({"do": "remind", "what": "беги"}, CHAT, True),
    ({"do": "act", "what": "включи музыку"}, CHAT, False), ({"do": "act", "what": "пришли фото"}, "", False),
])
def test_whose_answer_is_waited_for_in_the_chat(args, chat, there):
    book = Book()
    book.ask({**args, "when": "когда кто-нибудь скажет «пожар»"}, chat=chat)
    assert lt.for_chat(book.later.items[0]) is there


def test_the_chat_is_told_that_the_word_was_said():
    book = Book()
    book.ask({"do": "act", "when": "когда кто-нибудь скажет «пожар»", "what": "пришли фото", "promise": "пришлю фото"}, chat=CHAT)
    for _ in range(2):  # слово работает каждый раз
        book.now += 5
        (due,) = book.later.met(Seen("*said пожар"))
        assert (due.chat, due.text, due.say, due.here) == (CHAT, "пришли фото", "", "Сказали «пожар».")
    assert "Сказали «пожар»" in lt.due_turn(due).later


class Plans:
    """Порт списка дел - таким его видит ход."""

    def __init__(self, book):
        self.planned = lambda: lt.planned(book.later.items, book.later._time)


@pytest.mark.parametrize("text, forgets", [
    ("забудь слово вечеринка", True), ("не реагируй больше на вечеринку", True), ("отмени вечеринку", True), ("удали слово вечеринка", True),
    ("забудь что я люблю чай", False), ("какая была вечеринка", False), ("забудь слово тревога", False),
])
def test_the_model_does_not_forget_in_words_only(text, forgets):
    """На «забудь слово поехали» робот отвечал «Хорошо, забыл» - и ехал бы на него дальше (4 из 4, сухой стенд 28.12.2026)."""

    class Said:
        ask, passed, actions, speech = None, False, (), "Хорошо, забыл."

    book = Book()
    book.ask(PARTY)
    book.ask({"do": "remind", "when": "когда придёт Маша", "what": "скажи «чай»"})
    assert later_plans.forgets(Plans(book), text) is forgets
    assert later_plans.owed(text, Said, True, None, forgets) == (kn.VIOLATION_LATER_NOT_CANCELLED if forgets else "")


def test_the_word_is_not_a_fact_to_remember():
    """«Запомни, если я скажу скучно, расскажи анекдот»: код писал то же и в память и рядом с «Помню» говорил «не запомню»."""
    text, later_call = "запомни если я скажу скучно расскажи анекдот", ToolCall(kn.LATER_TOOL, {"do": "act"})
    assert fact_dictation.owed(text, (later_call,), ()) is None and fact_dictation.owed(text, (), (later_call,)) is None
    assert fact_dictation.owed(text, (), ()) is not None


def test_the_model_that_only_promised_is_sent_back():
    """«Договорились: скажете „смирно“ - замру» - и не запомнил: 24 ответа из 24 (сухой стенд 28.12.2026)."""

    class Said:
        ask, passed, actions, speech = None, False, (), "Договорились: скажете «смирно» - замру."

    assert later_plans.owed("когда я скажу смирно замри", Said) == kn.VIOLATION_LATER_FORGOTTEN
