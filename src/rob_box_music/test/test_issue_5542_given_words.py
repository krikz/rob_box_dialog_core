"""«Хором спой эту песню» после рэпа (rob_box_project#5542): хор поёт прочитанный текст, а не другой на его тему.

Тексты придуманы для проверки. Модель здесь заданная: от неё нужны только ударения, название, лад и темп.
"""

import pytest

from rob_box_music.arrange import given_words as gw
from rob_box_music.arrange.choir_form import sing_form
from rob_box_music.arrange.new_song import SongText, new_form
from rob_box_music.arrange.song_words import SONG_COPIES, STRESS_SCHEMA
from rob_box_music.arrange.verse import COMMON
from test_issue_5542_new_song import REFRAIN, VERSE_ONE, VERSE_TWO, engine

RAP = """Утро в мастерской, паяльник греет жало,
Канифоль дымит, как будто мало.
Мастер держит плату, я держу провода,
Контакт отвалился — ну вот, беда.
Кот на верстаке уронил мультиметр,
Проверил он дорожку — обрыв на сантиметр.
Ночь мы не спали, прошивку заливали,
А в пять утра колёса поехали.
Робот катится, светит в темноту,
Мы кричим «ура», чай на плиту."""
STORY = """Жил в мастерской маленький робот, который очень боялся темноты и каждый вечер включал старую лампу у окна.
Однажды лампа перегорела, и робот остался один, но тут из-за верстака вышел кот и сел рядом с ним.
С тех пор робот темноты не боится: он знает, что рядом всегда кто-нибудь мурлычет."""


def _model(*answers):
    asked = []

    def ask(asks):
        asked.append(list(asks))
        return [answers[index] if index < len(answers) else None for index in range(len(asks))]

    return ask, asked


def test_a_rap_is_sung_word_for_word():
    text = gw.verses_of(RAP)
    said = [gw.clean_line(line) for line in RAP.splitlines()]
    assert (text.verse, text.second, text.chorus) == (tuple(said[:4]), tuple(said[4:6]), tuple(said[6:]))


@pytest.mark.parametrize("count, second", [
    (4, (0, 4)), (8, (0, 4)), (9, (0, 4)), (12, (4, 8)), (16, (4, 12)), (24, (4, 12)),
])
def test_the_lines_between_the_first_and_the_last_four_are_the_second_verse(count, second):
    """Середины нет — второй куплет повторяет первый; она длиннее двух четверостиший — лишнее не поётся."""
    ends = "домой зимой прямой немой".split()  # рифма есть у каждой
    numbers = "раз два три пять шесть семь девять".split()
    lines = [f"Строка {numbers[at % 7]} бежит {ends[at % 4]}" for at in range(count)]
    text = gw.verses_of("\n".join(lines))
    assert text.verse == tuple(lines[:4]) and text.chorus == tuple(lines[-4:])
    assert text.second == tuple(lines[slice(*second)])


def test_a_line_too_long_for_two_bars_is_sung_as_two():
    long = "Мы едем, едем, едем в далёкие края, хорошие соседи, счастливые друзья"
    text = gw.verses_of("\n".join([long] * 2))
    assert text.verse == ("Мы едем, едем, едем в далёкие края,", "хорошие соседи, счастливые друзья") * 2


VERSE, OTHER, REFRAIN_LINES = (
    ["Мы собрали робота из старых проводов", "Он проехал полквартала и к работе он готов"],
    ["Колесо скрипит на ямах, лампочка горит", "Кот сидит на батарее и на нас глядит"],
    ["Едем, едем, дом всё ближе, фонари горят", "Мы везём с собой отвёртку и весёлый взгляд"],
)


def _halved(*couplets):
    return tuple(part for couplet in couplets for line in couplet for part in gw._halves(line))


def test_long_lines_are_sung_by_halves_and_the_couplets_stay_whole():
    """Строка рэпа в шестнадцать слогов — четыре такта: куплет — первые две, припев — последние две."""
    text = gw.verses_of("\n".join([*VERSE, *OTHER, *VERSE[::-1], *REFRAIN_LINES]))
    assert (text.verse, text.chorus) == (_halved(VERSE), _halved(REFRAIN_LINES))
    assert text.second == _halved(OTHER, VERSE[::-1])
    assert all(line.count(" ") >= 1 for line in text.lines)


