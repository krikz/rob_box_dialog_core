"""Слова новой песни хора (rob_box_project#5542): что код берёт из ответа модели и какую песню выбирает.

Модель пишет быстро, но сбивается: строка длиннее, ударение подогнано под размер («Пе́тух»), рифмы нет. Здесь её ответы
заданы, проверяется отбор.
"""

import json

import pytest

from rob_box_music.arrange.new_song import SongText
from rob_box_music.arrange.song_words import (DACTYL, EDITOR_SCHEMA, FEET, GIVEN_CHARS, SONG_COPIES, SONG_SCHEMA,
                                              STRESS_SCHEMA, TROCHEE, clean_line, line_cost, read_song, rhyme_cost,
                                              song_cost, stressed, write_song)

GOOD = {
    "title": "Утренний автобус", "mood": "major", "pace": "fast",
    "verse": ["Наш авто́бус в семь утра́", "Е́дет ме́дленно с двора́", "Все зева́ют у окна́", "Ночь была́ совсе́м без сна"],
    "chorus": ["Эй, шофёр, дава́й вперёд", "Пусть авто́бус весь поёт", "Кто просну́лся, подпева́й", "Остано́вку не зева́й"],
    "second": ["Ба́бушка с коро́бкой роз", "Рассмеши́ла нас до слёз", "Вме́сто ска́зок и газе́т", "Раздала́ нам сто конфе́т"],
}
LONG = {**GOOD, "title": "Длинная", "verse": ["Наш хоро́ший авто́бус в семь утра́", *GOOD["verse"][1:]]}


def _answers(poets, stresses=None, order=None):
    """Модель: на первый заход отвечают поэты, на второй — ударения каждой песни и редактор последним."""
    asked = []

    def ask(asks):
        asked.append(list(asks))
        if len(asked) == 1:
            return [*poets, *[None] * (len(asks) - len(poets))]
        return [*(stresses or [None] * (len(asks) - 1)), order]

    return ask, asked


# --- строка ---


@pytest.mark.parametrize("said, sung", [
    ("Наш авто́бус в 7 утра́!", "Наш авто́бус в утра́!"),  # цифру движок не прочтёт
    ("Ёлка́ (хор) стои́т", "Ёлка хор стои́т"),  # «ё» ударная сама, скобки не поются
    ("Дo cвидaнья", "До свиданья"),  # латинские двойники русских букв
    ("подпева'й ,  друг", "подпева́й, друг"),  # чужой знак ударения и пробел перед запятой
    ("до́м сто́ит", "дом сто́ит"),  # у односложного слова знак лишний
])
def test_a_line_is_cleaned_for_the_engine(said, sung):
    assert clean_line(said) == sung


@pytest.mark.parametrize("line, cost", [
    ("Наш авто́бус в семь утра́", 0.0),
    ("На окне́ сиди́т Барси́к", 0.0),
    ("Наш хоро́ший авто́бус в семь утра́", 10.0),  # три лишних слога, два ударения мимо
    ("Наш автобу́с в семь утра́", 2.0),  # одно ударение мимо места
    ("Наш автобус в семь утра́", 0.5),  # ударение неизвестно
    ("Вот стои́т дожди́к", 4.0),  # двух слогов не хватает
])
def test_a_line_out_of_metre_costs(line, cost):
    assert line_cost(line) == cost


def test_a_soft_ending_costs_more_than_a_strong_one():
    assert line_cost("Мы пое́дем на рабо́ту") > line_cost("Мы пое́дем в го́род вновь")


@pytest.mark.parametrize("line, number, cost", [
    ("До́брое у́тро, сосе́ди", 0, 0.0),
    ("До́брое у́тро, сосе́д", 1, 0.0),
    ("До́брое у́тро, сосе́д", 0, 3.5),  # слога не хватает, и строка кончается ударным
    ("До́брое у́тро, сосе́ди", 1, 3.5),
    ("Наш авто́бус в семь утра́", 1, 2.0),  # хорей: «авто́бус» не на своём месте при любом затакте
    ("Я приношу́ тебе́ ча́шку", 0, 0.0),  # «тебе́» между сильными местами: местоимение ударение уступает
    ("Я приношу́ песо́к в ча́шку", 0, 1.0),  # на том же месте слово с весом: терпимо, но хуже
    ("Снег бе́лый па́дает ти́хо", 0, 1.0),
])
def test_a_stress_after_two_syllables_is_another_metre(line, number, cost):
    assert line_cost(line, DACTYL, number) == cost
    assert line_cost("До́брое у́тро, сосе́д", TROCHEE) > 0.0


@pytest.mark.parametrize("foot", FEET, ids=["хорей", "дактиль"])
def test_the_poet_is_shown_a_flawless_song(foot):
    """Модель повторяет размер и рифму образца: сбой в нём станет сбоем в песне."""
    start = foot.system.index('{"title"')
    song = read_song(json.loads(foot.system[start:foot.system.index("}", start) + 1]))
    assert song_cost(song) == 0.0


