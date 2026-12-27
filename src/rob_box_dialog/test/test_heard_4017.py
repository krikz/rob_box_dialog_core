"""#4017 (марафон 23.10, решение Шифу 26.10): шум распознавания речи.

* шаг B — однозначные искажения команд чинит код по закрытой таблице до Tier-1 и до модели (``heard.repair``,
  ``knowledge.HEARD_FIXES``): n712 «Робот, всё, глуши.» → STT «робот всох в глуши» — модель «залипала на бите», стопа не
  было; n511 «Робот, всё, глуши музыку, у меня уши в трубочку.» → «робот все глушу музыку …»; «глуши» — стоп-слово;
* шаг A — строка о шуме STT в промпте снята #4127 после шага C (#4017, PR #4838):
  переспрос стопа решает код, правило в промпте не возвращать;
* шаг C2 — переспрос стопа кодом при расхождении ``alternatives`` со стоп-смыслом (детектор ``words.stop_verdict``);
  порог confidence не вводится.
"""

import asyncio
import logging

import pytest
from robot_wake_fixture import ROBOT_WAKE  # noqa: E402 — тестовый профиль робота

from rob_box_core.stt_hypotheses import SttHypotheses
from rob_box_dialog import command as cm
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed, decide
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.chimera_ask import chimera_voice
from rob_box_dialog.command import Command, Form
from rob_box_dialog.grammar import match
from rob_box_dialog.heard import (
    HEARD_MARK,
    STOP_REASK_REASON,
    Repaired,
    is_clear_stop,
    repair,
    should_reask_stop,
    stop_hypotheses_diverge,
    stop_reask_phrase,
)
from rob_box_dialog.session import MusicStateRef, Session, SessionSnapshot
from rob_box_dialog.turn import Answer, TurnEngine
from rob_box_dialog.words import STOP_CLEAR, STOP_DISPUTED, STOP_NONE, stop_verdict

WAKES = list(ROBOT_WAKE)
#: Живые строки STT марафона 23.10 (va_marathon.log) и что было сказано.
N712 = "робот всох в глуши"  # 22:40:09.59, сценарий «Робот, всё, глуши.»
N511 = "робот все глушу музыку у меня уши в трубочку"  # 22:14:39.70, «Робот, всё, глуши музыку, у меня уши в трубочку.»


def _heard(text, source="respeaker"):
    return Heard(text=text, t=100.0, source=source, doa_deg=None, person_ref="", voice_s=0.0, faces=frozenset())


# -- heard.repair: только начало команды, только формы таблицы ---------------------------------------------------


@pytest.mark.parametrize(
    "text, said, fix",
    [
        ("всох в глуши", "всё, глуши", "«всох в глуши» → «всё, глуши»"),
        (
            "все глушу музыку у меня уши в трубочку",
            "всё, глуши музыку у меня уши в трубочку",
            "«все глушу» → «всё, глуши»",
        ),
        ("Всох, в глуши!", "всё, глуши!", "«Всох, в глуши» → «всё, глуши»"),
        ("всё глушу", "всё, глуши", "«всё глушу» → «всё, глуши»"),
        ("скажите мерой доброе утро", "скажи химерой доброе утро", "«скажите мерой» → «скажи химерой»"),
    ],
)
def test_live_distortion_at_the_head_is_repaired_and_the_rest_kept(text, said, fix):
    assert repair(text) == Repaired(said, (fix,))


@pytest.mark.parametrize(
    "text",
    [
        "мы живём в глуши",
        "расскажи как всох в глуши",
        "все глушат моторы",
        "всох",
        "глушу",
        "в глуши",
        "все глуши",
        "всё, глуши",
        "хватит",
        "скажите какой мерой мерить",
        "",
        "   ",
    ],
)
def test_no_guessing_outside_the_table_or_away_from_the_head(text):
    assert repair(text) == Repaired(text)


def test_none_is_empty_text():
    assert repair(None) == Repaired("")


def _decided(text):
    """Что по словам решает код: ясный стоп, голос Химеры на одну реплику."""
    return stop_verdict(f"робот {text}") == STOP_CLEAR, chimera_voice(text)


@pytest.mark.parametrize("heard, said", list(kn.HEARD_FIXES.items()))
def test_every_fix_changes_what_the_code_decides(heard, said):
    """Строка таблицы нужна, только если она меняет решение: искажённую форму код не понял, починенную - понял."""
    distorted = " ".join(heard)
    assert _decided(distorted) == (False, "")
    assert any(_decided(repair(distorted).text))
    assert heard == tuple(w.lower().replace("ё", "е") for w in heard), "ключ таблицы — как слова сверки"


# -- слово, которого не бывает: «семерой» вместо «химерой» ---------------------------------------------------------


