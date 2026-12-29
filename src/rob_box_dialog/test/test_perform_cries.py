"""Звери в сказке подают голос (:mod:`rob_box_dialog.plan.cries`): слово Шифу 26.12.2026 — «химера умеет животными
звуками работать, а мы это не используем»."""

import pytest

from perform_sim import LATENCY_MS, Sim
from rob_box_dialog.command import Performance
from rob_box_dialog.plan.cries import BEASTS, CRY_KEY, CRY_VOICE, cues, named
from rob_box_dialog.plan.perform import Cancel, PerformBlock, Say, context_block

ZOO = ("птица", "тюлень", "слон", "аллигатор", "волк", "медведь", "кошка")
TALE = (
    "Жил-был в жарких краях слон по имени Тоша.",
    "Он любил купаться и рано вставать.",
    "Однажды к реке пришёл серый волк.",
    "Волк попросил у слона воды.",
    "И они вместе пошли к реке.",
)


def told(perf, cries=ZOO, **kw):
    """Выступление с криками ``cries`` в симуляторе владельцев."""
    sim = Sim(perf, **kw)
    ids = iter(range(1, 1000))
    sim.block = PerformBlock(perf, "blk-perform", output_latency_ms=LATENCY_MS, new_id=lambda: f"s{next(ids):02d}",
                             log=sim.logs.append, cries=cries)
    return sim


def heard(sim):
    return [one.text for one in sim.heard]


def captions(texts, known=ZOO, **kw):
    return {spot: beast.caption for spot, beast in cues(texts, known, **kw).items()}


# -- кого называет сказка --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, caption", [
    ("Слонёнок спросил маму.", "(трубит слон)"),
    ("Пришла медведица с медвежатами.", "(рычит медведь)"),
    ("На ветке сидел старый снегирь.", "(поёт птица)"),
    ("Весна не по расписанию приходит, чирикнул воробей.", "(щебечет воробей)"),
    ("Прилетел Соловей-разбойник.", "(свистит соловей)"),
    ("У подножия горы жил дракон Вася.", "(ревёт дракон)"),
    ("Жил в третьей квартире кот Барсик.", "(мяукает кот)"),
    ("Он позвал пса.", "(лает пёс)"),
    ("И была у них курочка Ряба.", "(кудахчет курица)"),
    ("Летели на юг гуси-лебеди.", "(гогочет гусь)"),
    ("Надулся индюк и пошёл по двору.", "(кулдычет индюк)"),
    ("Осёл уселся на пенёк.", "(кричит ослик)"),
    ("Старый осел вздохнул.", "(кричит ослик)"),
    ("Проказница-мартышка взяла скрипку.", "(кричит обезьяна)"),
    ("За печкой запел сверчок.", "(стрекочет сверчок)"),
])
def test_a_beast_is_known_in_any_form(text, caption):
    assert [beast.caption for beast in named(text)] == [caption]


@pytest.mark.parametrize("text", [
    "Он уточнил дорогу и уткнулся в стену.",
    "Чудовищно хотелось есть, и он запел песню, которую пели все.",
    "Стал он слоняться по двору, жуя баранку.",
    "Тигран любил скворчащую яичницу.",
    "Был он голодный как волк и хитрый, словно лев.",
    "По листу ползла божья коровка, а книга лежала под мышкой.",
    "По ветке ползла гусеница, а рыцарь ослеп от снега и ослаб.",
    "Снег осел на ветках, и туман осел на траву.",
    "Дед закурил трубку и пошёл по оврагу.",
])
def test_a_word_that_only_looks_like_a_beast_keeps_silent(text):
    assert named(text) == []


def test_every_beast_answers_to_its_own_words_only():
    """Слово принадлежит одному зверю: иначе кто закричит, решал бы порядок строк."""
    words = [word for beast in BEASTS for word in (*beast.stems.split(), *beast.words.split())]
    assert len(words) == len(set(words)) and not any("ё" in word for word in words)
    assert len({beast.caption for beast in BEASTS}) == len(BEASTS)


# -- где кричать -----------------------------------------------------------------------------------------------------


def test_the_beast_cries_where_the_tale_first_names_it():
    assert captions(TALE) == {0: "(трубит слон)", 2: "(воет волк)"}


def test_only_the_cries_the_host_has():
    assert captions(TALE, known=("слон",)) == {0: "(трубит слон)"}
    assert captions(TALE, known=()) == {}


def test_every_new_beast_of_the_teremok_is_heard_but_not_the_whole_zoo():
    """В «Теремке» каждый абзац приводит нового зверя: крик за каждым, пока их не больше шести."""
    beasts = ["Пришёл слон.", "Пришёл волк.", "Пришёл медведь.", "Пришёл кот.", "Пришёл тюлень.", "Прилетела птица.",
              "Приполз крокодил."]
    calls = captions(beasts)
    assert list(calls) == [0, 1, 2, 3, 4, 5] and calls[5] == "(поёт птица)"
    assert captions(["Пришли слон, волк и медведь."]) == {0: "(трубит слон)"}  # после абзаца — один крик


def test_the_hero_is_heard_again_near_the_end_of_a_long_tale():
    tale = ["Жил-был слон.", *["Он шёл и шёл."] * 6, "И слон вернулся домой.", "Тут и сказке конец."]
    assert captions(tale) == {0: "(трубит слон)", 7: "(трубит слон)"}
    assert captions(tale[-4:]) == {2: "(трубит слон)"}
    crowd = ["Жил-был слон.", "Пришёл волк.", "Пришёл медведь.", "Пришёл кот.", "Они обедали.", "Слон ушёл."]
    assert 5 not in captions(crowd)  # криков и так больше, чем раз на два абзаца


