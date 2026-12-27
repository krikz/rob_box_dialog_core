"""rob_box_project#3781, ADR-0164 §4.1: журнал смены знает людей без имени по кличкам.

«Кто тут был утром?» - робот рассказывает о безымянных так, как зовёт их сам («Бородач в синем»), а не «появлений без
имени: 3». Самому человеку его кличка не говорится: в журнале он - ``knowledge.SHIFT_SELF_LABEL``. Назвался или кличка
сменилась - прежние записи того же профиля переходят на новое имя: один человек в журнале один раз.
"""

import pytest

from rob_box_core.token_estimate import estimate_tokens
from rob_box_dialog import knowledge as kn
from rob_box_dialog.context import build_context
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SpeakerRef
from rob_box_dialog.shift_log import FACE, SECTION, VOICE, ShiftLog

BEARD, WAGNER = "Бородач в синем", "Любитель Вагнера"
GAP_MIN = kn.SHIFT_VISIT_GAP_S / 60


class _Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t

    def skip(self, minutes):
        self.t += minutes * 60.0


def _journal():
    clock = _Clock()
    log = ShiftLog(clock=clock)
    session = Session("personality", clock=clock)
    session.subscribe(log.observe)
    return clock, log, session


def _voice(ref, nickname="", name=None, state=None):
    return SpeakerRef(person_ref=ref, name=name, name_state=state or ("confirmed" if name else "unknown"),
                      epithet=nickname)


def _names(view):
    """Кто есть в разделе журнала: имена узнанных и клички безымянных."""
    return ([row["name"] for row in view.get("people", ())],
            [row.get("who") or row["about_only"]["nickname"] for row in view.get("nicknamed", ())])


def test_a_person_without_a_name_is_told_about_by_the_nickname():
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", BEARD))
    clock.skip(GAP_MIN + 5)
    log.seen(None, FACE, nickname=WAGNER, ref="f7")
    clock.skip(10)
    view = log.view()
    assert view["nicknamed"] == [
        {"about_only": {"nickname": WAGNER}, "visits": 1, "first_min_ago": 10, "last_min_ago": 10, "via": "face"},
        {"about_only": {"nickname": BEARD}, "visits": 1, "first_min_ago": 30, "last_min_ago": 30, "via": "voice"}]
    assert "people" not in view and "unnamed" not in view
    assert view["summary"] == ("Журнал смены за последние 30 мин: без имени, по кличкам: Любитель Вагнера, "
                               "Бородач в синем.")


def test_the_person_who_asks_does_not_hear_his_own_nickname():
    """Спрашивает сам «Бородач в синем»: себя в рассказе он видит словами кода, а клички там нет нигде."""
    clock, log, session = _journal()
    session.set_speaker(_voice("v2", WAGNER))
    clock.skip(5)
    asker = _voice("v1", BEARD)
    session.set_speaker(asker)
    section = log.section("кто тут был утром", speaker=asker)[SECTION]
    assert _names(section) == ([], [kn.SHIFT_SELF_LABEL, WAGNER])
    assert BEARD not in str(section) and f"{kn.SHIFT_SELF_LABEL}, {WAGNER}" in section["summary"]
    assert _names(log.section("кто тут был утром", speaker=_voice("v2", WAGNER))[SECTION])[1] == [
        BEARD, kn.SHIFT_SELF_LABEL], "другому он - Бородач в синем"


def test_the_same_number_in_another_channel_is_another_person():
    """Номера профилей голоса и лица разные: лицо №1 - не собеседник с голосом №1."""
    _clock, log, _session = _journal()
    log.seen(None, FACE, nickname=WAGNER, ref="1")
    assert _names(log.view(speaker=_voice("1", BEARD))) == ([], [WAGNER])


def test_a_person_who_gave_the_name_is_one_person():
    """Был «Бородач в синем», назвался Сашей посреди разговора: в журнале один Саша и один приход."""
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", BEARD))
    clock.skip(3)
    session.set_speaker(_voice("v1", BEARD, name="Саша"))
    view = log.view()
    assert view["people"] == [{"name": "Саша", "visits": 1, "first_min_ago": 3, "last_min_ago": 0, "via": "voice"}]
    assert "nicknamed" not in view and BEARD not in view["summary"]


def test_visits_before_the_name_belong_to_the_person():
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", BEARD))
    clock.skip(GAP_MIN + 1)
    session.set_speaker(_voice("v1", BEARD, name="Саша"))
    assert [(row["name"], row["visits"]) for row in log.view()["people"]] == [("Саша", 2)]


def test_a_new_nickname_replaces_the_old_one():
    """Кличку пересмотрели по поведению (этап 8): в журнале - нынешняя, а человек один."""
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", BEARD))
    clock.skip(4)
    session.set_speaker(_voice("v1", WAGNER))
    view = log.view()
    assert _names(view) == ([], [WAGNER]) and view["nicknamed"][0]["visits"] == 1


def test_a_face_named_later_continues_the_visit():
    """Сашу узнали по голосу, а лицо рядом ещё ходило под кличкой; лицу дали имя - две записи, но приход один."""
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", name="Саша"))
    clock.skip(2)
    log.seen(None, FACE, nickname=BEARD, ref="f7")
    clock.skip(2)
    log.seen("Саша", FACE, ref="f7")
    assert log.view()["people"] == [
        {"name": "Саша", "visits": 1, "first_min_ago": 4, "last_min_ago": 0, "via": "face,voice"}]


