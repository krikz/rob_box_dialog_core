"""Реплика диджея на переходе (ADR-0149 §12 В2, решение Шифу 06.10): факты кода, шаблоны, схема и валидатор."""

import pytest

from rob_box_music import dj_line as dl

NAMES = ("Super Mario Bros", "Тетрис", "Аладдин", "Марио")
TETRIS = dl.LineFacts(2, 4, "Марио, Тетрис, Аладдин", "Тетрис", 4, 3, NAMES)


@pytest.mark.parametrize("facts, phase", [
    (dl.LineFacts(1, 4, "т", None, 4), "opening"),
    (dl.LineFacts(4, 4, "т", None, 2, 5), "final"),
    (dl.LineFacts(3, 4, "т", None, 5, 4), "peak"),
    (dl.LineFacts(2, 4, "т", None, 4, 3), "rise"),
    (dl.LineFacts(3, 10, "т", None, 3, 4), "down"),
    (dl.LineFacts(3, 10, "т", None, 3, 3), "steady"),
])
def test_phase_comes_from_plan_energy_and_position(facts, phase):
    assert facts.phase == phase


def test_facts_for_takes_neighbour_energy_from_plan():
    facts = dl.facts_for(3, 4, "т", "Тетрис", [4, 5, 2, 2])
    assert (facts.energy, facts.prev_energy, facts.phase) == (2, 5, "down")
    assert dl.facts_for(4, 4, "т", None, [4, 5, 2, 2]).phase == "final"


def test_template_names_the_hook_number_and_total():
    line = dl.template_line(TETRIS, seed=0)
    assert "Тетрис" in line and "2 из 4" in line
    assert "Марио" not in line  # в шаблоне — только факт трека


def test_template_without_hook_says_no_melody_name():
    facts = dl.LineFacts(2, 4, "космос", None, 4, 3)
    for seed in range(6):
        line = dl.template_line(facts, seed)
        assert line and "{" not in line


def test_final_track_template_says_final():
    facts = dl.LineFacts(4, 4, "т", "Аладдин", 2, 5)
    assert all(("Финал" in dl.template_line(facts, s) or "Последний" in dl.template_line(facts, s))
               for s in range(6))


def test_template_does_not_repeat_previous_line():
    first = dl.template_line(TETRIS, seed=7)
    assert dl.template_line(TETRIS, seed=7, last=first) != first


def test_long_theme_is_not_substituted():
    facts = dl.LineFacts(1, 4, "мегасет для игроков из RTTTL-мелодий разных игр", None, 4)
    assert "theme" not in facts.values()
    assert all("мегасет" not in dl.template_line(facts, s) for s in range(4))


def test_llm_line_gets_facts_from_code():
    assert dl.validate_line("Трек {no} из {total}: качаем под {hook}!", TETRIS) == "Трек 2 из 4: качаем под Тетрис!"


@pytest.mark.parametrize("text, reason", [
    ("Сейчас играет Марио, держитесь!", "name"),  # другая мелодия буквами
    ("Качаем под Тетрис!", "name"),  # даже верное название — только подстановкой
    ("Аладдина ждали? Он здесь!", "name"),  # падеж не спасает
    ("Трек 3 из 4!", "digits"),
    ("Это {song}!", "field"),
    ("{hook} и снова {hook}!", "field"),
    ("а" * (dl.LINE_MAX + 1), "length"),
    ("", "empty"),
    (None, "empty"),
    ("Скобка { не закрыта", "braces"),
])
def test_validator_rejects_claims_outside_facts(text, reason):
    with pytest.raises(dl.LineInvalid) as err:
        dl.validate_line(text, TETRIS)
    assert err.value.reason == reason


def test_hook_placeholder_is_invalid_when_track_has_no_melody():
    with pytest.raises(dl.LineInvalid):
        dl.validate_line("Под {hook}!", dl.LineFacts(2, 4, "т", None, 4, 3))


def test_generic_title_words_stay_allowed():
    assert dl.validate_line("Супер, поехали дальше!", TETRIS) == "Супер, поехали дальше!"


#: Свёртка робота пишет латиницей: «трек» и «Trek», «старт» и «Star» для неё начинаются одинаково.
_LATIN = str.maketrans(dict(zip("абвгдезиклмнопрстуфхы", "abvgdeziklmnoprstufhy")))
STAR_TREK = dl.LineFacts(2, 4, "космос", "Star Trek", 4, 3, ("Star Trek", "Star Wars"))
#: Последний трек сета, в чьём списке есть «финал», «энергия» и «волна» названиями мелодий.
LAST_TRACK = dl.LineFacts(4, 4, "космос", "Star Trek", 2, 4, ("Star Wars - Final", "Energy", "Volna"))


def latin(text):
    return dl.plain_fold(text).translate(_LATIN)


@pytest.mark.parametrize("text, line", [
    ("Трек {no} из {total} — {hook}!", "Трек 2 из 4 — Star Trek!"),
    ("Следующий трек летит к звёздам!", "Следующий трек летит к звёздам!"),
    ("Старт! Диджей на месте.", "Старт! Диджей на месте."),
])
def test_own_words_of_a_dj_are_not_names_of_the_set(text, line):
    """9 из 17 фраз за неделю журнала отвергнуты за «трек»: в сете был «Star Trek»."""
    assert dl.validate_line(text, STAR_TREK, latin) == line