@pytest.mark.parametrize("line, halves", [
    ("Кофе пусть будет горячим, а день — лёгким, как рассвет",
     ["Кофе пусть будет горячим,", "а день лёгким, как рассвет"]),
    ("Ты улыбнись, и станет ясно: никого дороже нет", ["Ты улыбнись, и станет ясно", "никого дороже нет"]),
])
def test_a_long_line_is_cut_at_its_pause(line, halves):
    assert list(map(gw.clean_line, gw._halves(line))) == halves


def _stanza(*ends):
    starts = ("Паяльник греется", "А мастер на заре", "И лампа над столом", "Мы рядом")
    return [f"{start} {end}" for start, end in zip(starts, ends)]


ONE, TWO = _stanza("в ночи", "молчит", "горит", "стучим"), _stanza("опять", "не спать", "сиять", "стоять")
CHORUS = _stanza("домой", "со мной", "зимой", "гурьбой")


@pytest.mark.parametrize("order", [(ONE, CHORUS, TWO, CHORUS), (CHORUS, ONE, CHORUS, TWO, CHORUS), (ONE, TWO, CHORUS)])
def test_the_refrain_of_the_text_is_the_refrain_of_the_song(order):
    text = gw.verses_of("\n".join(line for stanza in order for line in stanza))
    assert (text.verse, text.second, text.chorus) == (tuple(ONE), tuple(TWO), tuple(CHORUS))


@pytest.mark.parametrize("given", [
    STORY, "Раз.\nДва.", "", "We will rock you\n" * 6, "\n".join(["Кот", "Дом у моря", "Лампа", "Снег идёт"] * 2),
])
def test_what_is_not_a_verse_is_left_to_the_poets(given):
    assert gw.verses_of(given) is None


def test_the_model_only_puts_the_stresses_and_names_the_song():
    ask, asked = _model({"words": ["у́тро", "пая́льник"]}, {"title": "Паяльник греет", "mood": "minor", "pace": "slow"})
    song = gw.sing_given(ask, "спой хором эту песню", RAP)
    (questions,) = asked
    assert [question.schema for question in questions] == [STRESS_SCHEMA, gw._LOOK_SCHEMA]
    assert song.verse[0] == "У́тро в мастерской, пая́льник греет жало,"
    assert (song.title, song.mood, song.pace) == ("Паяльник греет", "minor", "slow")


@pytest.mark.parametrize("given, pace", [(RAP, "medium"), ("\n".join(ONE + TWO + CHORUS), "fast")])
def test_dense_lines_are_not_sung_as_a_dance(given, pace):
    ask, _asked = _model({"words": []}, {"title": "", "mood": "major", "pace": "fast"})
    assert gw.sing_given(ask, "спой хором эту песню", given).pace == pace


def test_without_an_answer_the_verse_is_still_sung():
    ask, _asked = _model()
    song = gw.sing_given(ask, "спой хором эту песню", RAP)
    assert song.verse == gw.verses_of(RAP).verse and (song.title, song.mood, song.pace) == ("", "major", "medium")


def test_a_story_goes_to_the_poets():
    ask, asked = _model()
    assert gw.sing_given(ask, "спой хором эту сказку", STORY) is None
    assert len(asked[0]) == SONG_COPIES and "боялся темноты" in asked[0][0].user


@pytest.mark.parametrize("seed", range(4))
def test_a_long_second_verse_goes_round_the_tune_of_the_first(seed):
    """Восемь строк рэпа — шестнадцать тактов: гармония и напев куплета повторяются."""
    text = SongText(VERSE_ONE, REFRAIN, (*VERSE_TWO, *VERSE_ONE))
    form = new_form(text, {line: engine(line) for line in text.lines}, seed)
    first, second = form.parts[1], form.parts[3]
    assert second.bars == 2 * first.bars == 8 * COMMON.bars
    tones = [chord[2] for chord in second.chords]
    assert tones[:8] == tones[8:] == [chord[2] for chord in first.chords]
    plan = sing_form(form, style="band")
    assert plan.bars == sum(part.bars for part in form.parts)
