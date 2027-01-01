"""Чья реплика, написано в ней самой: «Лиса: Пойдём!» (колонка, 01.01.2027).

Сказка с колонки звучала чужими голосами: слова мальчика «Смотрите, у меня рекорд!» сказал рассказчик, а «но склон кататься
не умел» — мальчик. Роли модель присылала отдельным списком (``role_per_segment``) раньше самих реплик и сбивалась со счёта:
в трёх сказках из шести список съехал на реплику-другую, в одной на двенадцать ролей пришло два сегмента. Имя в самой
реплике съехать не может: код снимает его, роль берёт оттуда, вслух оно не звучит.
"""

import pytest

from rob_box_dialog import cast as cs
from rob_box_dialog import command as cm
from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Command, parse, to_args, validate

ALL = tuple(kn.TOOL_CLASSES)
POOL = cm.Busy(
    voices=("alena", "zahar", "filipp", "ermil", "jane"),
    voice_genders=(("alena", "female"), ("zahar", "male"), ("filipp", "male"), ("ermil", "male"), ("jane", "female")),
)
CAST = [{"name": "Мальчик", "gender": "male"}, {"name": "Мама-медведица", "gender": "female"}]
TALE = ["Мальчик вынес приставку на горку.", "Мальчик: Смотрите, у меня рекорд!", "Но склон кататься не умел.",
        "Мама: А домой кто пойдёт?", "И они пошли домой."]
TOLD = ("Мальчик вынес приставку на горку.", "Смотрите, у меня рекорд!", "Но склон кататься не умел.",
        "А домой кто пойдёт?", "И они пошли домой.")
ROLES = ("", "Мальчик", "", "Мама-медведица", "")


def told(segments, cast=CAST, kind="tale", busy=POOL, **perform) -> Command:
    sent = {"kind": kind, "cast": cast, "segments": segments, **perform}
    cmd = validate(parse({"perform": sent}), ALL, busy=busy)
    assert isinstance(cmd, Command), cmd
    return cmd


def test_the_name_gives_the_role_and_is_not_said_aloud():
    cmd = told(TALE)
    assert cmd.perform.segments == TOLD and cmd.perform.role_per_segment == ROLES
    assert cmd.perform.voice_per_segment == ("", "zahar", "", "alena", "") and cmd.dropped == ()


def test_names_beat_a_list_that_slipped_by_one():
    cmd = told(TALE, role_per_segment=["", "", "Мальчик", "", "Мама-медведица"])
    assert cmd.perform.role_per_segment == ROLES and cmd.perform.segments == TOLD


def test_a_list_that_agrees_with_the_names_says_who_speaks_without_one():
    """Анекдот 27.10: у одной реплики вместо имени ремарка — «Мальчик гордо: …», чья она, сказано в списке."""
    segments = ["Мальчик: Я сам дошёл.", "Мальчик гордо: Без провожатых.", "Мама: Молодец."]
    cmd = told(segments, role_per_segment=["Мальчик", "мальчик", "Мама-медведица"])
    assert cmd.perform.voice_per_segment == ("zahar", "zahar", "alena") and cmd.dropped == ()


def test_lines_of_several_heroes_in_one_segment_go_each_to_its_hero():
    faces = [{"emotion": "thinking"}, {"emotion": "sleepy"}]
    cmd = told(["Экран погас. Мальчик: Ещё чуть-чуть!\nМама: Спать!", "И все уснули."], expression_per_segment=faces)
    perf = cmd.perform
    assert perf.segments == ("Экран погас.", "Ещё чуть-чуть!", "Спать!", "И все уснули.")
    assert perf.role_per_segment == ("", "Мальчик", "Мама-медведица", "")
    assert [face.emotion for face in perf.expression_per_segment] == ["thinking"] * 3 + ["sleepy"]
    assert "perform.segments[2->4:реплики]" in cmd.dropped