@pytest.mark.parametrize("text", (
    "Финальный трек сета — {hook}!", "Финал! Провожаем {theme}.", "Энергия на спад, но держим волну!",
))
def test_words_of_the_phase_are_not_names_of_the_set(text):
    """Фазу «финальный трек сета» модели называет код — её слова не могут быть чужим названием."""
    assert dl.validate_line(text, LAST_TRACK, latin) == text.format(hook="Star Trek", theme="космос")


@pytest.mark.parametrize("text", ("Дальше стар трек!", "Это Star Wars!", "Стартуем под Стар Варс"))
def test_the_name_itself_is_still_only_a_placeholder(text):
    with pytest.raises(dl.LineInvalid) as err:
        dl.validate_line(text, STAR_TREK, latin)
    assert err.value.reason == "name"


def test_asking_about_a_track_is_not_asking_about_star_trek():
    assert not dl.mentions("Star Trek", "когда будет другой трек", latin)
    assert dl.mentions("Star Trek", "когда будет стар трек", latin)


def test_prompt_does_not_offer_a_theme_too_long_to_substitute():
    """Подстановки длинной темы нет, а промпт её предлагал: фраза модели с ``{theme}`` отвергалась."""
    _system, user = dl.prompt(dl.LineFacts(1, 4, "мегасет для игроков из мелодий разных игр", None, 4))
    assert "мегасет" in user and "{theme} нельзя" in user and "{theme} =" not in user


def test_schema_is_one_short_string():
    schema = dl.schema()
    assert schema["required"] == ["line"] and not schema["additionalProperties"]
    assert schema["properties"]["line"]["maxLength"] == dl.LINE_MAX
    assert dl.tool()["function"]["name"] == dl.SUBMIT_TOOL
    with pytest.raises(dl.LineInvalid):
        dl.payload_line({"line": "x", "extra": 1})


def test_prompt_shows_facts_and_forbids_writing_them():
    system, user = dl.prompt(TETRIS, persona="Робби")
    assert "диджей Робби" in system and "{hook}" in system
    assert "«Тетрис»" in user and "подъём" in user and "{total} = 4" in user


def test_mentions_uses_validator_name_key():
    assert dl.mentions("Марио", "когда будет марио?") and dl.mentions("Аладдин", "где аладдина треки")
    assert not dl.mentions("Super Mario Bros", "супер, где тетрис?")


SET = {"track_no": 2, "tracks": 4, "melody": "Тетрис", "next_melodies": ["Аладдин", "Контра"], "not_found": ["Марио"]}


def test_now_playing_text_is_built_from_facts():
    assert dl.now_playing_text(SET) == ("Сейчас играет «Тетрис». Дальше по плану: «Аладдин», «Контра». "
                                        "Не нашлось в библиотеке: «Марио».")
    assert "свой мотив" in dl.now_playing_text({"track_no": 1, "tracks": 4, "melody": ""})


def test_when_text_answers_only_from_facts():
    assert dl.when_text(SET, "контру") == "«Контра» по плану через 2 трека — трек 4."
    assert dl.when_text(SET, "марио").startswith("«Марио» в библиотеке мелодий не нашлось")
    assert dl.when_text(SET, "тетрис").startswith("«Тетрис» играет прямо сейчас — трек 2 из 4")
    assert dl.when_text(SET, "зельда") is None


def test_when_text_on_last_track_of_two_track_set():
    last = {"theme": "Марио, Тетрис", "track_no": 2, "tracks": 2, "melody": "Марио Ворлд",
            "played": [[1, "Тетрис"]], "next_melodies": [], "not_found": []}
    expected = "«Тетрис» уже был — трек 1. «Тетрис» в этом сете больше не будет по плану — это последний трек сета."
    assert dl.when_text(last, "тетрис") == expected
    assert dl.when_text(last, "марио").startswith("«Марио Ворлд» играет прямо сейчас — трек 2 из 2")
    assert dl.now_playing_text(last) == "Сейчас играет «Марио Ворлд». Это последний трек сета."


def test_when_text_next_only_when_next_track_is_composed_with_it():
    first = {"theme": "Марио, Тетрис", "track_no": 1, "tracks": 2, "melody": "Тетрис", "played": [],
             "next_melodies": ["Марио Ворлд"], "next_known": False}
    assert dl.when_text(first, "марио") == "«Марио Ворлд» по плану через 1 трек — трек 2."
    assert dl.when_text({**first, "next_known": True}, "марио") == "«Марио Ворлд» будет следующим — трек 2."
    # тема названа, а в оставшихся треках этого нет — «больше не будет», не выдумка
    assert dl.when_text({**first, "next_melodies": []}, "марио") == ("«Марио» в этом сете больше не будет по плану — "
                                                                     "до конца сета 1 трек.")


def test_mojibake_hook_name_is_not_substituted():
    """rob_box_project#6831: название пака с кракозябрами — не подстановка {hook}; полузаполненное — чистая часть."""
    garbled = dl.LineFacts(2, 4, "т", "CyÐep Ð³yÐ", 4, 3)
    assert "hook" not in garbled.values()
    half = dl.LineFacts(2, 4, "т", "In the hall of the mountain-king / Ð.ÐÑÐг", 4, 3)
    assert half.values()["hook"] == "In the hall of the mountain-king"