@pytest.mark.parametrize("text, said", [
    ("говори семерой", "говори химерой"),
    ("зачитай рэпчик семерой", "зачитай рэпчик химерой"),
    ("Семерой скажи привет", "химерой скажи привет"),
    ("говори семерой детской", "говори химерой детской"),
])
def test_a_word_that_does_not_exist_is_repaired_anywhere(text, said):
    """Живой робот 26.12.2026: «химерой» трижды пришло как «семерой» (голос - ``test_issue_5492_chimera_heard``)."""
    fixed = repair(text)
    assert fixed.text == said and [fix.lower() for fix in fixed.fixes] == ["«семерой» → «химерой»"]


@pytest.mark.parametrize("text", ["нас семеро", "спой семерым", "говори с семьёй", "сыграй в семёрку"])
def test_real_words_about_seven_and_family_stay(text):
    assert repair(text) == Repaired(text)


# -- «говорю …» вместо «говори …» ------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, said", [
    ("говорю нормально", "говори нормально"),
    ("Говорю чуть медленнее", "говори чуть медленнее"),
    ("говорю голосом весельчак", "говори голосом весельчак"),
    ("верни обычный голос говорю своим обычным голосом", "верни обычный голос говори своим обычным голосом"),
    ("говорю химерой", "говори химерой"),
    ("говорю семерой", "говори химерой"),
    ("говорю как обычно", "говори как обычно"),
    ("говорю потише", "говори потише"),
    ("говорю звуками", "говори звуками"),
])
def test_speak_heard_as_i_speak_is_a_request_again(text, said):
    """Яндекс, 27.12.2026: «говори нормально» четырнадцать раз из четырнадцати пришло как «говорю …» (#7152)."""
    assert repair(text).text == said


@pytest.mark.parametrize("text", [
    "я говорю медленнее тебя", "не говорю громко", "говорю тебе правду", "говорю как есть", "я тебе говорю нормально",
    "говорю", "говорю и показываю",
])
def test_a_story_about_speaking_is_not_repaired(text):
    assert repair(text) == Repaired(text)


def test_the_repaired_request_is_understood_by_the_code():
    """Починка нужна, только если код начинает понимать: темп и голос - Tier-1, модель не зовётся."""
    snapshot = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0)
    for heard in ("говорю нормально", "говорю медленнее", "говорю обычным голосом", "говорю громче"):
        assert match(heard, snapshot) is None, heard
        assert match(repair(heard).text, snapshot) is not None, heard


def test_both_tables_work_in_one_phrase():
    assert repair("все глушу семерой") == Repaired(
        "всё, глуши химерой", ("«все глушу» → «всё, глуши»", "«семерой» → «химерой»"))


# -- «глуши» — стоп-слово: ясный стоп, спорный, не стоп ------------------------------------------------------------


@pytest.mark.parametrize("text", ["Робот, всё, глуши", "робот глуши", "Робот, глуши музыку"])
def test_mute_is_a_clear_stop_of_all_sounds(text):
    command = match(text, Session("personality").snapshot)
    assert command is not None and command.kind == "stop_all" and not command.disputed


@pytest.mark.parametrize(
    "text, verdict",
    [
        ("Робот, мы живём в глуши", STOP_DISPUTED),
        ("Робот, не глуши музыку", STOP_DISPUTED),
        ("Робот, где глушитель", STOP_NONE),
    ],
)
def test_mute_inside_other_words_is_not_a_clear_stop(text, verdict):
    assert stop_verdict(text) == verdict


def test_music_keep_clause_with_mute_still_keeps_music():
    """Оговорка «а музыку не глуши» (``STOP_SCOPE.keep``) не стала новым стопом."""
    command = match("Робот, хватит читать, а музыку не глуши", Session("personality").snapshot)
    assert command.kind == "stop_speech" and command.args["keep_music"] and not command.rest


# -- адресация: единственная точка починки ----------------------------------------------------------------------


def test_n712_addressed_text_is_repaired_with_a_log_note():
    assert decide(_heard(N712), Backlog(), WAKES) == Addressed(
        "всё, глуши", VOICE, stt_fixes=("«всох в глуши» → «всё, глуши»",)
    )


def test_slipped_wake_is_repaired_too():
    out = decide(_heard("роботу всох в глуши"), Backlog(), WAKES)
    assert out.text == "всё, глуши" and out.stt_fixes


def test_echo_before_the_wake_repairs_only_the_command_after_it():
    """n811-образ: перед вейком эхо речи робота — голова фразы не искажение, команда после вейка — да."""
    out = decide(_heard("четыре недели робот всох в глуши"), Backlog(), WAKES)
    assert out.text == "четыре недели всох в глуши" and out.command == "всё, глуши"
    assert out.stt_fixes == ("«всох в глуши» → «всё, глуши»",)


