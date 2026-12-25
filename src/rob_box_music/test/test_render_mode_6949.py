"""#6949 — способ играть словами: «сегодня всё вживую», «дальше готовые», «чередуй» (решение Шифу 24.12).

«В начале говорим, что сейчас всё делаем вживую, но надо прикинуть кейсы, когда мы захотим миксовать одно с другим».
Реплика вся о способе — путь хода ``render:<способ>`` (заказ собирает код); способ рядом с другими словами читают тулы
музыки (:func:`render_ask`). Главная граница — идёт ли сет: под ним «вживую» меняет его, без него — просьба заиграть.
"""

from __future__ import annotations

import pytest

from rob_box_music import knowledge as kn
from rob_box_music.render_mode import RenderAsk, render_ask, render_route

LIVE, READY, MIX = kn.RENDER_LIVE, kn.RENDER_READY, kn.RENDER_MIX

#: Сета нет: реплика меняет способ будущих заказов.
FROM_NOW_ON = [
    ("сегодня всё играем вживую", LIVE), ("сегодня всё делаем вживую", LIVE), ("сейчас всё делаем вживую", LIVE),
    ("сегодня играй всё вживую", LIVE), ("робот, сегодня всё вживую", LIVE), ("дальше вживую", LIVE),
    ("теперь вживую", LIVE), ("живой режим", LIVE), ("включи режим живого кода", LIVE), ("хватит готовых", LIVE),
    ("верни готовые", READY), ("Робот, верни готовые треки.", READY), ("больше не надо вживую", READY),
    ("чередуй живые и готовые", MIX),
]
#: Сета нет: просьба заиграть сейчас — заказ, его читает модель.
PLAY_NOW = [
    "играй всё вживую", "играй готовые треки", "включи готовые", "вживую", "играй дальше вживую",
    "играй вживую до утра", "теперь играй вживую", "сегодня играй вживую", "поставь сет вживую", "чередуй",
    "все живые", "ты сегодня живой", "сыграй вживую", "давай вживую", "весь сет вживую",
]
#: Идёт сет: реплика меняет, как он играет дальше.
SET_GOES_ON = [
    ("вживую", LIVE), ("давай вживую", LIVE), ("играй вживую", LIVE), ("включи живой код", LIVE), ("хочу вживую", LIVE),
    ("следующий трек вживую", LIVE), ("можешь играть вживую", LIVE), ("можешь играть вживую?", LIVE),
    ("дальше на синтезаторе", LIVE), ("весь сет вживую", LIVE), ("сыграй дальше вживую", LIVE),
    ("дальше вживую", LIVE), ("всё, дальше вживую", LIVE), ("играй вживую всё!", LIVE), ("дальше живые", LIVE),
    ("Робот, дальше давай вживую.", LIVE), ("сегодня всё вживую", LIVE), ("диджей, дальше вживую", LIVE),
    ("включи готовые", READY), ("поставь готовые треки", READY), ("дальше готовые", READY), ("теперь готовые", READY),
    ("то вживую то готовые", MIX), ("один вживую один готовый", MIX), ("миксуй живое с готовым", MIX),
    ("чередуй", MIX), ("чередуй живые и готовые", MIX),
]
#: Идёт сет, способ назван через отказ от другого.
SET_REFUSALS = [
    ("без готовых треков", LIVE), ("не хочу готовые", LIVE), ("не играй готовые", LIVE),
    ("хватит фанеры, играй вживую", LIVE), ("готовых хватит играй вживую", LIVE), ("играй вживую хватит готовых", LIVE),
    ("вместо готовых — живой код", LIVE), ("хватит живого кода", READY), ("не надо вживую, давай готовые", READY),
    ("не чередуй", READY), ("хватит чередовать живые и готовые", READY),
]
#: Идёт сет, но это заказ: одного трека или нового сета.
SET_ORDERS = [
    "сыграй вживую", "поставь готовый трек", "поставь сет вживую", "поставь живой сет", "давай живой сет",
    "сегодня поставь сет вживую", "поставь сет из готовых треков",
]
#: Не о способе играть — ни под сетом, ни без него.
NOT_ABOUT_IT = [
    "спой вживую", "живая музыка", "живой звук", "живые цветы", "готовые к бою", "покажи живой код", "чередуй жанры",
    "не мешай", "включи запись", "сыграй песню про синтезатор", "сыграй песню про живой код",
    "сгенерируй трек вживую", "ты живой", "робот ты живой или готовый", "все готовы", "готово", "живой", "готовые",
    "продолжай", "дальше", "теперь", "сегодня", "привет", "",
    "это вживую?", "вживую?", "ты играешь вживую?",  # вопрос
    "вживую или готовые", "ни живых ни готовых", "сначала готовые потом вживую",  # не понять, какой из двух
]