def test_a_named_person_does_not_become_a_nickname():
    """Голос Саши на этот раз не узнан, а кличка его профиля пришла: приход Саши остаётся Сашиным."""
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", BEARD, name="Саша"))
    clock.skip(4)
    session.set_speaker(_voice("v1", BEARD))
    assert _names(log.view())[0] == ["Саша"]


def test_the_shared_nickname_of_a_face_and_a_voice_is_one_person():
    """Лицо и голос одного человека носят одну кличку (этап 9): две встречи рядом - один приход двумя каналами."""
    clock, log, session = _journal()
    log.seen(None, FACE, nickname=BEARD, ref="f7")
    clock.skip(1)
    session.set_speaker(_voice("v1", BEARD))
    view = log.view()
    assert [(row["about_only"]["nickname"], row["visits"], row["via"]) for row in view["nicknamed"]] == [
        (BEARD, 1, "face,voice")]
    clock.skip(1)
    session.set_speaker(_voice("v1", BEARD, name="Саша"))
    assert _names(log.view()) == (["Саша"], []), "назвался голосом - приход лица тоже его"


def _forgotten(ref, me=True, status="done"):
    data = {kn.PERSON_ARG: ref, "me": me, "forgot": ["имя", "голос"]}
    return ActionResult("t9/0", 1, "personality", kn.MEMORY_FORGET_TOOL, "action.local", status, None, data)


def test_who_asked_to_be_forgotten_is_nobody_in_the_journal():
    """«Забудь меня» (rob_box_project ADR-0123 §11): Саша приходил дважды, один раз ещё под кличкой, - на «кто
    приходил?» остаются приходы без имени; Борис и чужая кличка на месте."""
    clock, log, session = _journal()
    session.set_speaker(_voice("v1", BEARD))
    clock.skip(GAP_MIN + 1)
    session.set_speaker(_voice("v2", name="Борис"))
    session.set_speaker(_voice("v3", WAGNER))
    session.set_speaker(_voice("v1", BEARD, name="Саша"))
    log.seen("Саша", FACE, ref="f7")
    log.outcome(_forgotten("v1"))
    view = log.view()
    assert _names(view) == (["Борис"], [WAGNER]) and view["unnamed"] == {"voice": 1, "voice,face": 1}
    assert "Саша" not in str(view) and BEARD not in str(view)


@pytest.mark.parametrize("outcome", [_forgotten("v1", me=False), _forgotten("v1", status="rejected"),
                                     _forgotten("v2"), _forgotten("")],
                         ids=["records-only", "asked-first", "another", "nobody"])
def test_the_journal_forgets_only_the_one_who_was_erased(outcome):
    _clock, log, session = _journal()
    session.set_speaker(_voice("v1", name="Саша"))
    log.outcome(outcome)
    assert _names(log.view()) == (["Саша"], [])


def test_a_crowd_of_nicknames_is_cut_and_counted():
    clock, log, _session = _journal()
    extra = 3
    nicknames = [f"Гость номер {word}" for word in ("один", "два", "три", "четыре", "пять", "шесть", "семь")]
    assert len(nicknames) == kn.SHIFT_SECTION_MAX_ITEMS + extra
    for number, nickname in enumerate(nicknames):
        log.seen(None, VOICE, nickname=nickname, ref=f"v{number}")
        clock.skip(1)
    view = log.view()
    latest = nicknames[:-kn.SHIFT_SECTION_MAX_ITEMS - 1:-1]
    assert _names(view)[1] == latest
    assert f"по кличкам: {', '.join(latest)} и ещё {extra}" in view["summary"]


@pytest.mark.parametrize("heard", [
    _voice("v1", state="contested"), _voice("v1", state="tentative", name="Саша"), _voice("v1"), _voice(None),
], ids=["contested", "tentative", "no-nickname", "nobody"])
def test_a_voice_without_a_nickname_stays_an_appearance(heard):
    _clock, log, session = _journal()
    session.set_speaker(heard)
    view = log.view()
    assert view["unnamed"] == {"voice": 1} and _names(view) == ([], [])


def test_a_heavy_night_with_nicknames_stays_within_the_budget():
    """Тяжёлая ночь ``test_shift_log.py`` и к ней десять безымянных с длинными кличками: раздел не больше 60 % бюджета
    снимка."""
    clock, log, session = _journal()
    tools = [tool for tool, cls in kn.TOOL_CLASSES.items()
             if cls not in ("query", "action.perform") and tool not in kn.SHIFT_SKIP_TOOLS]
    for number in range(24):
        if number < 9:
            log.seen(f"Константин-{number}", VOICE, ref=f"n{number}")
        if number < 10:
            log.seen(None, FACE if number % 2 else VOICE, nickname=f"Неутомимый любитель электрогитар {number}",
                     ref=f"g{number}")
        if number < 8:
            log.seen(None, FACE if number % 2 else VOICE)
        status = ("done", "rejected", "cancelled")[number % 3]
        log.outcome(ActionResult(f"t{number}/0", 0, "personality", tools[number % len(tools)], "action.media", status,
                                 "busy" if status == "rejected" else None))
        clock.skip(GAP_MIN + 1)
    section = log.section("подведи итог ночи")
    tokens = estimate_tokens(build_context(section))
    assert tokens <= kn.CONTEXT_BUDGET_TOKENS["snapshot"] * 6 // 10, tokens
    rows = section[SECTION]
    assert len(rows["people"]) + len(rows["nicknamed"]) <= kn.SHIFT_SECTION_MAX_ITEMS
