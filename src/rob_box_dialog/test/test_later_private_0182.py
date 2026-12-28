"""Слова, что передать человеку, не звучат тому, кто о них не спрашивал (ADR-0182).

Робот №41, 28.12.2026: на «робот, выключайся» модель повторила отмену будильника из прошлого хода, тул ответил «такого нет» - и робот
зачитал всей комнате: «Есть: когда увижу <имя>, передам: <текст сообщения>».
"""

from datetime import datetime

from rob_box_dialog.later import GONE_S, Later

SECRET = "ключи у вахтёра"


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 28, 20, 0).timestamp()

    def __call__(self):
        return self.now


def planned():
    clock = Clock()
    book = Later("", clock, steady=clock, people=lambda: ("Лотман",))
    assert book.call({"do": "remind", "when": "когда увидишь Лотмана", "what": SECRET}, heard="когда увидишь Лотмана, передай, что ключи у вахтёра").done
    assert book.call({"do": "act", "when": "завтра в 7 утра", "what": "разбуди меня"}, heard="разбуди меня в семь утра").done
    return book, clock


def test_no_such_names_the_meeting_but_not_the_words():
    book, _ = planned()
    said = book.call({"do": "cancel", "what": "чайник"}, heard="отмени чайник").said
    assert SECRET not in said and "когда увижу Лотмана — передать слова" in said
    assert "завтра в семь утра" in said, "своё дело по сроку называется как было"


def test_which_one_names_the_meeting_but_not_the_words():
    book, _ = planned()
    said = book.call({"do": "cancel", "what": "напоминание"}, heard="отмени напоминание").said
    assert said.startswith("Подходит не одно") and SECRET not in said and "когда увижу Лотмана — передать слова" in said


def test_the_same_cancel_again_is_already_done():
    """Живой ход №41: «отмени будильник» - снят; следом модель снова снимает «будильник на семь утра»."""
    book, clock = planned()
    args = {"do": "cancel", "what": "будильник на семь утра"}
    assert book.call(args, heard="отмени будильник на семь утра").said.startswith("Отменил: будильник завтра в семь утра")
    assert book.call(args, heard="робот выключайся").said == "Это уже отменено."
    clock.now += GONE_S + 1
    assert book.call(args, heard="отмени будильник на семь утра").said.startswith("Такого у меня нет")


def test_the_list_on_request_is_unchanged():
    """«Что у тебя запланировано?» спросили - список целиком, как раньше."""
    book, _ = planned()
    assert SECRET in book.call({"do": "list"}).said