def test_typed_text_is_not_repaired():
    out = decide(_heard("робот всох в глуши", source="telegram"), Backlog(), WAKES)
    assert out.text == "всох в глуши" and out.stt_fixes == ()


def test_ordinary_phrase_is_addressed_as_is():
    assert decide(_heard("робот мы живём в глуши"), Backlog(), WAKES) == Addressed("мы живём в глуши", VOICE)


# -- ход: стоп кодом, 0 вызовов модели ---------------------------------------------------------------------------


class Ports:
    """Записывающий транспорт хода: ответы модели по очереди, все действия — ``done``."""

    def __init__(self, answers=()):
        self.answers = list(answers)
        self.asked, self.executed, self.cancels, self.said = [], [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append(list(messages))
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        from rob_box_dialog.respond import ActionResult

        self.executed.append([a.tool for a in actions])
        return [
            ActionResult(
                f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, a.tool, kn.TOOL_CLASSES[a.tool], "done", None, {}
            )
            for n, a in enumerate(actions)
        ]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return f"sp{len(self.said)}"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        self.cancels.append(reason)

    def stop_perform(self, how, keep_backing=False):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return None


def _engine(ports, log):
    engine = TurnEngine(Session("personality"), ports, system_prompt="Ты робот.", log=log)
    engine.session._snap = engine.session.snapshot.__class__(
        **{**vars(engine.session.snapshot), "music": MusicStateRef("playing")}
    )
    return engine


def test_n712_under_music_is_a_code_stop_with_zero_llm_calls(caplog):
    """n712: под играющей музыкой «робот всох в глуши» — ``stop_all`` Tier-1, ``stop_music``, модель не зовётся (у
    порта нет ответов: вызов модели упал бы)."""
    ports = Ports()
    log = logging.getLogger("test_heard_4017")
    with caplog.at_level(logging.INFO, logger=log.name):
        agg = asyncio.run(_engine(ports, log).run(decide(_heard(N712), Backlog(), WAKES)))
    assert ports.asked == [] and agg.llm_calls == 0
    assert ports.cancels == ["tier1 stop_all"] and ports.executed == [["stop_music"]]
    assert any(
        HEARD_MARK in r.getMessage() and "«всох в глуши» → «всё, глуши»" in r.getMessage() for r in caplog.records
    )


def test_n511_stop_by_code_then_the_rest_goes_to_the_model():
    """n511: «всё, глуши музыку у меня уши в трубочку» — стоп кодом, музыка гаснет до модели; непокрытый остаток —
    новая реплика того же хода (§6.2), как у любого ясного стопа с продолжением."""
    ports = Ports(answers=[Answer(Command(speech="Тише некуда."), "deepseek")])
    asyncio.run(_engine(ports, logging.getLogger("test_heard_4017")).run(decide(_heard(N511), Backlog(), WAKES)))
    assert ports.cancels == ["tier1 stop_all"] and ports.executed[0] == ["stop_music"]
    assert len(ports.asked) == 1 and ports.asked[0][-1]["content"].endswith("музыку у меня уши в трубочку")


# -- #4127: строка о шуме STT снята из промпта формы ответа (шаг C принят) ---------------------------------------

#: Снятый текст TEMP(ADR-0148). Возврат этой строки в ``prompt_fragment`` — регресс #4127.
_REMOVED_NOISE_LINE = "Реплика человека с микрофона — текст распознавания речи (STT), в нём бывают ошибки"


@pytest.mark.parametrize(
    "schema",
    [
        None,
        cm.form_schema(kn.command_schema("json"), Form(passed=False, voice=False)),
        kn.with_sing(kn.command_schema("json"), "live:song"),
    ],
)
def test_stt_noise_note_is_absent_from_every_turn_form(schema):
    """Промпт формы ответа не начинается со строки о шуме STT и не содержит её (#4127)."""
    fragment = kn.prompt_fragment(schema)
    assert not fragment.startswith(_REMOVED_NOISE_LINE)
    assert _REMOVED_NOISE_LINE not in fragment
    assert fragment.splitlines()[0] == "Ответ — одна команда (JSON-объект) с полями:"


# -- шаг C2: переспрос стопа при расхождении гипотез STT (без порога confidence) --------------------------------


def test_clear_stop_detector_is_stop_verdict():
    """Детектор стопа C2 — тот же ``stop_verdict``, что Tier-1 / HEARD_FIXES."""
    assert is_clear_stop("робот стоп") and is_clear_stop("хватит") and is_clear_stop("глуши")
    assert not is_clear_stop("робот спой песню") and not is_clear_stop("мы живём в глуши")


@pytest.mark.parametrize(
    "text, alts, diverge",
    [
        ("стоп", (), False),
        ("стоп", ("хватит", "стой"), False),
        ("стоп", ("спой песню",), True),
        ("стоп", ("хватит", "включи рок"), True),
        ("спой", ("стоп",), True),
        ("хватит", ("робот хватит",), False),
        ("", ("стоп",), True),  # primary не стоп, alt — стоп
    ],
)
def test_stop_hypotheses_diverge_without_confidence_threshold(text, alts, diverge):
    assert stop_hypotheses_diverge(text, alts) is diverge


def test_should_reask_stop_only_for_stop_tier1_kinds():
    assert should_reask_stop("stop_all", "стоп", ("спой",))
    assert should_reask_stop("stop_speech", "хватит читать", ("расскажи сказку",))
    assert should_reask_stop("silence", "замолчи", ("продолжай",))
    assert not should_reask_stop("volume", "тише", ("громче",))
    assert not should_reask_stop("stop_all", "стоп", ())
    assert not should_reask_stop("stop_all", "стоп", ("хватит",))


def test_stop_reask_phrase_is_built_by_code_from_heard_text():
    assert stop_reask_phrase("всё, глуши") == "Я услышал «всё, глуши» — ты про стоп?"
    assert stop_reask_phrase("  стоп  ") == "Я услышал «стоп» — ты про стоп?"
    assert stop_reask_phrase("") == "Я услышал «…» — ты про стоп?"


def _heard_hyp(text, alts, conf=0.4):
    return Heard(
        text=text,
        t=100.0,
        source="respeaker",
        doa_deg=None,
        person_ref="",
        voice_s=0.0,
        faces=frozenset(),
        hypotheses=SttHypotheses(conf, tuple(alts)),
    )


def test_c2_diverging_alternatives_reask_and_do_not_stop():
    """Один вариант — стоп, другой — нет: код не гасит музыку и не говорит «выполнил», а переспрашивает."""
    ports = Ports()
    log = logging.getLogger("test_heard_4017_c2")
    addressed = decide(_heard_hyp("робот стоп", ("робот спой песню",)), Backlog(), WAKES)
    assert addressed.hypotheses.alternatives == ("робот спой песню",)
    agg = asyncio.run(_engine(ports, log).run(addressed))
    assert ports.asked == [] and agg.llm_calls == 0
    assert ports.cancels == [] and ports.executed == []
    assert ports.said == [stop_reask_phrase("стоп")]
    assert agg.reason == STOP_REASK_REASON


def test_c2_agreeing_alternatives_still_code_stop():
    """Все гипотезы — ясный стоп: стоп как раньше, переспроса нет."""
    ports = Ports()
    addressed = decide(_heard_hyp("робот стоп", ("робот хватит", "стой")), Backlog(), WAKES)
    asyncio.run(_engine(ports, logging.getLogger("test_heard_4017_c2")).run(addressed))
    assert ports.cancels == ["tier1 stop_all"] and ports.executed == [["stop_music"]]
    assert ports.asked == []
    assert all("ты про стоп?" not in s for s in ports.said)


def test_c2_no_alternatives_stops_as_before_even_with_low_confidence():
    """Нет alternatives — поведение как до C2; confidence порогом не режем (0.1 не отсечка)."""
    ports = Ports()
    heard = Heard(
        text="робот стоп",
        t=100.0,
        source="respeaker",
        doa_deg=None,
        person_ref="",
        voice_s=0.0,
        faces=frozenset(),
        hypotheses=SttHypotheses(0.1, ()),
    )
    asyncio.run(_engine(ports, logging.getLogger("test_heard_4017_c2")).run(decide(heard, Backlog(), WAKES)))
    assert ports.cancels == ["tier1 stop_all"] and ports.executed == [["stop_music"]]
    assert all("ты про стоп?" not in s for s in ports.said)


def test_c2_repaired_n712_with_agreeing_alt_still_stops():
    """n712 после repair — clear stop; alt «робот всё глуши» тоже clear — стоп кодом, не переспрос."""
    ports = Ports()
    heard = _heard_hyp(N712, ("робот всё глуши",))
    asyncio.run(_engine(ports, logging.getLogger("test_heard_4017_c2")).run(decide(heard, Backlog(), WAKES)))
    assert ports.cancels == ["tier1 stop_all"] and ports.executed == [["stop_music"]]
    assert all("ты про стоп?" not in s for s in ports.said)


def test_stt_noise_note_absent_after_c2():
    """Строка о шуме STT снята #4127 после приёмки C2: промпт её не содержит."""
    fragment = kn.prompt_fragment(None)
    assert _REMOVED_NOISE_LINE not in fragment
    assert fragment.splitlines()[0] == "Ответ — одна команда (JSON-объект) с полями:"
