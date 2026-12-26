"""Мелодия голосом зверя (rob_box_project#5542): кого просят спеть и что остаётся от просьбы."""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.beast_ask import ALL_BEASTS, BEAST_SINGERS, beast_singer, without_beast
from rob_box_dialog.choir_ask import choir_asked, choir_name, choir_rap


@pytest.mark.parametrize("text, singer, name", [
    # живой ход 26.12.2026 12:32:00Z: распознаватель написал дательный падеж вместо творительного
    ("робот спой аллигаторам какую нибудь интересную мелодию", "аллигатор", "интересную мелодию"),
    ("спой калинку аллигатором", "аллигатор", "калинку"),
    ("робот птичкой спой калинку пожалуйста", "птица", "калинку"),
    ("спой голосом тюленя в лесу родилась ёлочка", "тюлень", "в лесу родилась елочка"),
    ("спой как слон катюшу", "слон", "катюшу"),
    ("сыграй калинку крокодилом", "аллигатор", "калинку"),
    ("пропой мелодию слоном", "слон", ""),
    ("спой хором зверей калинку", ALL_BEASTS, "калинку"),
    ("робот, хором зверей", ALL_BEASTS, ""),
    ("спой калинку птичкой и слоном", ALL_BEASTS, "калинку"),
    ("прорычи калинку аллигатором", "аллигатор", "прорычи калинку"),
])
def test_beast_named_as_the_singer_leads_a_choir_order(text, singer, name):
    assert beast_singer(text) == singer
    assert choir_asked(text) and kn.sing_family("live:song", text=text) == "choir"
    assert choir_name(text) == name


@pytest.mark.parametrize("text", [
    "спой песню про слона", "спой песню о птице", "спой птичку", "спой с птичкой", "спой песню слон", "не пой птичкой",
    "как поёт птица", "он был слоном", "спой хором калинку", "что ест слон", "",
])
def test_a_beast_that_is_a_theme_a_title_or_a_question_does_not_sing(text):
    assert beast_singer(text) == ""
    assert without_beast(text) == text


@pytest.mark.parametrize("text", ["порычи аллигатором", "зачитай что нибудь аллигатором", "скажи птицей привет",
                                  "изобрази слона", "прорычи аллигатором", "как говорит слон"])
def test_a_cry_is_still_the_ready_sound(text):
    assert beast_singer(text) == ""
    assert kn.sing_family("", text=text) == "creature"


def test_every_singer_is_a_creature_of_the_engine():
    creatures = pytest.importorskip("rob_box_music.arrange.creatures")
    assert set(BEAST_SINGERS.values()) == {*creatures.CREATURES, creatures.ZOO}
    assert set(BEAST_SINGERS) - {ALL_BEASTS} == set(kn.CREATURE_FORMS)


@pytest.mark.parametrize("text, rap", [
    ("зачитай рэпчик хором", True),  # живой ход 26.12.2026 12:29:41Z: хор спел песню
    ("хором прочитай рэп про енота", True), ("спой хором эту песню", False), ("зачитай рэп про хор", False),
    ("зачитай рэп", False),
])
def test_choir_rap_is_read_not_sung(text, rap):
    assert choir_rap(text) is rap