def test_no_cry_in_the_middle_of_a_sentence():
    assert captions(["Стоял слон,", "а за ним другой слон."]) == {1: "(трубит слон)"}
    assert captions(["И сказал медведь:", "кто ел из моей миски?"]) == {0: "(рычит медведь)"}


def test_a_bedtime_tale_stays_quiet():
    assert captions([*TALE, "Вот и всё. Спокойной ночи!"]) == {}
    assert captions(["Мама медведя убаюкала.", "И стало тихо."]) == {0: "(рычит медведь)"}


# -- как это звучит --------------------------------------------------------------------------------------------------


def test_the_cry_sounds_right_after_its_paragraph_and_is_not_a_segment():
    sim = told(Performance("tale", TALE, backing="none"))
    sim.start()
    sim.run()
    assert heard(sim) == [TALE[0], "(трубит слон)", TALE[1], TALE[2], "(воет волк)", TALE[3], TALE[4]]
    cry = next(effect for _, effect in sim.effects if isinstance(effect, Say) and effect.key == CRY_KEY)
    assert cry.voice == f"{CRY_VOICE}слон" and not cry.commit
    assert [event.segment_no for event in sim.plan_events if event.kind == "segment_started"] == [1, 2, 3, 4, 5]
    assert sim.block.summary()["segments_done"] == 5 and sim.block.end_reason == "done"
    assert any("звери: (трубит слон) (воет волк)" in line for line in sim.logs)


@pytest.mark.parametrize("kind", ["rap", "song"])
def test_verses_under_a_beat_have_no_cries(kind):
    sim = told(Performance(kind, TALE, backing="none"))
    sim.start()
    sim.run()
    assert heard(sim) == list(TALE)


def test_without_cries_at_the_host_nothing_changes():
    sim = told(Performance("tale", TALE, backing="none"), cries=())
    sim.start()
    sim.run()
    assert heard(sim) == list(TALE) and not any("звери" in line for line in sim.logs)


def test_the_cry_does_not_wait_for_the_beat_and_the_next_paragraph_does():
    sim = told(Performance("tale", TALE, backing="calm"), music=("ok",))
    sim.start()
    sim.run()
    cry, after = (one for one in sim.heard if one.text in ("(трубит слон)", TALE[1]))
    assert cry.at == 0 and after.at > 0


def test_the_model_sees_who_has_cried_but_no_extra_segment():
    sim = told(Performance("tale", TALE, backing="none"))
    sim.start()
    assert "animal_cries" not in context_block(sim.block, sim.t)
    sim.run(stop=lambda: len(sim.heard) == 3)
    seen = context_block(sim.block, sim.t)
    assert seen["animal_cries"] == ["(трубит слон)"] and seen["segments_total"] == 5
    assert "(воет волк)" not in seen["pending"]


# -- правка и стоп ---------------------------------------------------------------------------------------------------


def test_an_edit_moves_the_cries_with_the_text():
    """«Пусть вместо волка придёт медведь»: волк уже не воет, медведь рычит, слон второй раз не трубит."""
    sim = told(Performance("tale", TALE, backing="none"))
    sim.start()
    sim.run(stop=lambda: len(sim.heard) == 2)
    wolf = next(line.speech_id for line in sim.block.lines.lines if line.text == "(воет волк)")
    fresh = ("Однажды к реке пришёл медведь.", "Медведь попросил у слона воды.")
    sim.apply(sim.block.edit(Performance("tale", fresh, backing="none", from_segment=3), sim.t))
    sim.run()
    assert heard(sim) == [TALE[0], "(трубит слон)", TALE[1], fresh[0], "(рычит медведь)", fresh[1]]
    assert wolf in [effect.speech_id for _, effect in sim.effects if isinstance(effect, Cancel)]


def test_an_edit_keeps_the_cry_that_belongs_to_the_paragraph_before_it():
    sim = told(Performance("tale", TALE, backing="none"))
    sim.start()
    sim.run(stop=lambda: len(sim.heard) == 1)
    sim.apply(sim.block.edit(Performance("tale", ("И пошёл слон домой.",), backing="none", from_segment=2), sim.t))
    sim.run()
    assert heard(sim) == [TALE[0], "(трубит слон)", "И пошёл слон домой."]


def test_stop_takes_the_cry_away_too():
    sim = told(Performance("tale", TALE, backing="none"))
    sim.start()
    sim.run(stop=lambda: len(sim.heard) == 1)
    sim.apply(sim.block.stop(sim.t))
    sim.run()
    assert heard(sim) == [TALE[0]] and sim.block.end_reason == "stopped"


def test_a_new_tale_does_not_wait_for_the_last_cry_of_the_old_one():
    """Звучит последний абзац, за ним ждёт крик; попросили другую сказку — крик снят, готовый звук выброшен."""
    sim = told(Performance("tale", ("Жил-был в жарких краях слон, и было у него три друга.",), backing="none"))
    sim.start()
    sim.run(stop=lambda: len(sim.heard) == 1)
    cry = next(line.speech_id for line in sim.block.lines.lines if line.key == CRY_KEY)
    assert not sim.block.unsaid
    effects = sim.block.hand_over(sim.t)
    assert [effect.speech_id for effect in effects if isinstance(effect, Cancel)] == [cry] and sim.block.ended


def test_a_cry_the_host_never_prepared_does_not_hang_the_tale():
    """Владелец речи отверг пред-синтез крика: он уйдёт на звучание так, как есть, и сказка идёт дальше."""
    sim = told(Performance("tale", TALE, backing="none"), fail_presynth=("(трубит слон)",))
    sim.start()
    sim.run()
    assert heard(sim)[-1] == TALE[-1] and sim.block.end_reason == "done"