@pytest.mark.parametrize("text,mode", FROM_NOW_ON)
def test_without_a_set_the_words_change_the_way_of_future_orders(text, mode):
    assert render_route(text, in_set=False) == f"render:{mode}"


@pytest.mark.parametrize("text", PLAY_NOW)
def test_without_a_set_a_request_to_play_now_stays_an_order(text):
    assert render_route(text, in_set=False) == ""


@pytest.mark.parametrize("text,mode", SET_GOES_ON + SET_REFUSALS)
def test_during_a_set_the_words_change_how_it_goes_on(text, mode):
    assert render_route(text, in_set=True) == f"render:{mode}"


@pytest.mark.parametrize("text", SET_ORDERS)
def test_during_a_set_an_order_of_a_track_or_of_a_new_set_stays_an_order(text):
    assert render_route(text, in_set=True) == ""


@pytest.mark.parametrize("in_set", [False, True])
@pytest.mark.parametrize("text", NOT_ABOUT_IT)
def test_words_about_something_else_have_no_way_of_playing(text, in_set):
    assert render_route(text, in_set) == ""


@pytest.mark.parametrize("text,ask", [
    ("ты диджей, сегодня всё вживую", RenderAsk(LIVE, lasting=True, wide=True)),
    ("ты диджей, играй всё вживую", RenderAsk(LIVE, lasting=True)),
    ("добавь баса и дальше вживую", RenderAsk(LIVE, lasting=True)),
    ("дальше вживую и добавь баса", RenderAsk(LIVE, lasting=True)),
    ("поставь сет про космос, чередуй живые и готовые", RenderAsk(MIX, lasting=True)),
    ("поставь сет из готовых треков про космос", RenderAsk(READY)),
    ("сегодня у нас вечеринка поставь сет вживую", RenderAsk(LIVE)),
    ("робот ты диджей поставь живой сет", RenderAsk(LIVE)),
    ("поставь сет вживую", RenderAsk(LIVE, alone=True)),
    ("весь вечер вживую", RenderAsk(LIVE, lasting=True, wide=True, alone=True)),
    ("сегодня без готовых", RenderAsk(LIVE, lasting=True, wide=True, alone=True)),
])
def test_the_way_is_read_beside_other_words_and_says_how_long_it_holds(text, ask):
    """Тулам музыки: способ в заказе сета, рядом с правкой; ``lasting`` — надолго, ``wide`` — на весь вечер."""
    assert render_ask(text) == ask


@pytest.mark.parametrize("text", [
    "поставь живые песни Цоя", "сыграй готовое к танцам", "поставь трек про живых", "поставь готовый к танцам сет",
])
def test_weak_words_beside_foreign_ones_are_about_the_song(text):
    assert render_ask(text) is None


def test_ready_records_need_the_word_track_or_from_beside_foreign_words():
    assert render_ask("поставь сет про космос из готовых").mode == READY
    assert render_ask("поставь готовые песни Цоя").mode == READY


@pytest.mark.parametrize("side", kn.RENDER_SIDES)
def test_every_word_of_a_way_names_it(side):
    """Таблица не врёт сама себе: каждая запись способа узнаётся — слабой хватает «играй … треки»."""
    words = kn.RENDER_SIDES[side]
    for entry in (*words.one, *words.many, *words.firm):
        assert render_ask(f"играй дальше {entry}").mode == side, entry


def test_tables_are_plain_words_and_an_entry_has_one_meaning():
    """Записи — строчные слова без «ё» и знаков; одна запись — один вид: иначе её смысл решал бы порядок строк."""
    sides = [entry for words in kn.RENDER_SIDES.values() for entry in (*words.one, *words.many, *words.firm)]
    speech = [entry for entries in kn.RENDER_SPEECH.values() for entry in entries]
    entries = sides + speech
    assert len(entries) == len(set(entries))
    for entry in entries:
        assert entry == " ".join(entry.lower().replace("ё", "е").split())
        assert entry.replace(" ", "").isalpha(), entry


def test_every_phrase_of_the_change_is_there_for_every_way():
    """Что робот ответит, решает код: фраза есть у каждого места и способа (``no_ready`` — только где нужны готовые)."""
    assert set(kn.RENDER_PHRASES) == {"all", "set", "queued", "both", "same", "no_ready"}
    for place, phrases in kn.RENDER_PHRASES.items():
        assert set(phrases) == ({READY, MIX} if place == "no_ready" else {LIVE, READY, MIX}), place
        assert all(text.endswith(".") for text in phrases.values())
    assert kn.RENDER_LASTS_S > 3600