@pytest.mark.parametrize("first, second, cost", [
    ("семь утра́", "со двора́", 0.0),
    ("дрему́чий лес", "до небе́с", 0.0),
    ("Дед Моро́з", "нам принёс", 0.0),  # «ё» и «о» на слух одно
    ("на поро́г", "без доро́г", 0.0),
    ("сте́клен снег", "до́брый век", 0.0),  # «г» на конце глухая
    ("под окно́м", "на бале́т", 3.0),
    ("наш дом", "новый дом", 3.0),  # слово само с собой
    ("смея́ться", "купа́ться", 0.0),
])
def test_a_rhyme_is_heard_not_read(first, second, cost):
    assert rhyme_cost(first, second) == cost


# --- ударения ---


def test_the_stress_is_taken_from_a_question_without_metre():
    text = SongText(("Пе́тух пе́сню нам пое́т",), ("Наш за́мок стои́т",), ("Ёлка",))
    fixed = stressed(text, {"words": ["пету́х", "пе́сню", "поёт", "за́мок/замо́к", "стои́т"]})
    assert fixed.verse == ("Пету́х пе́сню нам пое́т",)  # «пое́т» и «поёт» — разные записи: слово остаётся как было
    assert fixed.chorus == ("Наш за́мок стои́т",)
    assert fixed.second == ("Ёлка",)


def test_an_unanswered_question_leaves_the_poets_stress():
    text = SongText(("Пе́тух",), ("Кот",), ("Дом",))
    assert stressed(text, None) == text


# --- песня ---


@pytest.mark.parametrize("broken", [
    None, {}, {**GOOD, "verse": GOOD["verse"][:3]}, {**GOOD, "chorus": "Эй, шофёр"}, {**GOOD, "second": ["…"] * 4},
])
def test_an_answer_without_four_lines_is_not_a_song(broken):
    assert read_song(broken) is None


def test_a_song_is_read_with_its_mood_and_pace():
    song = read_song({**GOOD, "mood": "весёлая", "pace": None, "title": "Утренний авто́бус."})
    assert (song.mood, song.pace, song.title) == ("major", "medium", "Утренний автобус")
    assert read_song(GOOD).pace == "fast"
    assert song_cost(read_song(GOOD)) == 0.0


def test_poets_are_asked_at_once_then_stress_and_the_editor():
    ask, asked = _answers([GOOD, LONG])
    song = write_song(ask, "сочини песню про автобус и спой хором", "утренний автобус")
    poets, checks = asked
    assert len(poets) == SONG_COPIES and all(item.schema is SONG_SCHEMA for item in poets)
    assert all(item.temperature > 0.0 for item in poets) and {item.system for item in poets} == {
        foot.system for foot in FEET}  # песни разные, и размеров у них два
    assert "сочини песню про автобус и спой хором" in poets[0].user and "утренний автобус" in poets[0].user
    assert [item.schema for item in checks] == [STRESS_SCHEMA, STRESS_SCHEMA, EDITOR_SCHEMA]
    assert not any(item.temperature for item in checks)
    assert song.title == "Утренний автобус"


def test_the_editor_chooses_among_equal_songs():
    other = {**GOOD, "title": "Другая"}
    ask, _asked = _answers([GOOD, other], order={"order": [2, 1]})
    assert write_song(ask, "песню").title == "Другая"


def test_a_broken_metre_outweighs_the_editor():
    """Мутация: _BEHIND = 100 — редактор хвалит песню, которую не спеть."""
    ask, _asked = _answers([GOOD, LONG], order={"order": [2, 1]})
    assert write_song(ask, "песню").title == "Утренний автобус"


def test_a_stress_forced_by_the_metre_is_found_out():
    """«Пе́тух» ложится в размер, а «пету́х» — нет: песня с ним проигрывает той, где ударения верные."""
    forced = {**GOOD, "title": "Петух", "verse": ["Пе́тух пе́сню нам пропе́л", "Он на кры́ше посиде́л", *GOOD["verse"][2:]]}
    ask, _asked = _answers([forced, GOOD], stresses=[{"words": ["пету́х"]}, None], order={"order": [1, 2]})
    assert write_song(ask, "песню").title == "Утренний автобус"


def test_a_ready_text_is_put_into_verse_and_not_replaced():
    """«Хором спой эту песню» после рэпа: прочитанное уходит и поэтам, и редактору."""
    rap = "Паяльник греется, припой течёт, " * 200
    ask, asked = _answers([GOOD])
    assert write_song(ask, "спой хором эту песню", given=rap) is not None
    poets, checks = asked
    for question in (*poets, checks[-1]):
        assert rap[:100] in question.user and len(question.user) < GIVEN_CHARS + 1000
    ask, asked = _answers([GOOD])
    write_song(ask, "спой хором", given=" ")
    assert "Переложи" not in asked[0][0].user


def test_without_a_model_there_is_no_song():
    ask, asked = _answers([])
    assert write_song(ask, "песню") is None
    assert len(asked) == 1  # проверять нечего
