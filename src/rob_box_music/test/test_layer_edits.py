"""Ходы со слоями словами (#6949 Ж5 шаг 3): путь хода, решение и фраза исхода — рядом с таблицей правок играющего.

«Убери бас», «оставь одни барабаны», «верни всё» — правка играющего, а не новый трек и не стоп. Что именно назвали —
``layer_words`` (``test_layer_words``), что станет со звуком — ``layers`` (``test_layers``); здесь — вместе с темпом,
басом и тембром, как их слышит диалог (``edit_route``) и что робот скажет (``edit_text``).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from melodies import MELODIES, profile
from rob_box_music import knowledge as kn
from rob_box_music.arrange.compose import compose
from rob_box_music.layers import LayerCut, with_layers
from rob_box_music.set_plan import seeded_plan
from rob_box_music.track_edit import (
    FILE,
    PIECE,
    SET,
    SYNTH,
    EditTarget,
    edit_route,
    edit_text,
    edits_in,
    plan_edit,
    route_edits,
    with_entry,
)

ROLES = ("kick", "hats", "clap", "bass", "pad", "lead", "fx")
DRUMS = frozenset({"kick", "hats", "clap"})
TRACK = EditTarget(SYNTH, 128, "club", "warm", roles=ROLES)
NO_BASS = replace(TRACK, cut=LayerCut(muted=frozenset({"bass"})))
ONLY_DRUMS = replace(TRACK, cut=LayerCut(solo=DRUMS, kept=DRUMS))
POOR = replace(TRACK, roles=("kick", "hats", "pad", "fx"))


def _plan(text: str, target: EditTarget):
    return plan_edit(route_edits(edit_route(text, playing=True)), target)


# ── Путь хода ─────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,kinds", [
    # слой и другая правка в одной реплике — по порядку в речи
    ("убери бас, побыстрее", "no_bass+faster"),
    ("Робот, убери бас и сделай побыстрее", "no_bass+faster"),
    ("ускорь и убери бас", "faster+no_bass"),
    ("добавь барабаны и ускорь", "drums_back+faster"),
    ("убери барабаны и помрачнее", "no_drums+darker"),
    ("верни бас, помягче", "bass_back+softer"),  # «помягче» само музыку не называет — её назвала другая часть
    ("верни бас и сделай помягче", "bass_back+softer"),
    ("сделай без баса, но побыстрее", "no_bass+faster"),
    ("бас погромче и убери барабаны", "more_bass+no_drums"),
    ("оставь одни барабаны и ускорь", "only_drums+faster"),
    ("только барабаны и бас, побыстрее", "only_drums+only_bass+faster"),
    ("иди быстрее к двери и убери бас", "faster+no_bass"),  # одна часть реплики: музыку в ней назвал бас
    ("сделай лицо мрачнее, а бас убери", "no_bass"),
    # «включи/вруби/поставь» рядом со слоем — не заказ новой музыки
    ("включи барабаны", "drums_back"),
    ("вруби барабаны обратно", "drums_back"),
    ("включи бас погромче", "more_bass"),
    ("поставь басы погромче", "more_bass"),
    # бас: «убери бас» — слой, «убери баса», «убери немного бас» — на ступень тише
    ("убери бас", "no_bass"),
    ("убери баса", "less_bass"),
    ("убери немного бас", "less_bass"),
    ("оставь бас погромче", "more_bass"),
    ("верни бас погромче", "bass_back+more_bass"),
    ("верни бас, погромче", "bass_back"),  # громкость без баса — не правка трека
    ("барабаны потише, бас погромче", "more_bass"),
    ("убери всё, кроме барабанов", "only_drums"),
    ("верни всё как было", "all_back"),
    ("Робот, а убери-ка бас на минуту", "no_bass"),
    ("можешь убрать бас", "no_bass"),
])
def test_layers_and_other_edits_share_one_route(text, kinds):
    assert edit_route(text, playing=True) == f"edit:{kinds}"
    assert edit_route(text, playing=False) == ""


@pytest.mark.parametrize("text", [
    "включи джаз без барабанов",  # заказ: каким быть новому треку
    "поставь музыку без барабанов",
    "включи другую, без баса",
    "не убирай бас",
    "а где бас",  # вопрос
    "убери со стола тарелки",
    "сделай бас громче и тише барабаны",  # встречные в одной части
])
def test_not_an_edit_of_the_playing_track(text):
    assert edit_route(text, playing=True) == ""


@pytest.mark.parametrize("text,kinds", [
    ("развивай эту тему", ("vary",)),
    ("продолжай развивать", ("vary",)),
    ("разнообразь", ("vary",)),
    ("продолжай в том же духе", ("develop",)),
])
def test_develop_is_a_new_variation_and_go_on_is_not(text, kinds):
    """«Развивай» просит нового в той же теме, «продолжай» — того же. Без слова про музыку это ещё не её правка."""
    assert edits_in(text) == kinds
    assert edit_route(f"{text} трека", playing=True) == f"edit:{kinds[0]}"


@pytest.mark.parametrize("text,route", [
    ("Робот, развивай тему", "edit:vary"),
    ("развей эту тему дальше", "edit:vary"),
    ("развивай дальше", "edit:vary"),
    ("продолжай развивать эту тему, добавь баса", "edit:vary+more_bass"),
    ("развивай тему про космос", ""),  # тема разговора, а не трека
    ("расскажи про космос и развивай тему", ""),
    ("давай сменим тему", ""),
])
def test_the_theme_to_develop_is_the_playing_one(text, route):
    """«Развивай тему» под музыкой — вся реплика про неё; тема, у которой есть своё «про что», — разговор."""
    assert edit_route(text, playing=True) == route


# ── Решение и фраза ───────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("target,text,said,cut,sounds", [
    (TRACK, "убери бас", "Убрал бас.", "без bass", True),
    (TRACK, "убери бас и барабаны", "Убрал бас и барабаны.", "без bass+clap+hats+kick", True),
    (TRACK, "оставь одни барабаны", "Оставил только барабаны.", "только clap+hats+kick", True),
    (TRACK, "верни всё", "Ничего и не убирал — играет всё.", "", False),
    (TRACK, "верни бас", "Бас я и не убирал.", "", False),
    (TRACK, "убери бас, побыстрее", "Убрал бас и ускорил до 138 BPM.", "без bass", True),
    (TRACK, "убери бас и верни мелодию", "Убрал бас. Мелодию я и не убирал.", "без bass", True),
    (TRACK, "развивай этот трек", "Развиваю тему дальше.", "", True),
    (NO_BASS, "верни бас", "Вернул бас.", "", True),
    (NO_BASS, "верни всё", "Вернул всё.", "", True),
    (NO_BASS, "убери бас", "Баса и так не слышно.", "без bass", False),
    (NO_BASS, "оставь одни барабаны", "Оставил только барабаны.", "только clap+hats+kick, без bass", True),
    # баса не слышно: «добавь баса» — вернуть его, а не прибавить громкость молчащему
    (NO_BASS, "добавь баса", "Вернул бас.", "", True),
    (NO_BASS, "бас погромче и ускорь", "Вернул бас и ускорил до 138 BPM.", "", True),
    (NO_BASS, "убавь бас", "Баса и так не слышно.", "без bass", False),
    (ONLY_DRUMS, "верни бас и мелодию", "Вернул бас и мелодию.", "только bass+clap+hats+kick+lead", True),
    (ONLY_DRUMS, "добавь баса", "Вернул бас.", "только bass+clap+hats+kick", True),
    (ONLY_DRUMS, "оставь одни барабаны", "Кроме барабанов и так ничего не слышно.", "только clap+hats+kick", False),
    (ONLY_DRUMS, "убери бочку", "Убрал бочку.", "только clap+hats, без kick", True),
    (POOR, "убери бас", "Баса в этом треке нет.", "", False),
    (POOR, "добавь баса", "Баса в этом треке нет.", "", False),
    (POOR, "убери мелодию и барабаны", "Убрал барабаны. Мелодии в этом треке нет.", "без hats+kick", True),
])
def test_outcome_is_said_by_what_was_done(target, text, said, cut, sounds):
    plan = _plan(text, target)
    assert (edit_text(plan), plan.cut.describe(), plan.changes_sound) == (said, cut, sounds)


@pytest.mark.parametrize("target,text,cut", [
    (TRACK, "убери бас, барабаны, мелодию и аккорды", ""),
    (ONLY_DRUMS, "убери барабаны", "только clap+hats+kick"),
])
def test_the_last_layer_stays_and_the_robot_says_how_to_stop(target, text, cut):
    plan = _plan(text, target)
    assert plan.refused == "last_layer" and not plan.changes_sound and plan.cut.describe() == cut
    assert edit_text(plan) == kn.EDIT_REFUSALS["last_layer"] == "Тогда останется тишина. Скажи «верни всё» или «стоп»."


def test_layers_change_under_a_performance_and_tempo_does_not():
    """Под рэпом слои — та же сетка тактов; «развивай» — нет: под голосом остаётся та же тема."""
    backing = replace(TRACK, backing=True)
    plan = _plan("убери бас и ускорь", backing)
    assert plan.applied == ("no_bass",) and plan.refused == "backing_tempo" and plan.bpm == TRACK.bpm
    assert edit_text(plan).startswith("Убрал бас. Под выступление темп не меняю")
    assert _plan("развивай этот трек", backing).kept == ("vary",)


@pytest.mark.parametrize("kind", (FILE, PIECE, SET))
def test_layers_of_a_recording_and_of_a_set_are_refused(kind):
    plan = _plan("убери бас", EditTarget(kind))
    assert plan.refused and not plan.changes_sound and plan.cut == LayerCut()
    assert edit_text(plan) == kn.EDIT_REFUSALS[plan.refused]


def test_only_a_variation_request_varies():
    assert _plan("развивай этот трек", TRACK).varies
    assert not _plan("продолжай этот трек", TRACK).varies and not _plan("убери бас", TRACK).varies


# ── Когда вернувшийся слой зазвучит ───────────────────────────────────────────────────────────────────────────

def _track():
    plan = seeded_plan(replace(profile(hooks=tuple(MELODIES)), style="club"), 5)
    return compose(plan, 2, melodies=MELODIES, live_s=300.0)


def test_a_returned_layer_is_promised_for_the_bar_where_the_form_brings_it():
    """Вернули бас, а по форме он ещё молчит: «Вернул бас. Услышишь через 16 тактов» — иначе просьбу повторят."""
    track = _track()
    first = next(i for i, sec in enumerate(track.form.sections) if "bass" in sec.roles)
    start = sum(sec.bars for sec in track.form.sections[:first])
    target = replace(NO_BASS, roles=tuple(track.parts))
    plan = _plan("верни бас", target)
    early = with_entry(plan, target.cut, with_layers(track, plan.cut), 0)
    assert start > 0 and early.enters == start
    assert edit_text(early).startswith("Вернул бас. Услышишь через ")
    assert edit_text(with_entry(plan, target.cut, with_layers(track, plan.cut), start)) == "Вернул бас."


def test_entry_is_counted_only_for_a_returned_layer():
    track = _track()
    target = replace(TRACK, roles=tuple(track.parts))
    plan = _plan("убери бас", target)
    assert with_entry(plan, target.cut, with_layers(track, plan.cut), 0) == plan
    asked = _plan("верни бас", target)  # не убирали, но по форме его ещё нет: «почему не слышно» — ответ тот же
    assert with_entry(asked, target.cut, track, 0).enters > 0