@pytest.mark.parametrize("segment, lines", [
    ("Мама: Кто это был?\n— Друг, — сказал Мальчик.", [("Мама-медведица", "Кто это был?"), (None, "Друг, — сказал Мальчик.")]),
    ("МАЛЬЧИК (шёпотом): — Тише!", [("Мальчик", "Тише!")]),
    ("**Мальчик**: «Тише!»", [("Мальчик", "«Тише!»")]),
    ("Мальчик:\nРаз,\nдва!", [("Мальчик", "Раз,\nдва!")]),
    ("Рассказчик: Жили-были.", [("", "Жили-были.")]),
    ("Мальчик увидел: стоит дом.", [(None, "Мальчик увидел: стоит дом.")]),
    ("Мальчик и Мама: Ура!", [(None, "Мальчик и Мама: Ура!")]),
    ("Мораль: в 12:30 обед.", [(None, "Мораль: в 12:30 обед.")]),
], ids=["тире", "ремарка", "звёздочки", "строки", "рассказчик", "не имя", "двое", "мораль"])
def test_what_is_a_name_and_what_is_not(segment, lines):
    assert cs.lines(segment, ("Мальчик", "Мама-медведица")) == lines


def test_part_of_a_name_that_suits_two_heroes_names_nobody():
    bears = ("Старший медведь", "Младший медведь")
    assert cs.named("Младший", bears) == "Младший медведь" and cs.named("Медведь", bears) is None


def test_a_hero_forgotten_in_the_cast_speaks_if_he_speaks_more_than_once():
    shop = ["Мальчик пришёл в магазин.", "Продавец: Берите приставку!", "Мальчик: А сани есть?", "Продавец: И сани есть.",
            "Мораль: сани лучше."]
    cmd = told(shop)
    assert cmd.perform.role_per_segment == ("", "Продавец", "Мальчик", "Продавец", "")
    assert cmd.perform.segments[-1] == "Мораль: сани лучше." and "perform.cast+'Продавец'" in cmd.dropped


def test_a_tale_of_talk_keeps_every_line_with_its_hero():
    """Сказка с разговорами — 14-15 реплик; до 12 её склеивал код, и «Ну, последний уровень!» говорил уже рассказчик."""
    cmd = told(["Мальчик: Ещё уровень!", "Мама: Спать!"] * 7)
    assert cmd.perform.role_per_segment == ("Мальчик", "Мама-медведица") * 7 and cmd.dropped == ()


def test_heroes_without_lines_are_told_about_by_the_narrator():
    """Отказ стоил бы второй сказки, а на повторе — «Не понял, как это сделать»; в логе остаётся пометка."""
    cmd = told([TOLD[0], "И закричал, что у него рекорд."])
    assert cmd.perform.voice_per_segment is None and cmd.dropped == ("perform.cast:без реплик",)


def test_a_checked_tale_survives_a_second_check():
    first = told(["Мальчик: Мама: это кто?", *TALE])
    for busy in (cm.Busy(), POOL):
        again = validate(parse(to_args(told(TALE))), ALL, busy=busy)
        assert isinstance(again, Command) and again.perform.segments == TOLD
        assert again.perform.voice_per_segment == ("", "zahar", "", "alena", "")
    again = validate(parse(to_args(first)), ALL, busy=cm.Busy())
    assert isinstance(again, Command) and again.perform == first.perform


@pytest.mark.parametrize("kind, cast", [("rap", CAST), ("song", CAST), ("poem", None), ("poem", [])])
def test_without_roles_the_text_is_left_alone(kind, cast):
    lines = ["Мальчик: раз!", "Мама: два!"]
    sent = {"kind": kind, "segments": lines, **({} if cast is None else {"cast": cast})}
    cmd = validate(parse({"perform": sent}), ALL, busy=POOL)
    assert isinstance(cmd, Command) and cmd.perform.segments == tuple(lines) and cmd.perform.voice_per_segment is None


def test_the_model_is_asked_to_write_names_and_no_list():
    schema = kn.command_schema("json")
    fields = list(schema["properties"]["perform"]["properties"])
    assert "role_per_segment" not in fields and fields.index("cast") < fields.index("segments")
    for words in (kn.prompt_fragment(schema), cm.HINTS[cs.TALE_WITHOUT_CAST], cm.HINTS[cs.BAD_CAST]):
        assert kn.HERO_LINE in words and "role_per_segment" not in words
    assert "role_per_segment" not in kn.prompt_rules(kn.AGENTS[0])
