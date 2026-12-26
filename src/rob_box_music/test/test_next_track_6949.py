"""«Следующий трек» под сетом читает код (rob_box_project#6949).

Живой прогон 26.12.2026: «Робот, следующий трек» — модель ответила «Следующий по плану — «Control». Переключаюсь.», и
ничего не переключилось. Путь хода отдаётся, только когда вся реплика об этом: слово вне таблиц — реплику читает модель.
"""

import pytest

from rob_box_music import knowledge as kn
from rob_box_music.next_track import NEXT_ROUTE, asks_back, asks_next, next_route
from rob_box_music.render_mode import render_route
from rob_box_music.track_edit import edit_route


@pytest.mark.parametrize("text", [
    "Робот, следующий трек", "следующий", "давай следующий", "включи следующую песню", "следующая песня!",
    "поставь следующий трек, пожалуйста", "можешь включить следующий трек?", "ну давай уже следующий",
    "переключи на следующий", "перейди к следующему треку", "Диджей, следующий!", "я хочу следующий трек",
    "хватит этого трека, давай следующий", "этот скучный, следующий", "некст", "скипни", "скипни этот трек",
    "переключи трек", "пропусти этот трек", "пропусти эту", "смени трек", "поменяй песню", "смени музыку",
    "поставь другую песню", "давай другой трек", "надоел этот трек, поставь другой трек", "Роббокс, следующий трэк",
])
def test_the_whole_phrase_asks_for_the_next_track(text):
    assert asks_next(text) and next_route(text, in_set=True) == NEXT_ROUTE
    assert next_route(text, in_set=False) == ""  # сета нет: следующего трека не бывает, что поставить — решает модель


@pytest.mark.parametrize("text", [
    # вопрос
    "какой следующий трек?", "следующий трек какой", "это следующий трек?", "когда следующий трек", "что дальше",
    # о другом
    "следующий вопрос", "следующая точка", "следующий сет", "перейди к следующей", "ты следующий", "я следующий",
    "давай следующего", "пропусти меня", "пропусти вперёд", "смени тему", "следующий трек будет про любовь",
    # заказ другой музыки или правка играющей
    "смени песню на Катюшу", "давай следующую повеселее", "поставь другую", "поставь другую музыку", "поставь музыку",
    "переключи на рок", "спой другую песню", "трек быстрее", "убери бас", "дальше вживую", "повтори трек",
    # отказ и стоп
    "не надо следующий трек", "не переключай трек", "хватит музыки", "выключи музыку",
    # предмет не назван
    "переключи", "пропусти", "дальше", "давай дальше", "этот трек надоел", "", "Робот",
])
def test_other_words_are_left_to_the_model(text):
    """Мутация: считать просьбой любое «следующий» — «перейди к следующей» (картине) сменило бы трек."""
    assert not asks_next(text) and next_route(text, in_set=True) == ""


@pytest.mark.parametrize("text", [
    "Робот, вернись к сету", "верни сет", "верни сэт обратно", "давай обратно сет", "вернись к диджей сету",
    "продолжай сет", "Робот, продолжай диджейский сет", "давай дальше сет", "хватит, вернись к сету",
    "хватит этой песни, вернись к сету", "надоела эта песня, верни сет", "вернись к вечеринке, пожалуйста",
    "ладно, верни диджей-сет", "ну всё, поехали обратно в сет", "можешь вернуться к своему сету?",
])
def test_the_set_that_waits_is_called_back(text):
    """Прогон 26.12: сет ждал конца «Калинки», на «вернись к сету» модель сказала, что он вернётся сам."""
    assert asks_back(text) and next_route(text, in_set=False, waits=True) == NEXT_ROUTE
    assert not asks_next(text) and next_route(text, in_set=True) == ""  # сет играет: возвращаться неоткуда


@pytest.mark.parametrize("text", [
    "вернись", "Робот, вернись на базу", "вернись к столу", "продолжай", "продолжай рассказывать", "дальше",
    "верни музыку", "верни бас", "не возвращайся к сету", "когда вернёшься к сету?", "а сет вернётся?",
    "после песни вернись к сету", "доиграй и вернись к сету", "вернись к сету про космос", "продолжай сет на рок",
    "вернись к сету и сделай погромче", "расскажи дальше про сет", "сет", "поставь сет", "",
])
def test_the_set_is_not_called_back_by_other_words(text):
    """Мутация: не требовать слова «сет» — «вернись на базу» и «продолжай» увели бы песню с деки."""
    assert not asks_back(text) and next_route(text, in_set=False, waits=True) == ""


def test_the_next_track_calls_the_waiting_set_too():
    assert next_route("Робот, следующий трек", in_set=False, waits=True) == NEXT_ROUTE


@pytest.mark.parametrize("speech", [kn.NEXT_SPEECH, {**kn.BACK_SPEECH, "next": kn.NEXT_SPEECH["spare"]}])
def test_the_tables_do_not_fight(speech):
    """Слово стоит в одной таблице: иначе его смысл решал бы порядок таблиц."""
    words = [word for entries in speech.values() for word in entries]
    assert len(words) == len(set(words))
    assert all(word == word.lower() and "ё" not in word for word in words)


@pytest.mark.parametrize("text", ["Робот, следующий трек", "переключи трек", "смени музыку"])
def test_it_is_neither_an_edit_nor_a_way_to_play(text):
    """Хост спрашивает грамматики по очереди: у «следующего трека» другая не отзывается."""
    assert edit_route(text, playing=True) == "" and render_route(text, in_set=True) == ""


def test_every_outcome_has_its_phrase():
    assert set(kn.NEXT_PHRASES) == {"now", "coming", "building", "last", "single", "silence"}
    assert all(phrase.endswith((".", "!")) for phrase in kn.NEXT_PHRASES.values())
