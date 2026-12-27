"""Выступление (ADR-0150 §5.6.3, §5.6.4; PR-7c #3700) на фейковых владельцах речи и музыки (:mod:`perform_sim`):
жизненный цикл под бит, эталонные сценарии X3 («и про енота»), X5 («хватит»), #993 («добавь бит»), отказы подложки
(вторая попытка, ``perform.no_backing.{quota,timeout}``), О7 (правка не успела к границе), блок контекста LLM."""

import pytest

from perform_sim import LATENCY_MS, Sim

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.command import Expression, Performance
from rob_box_dialog.plan.backing import MusicStop
from rob_box_dialog.plan.perform import Cancel, PerformBlock, Say, context_block, edit_asks_backing
from rob_box_dialog.plan.runner import LOG_MARK as LOG
from rob_box_dialog.plan.runner import PlanRunner
from rob_box_dialog.plan.segments import FIXED
from rob_box_dialog.plan.sync import BeatGrid, beat_offset_ms

SEGS = (
    "Я комар, звеню над ухом всю ночь подряд.\nТы не спишь, а я доволен и крылья гудят.",
    "Ищу тёплую руку, мне нужен ужин.\nТы включаешь свет, а я уже не нужен.",
    "Прячусь за шторой, жду темноты опять.\nКомариный рэп нельзя перестать читать.",
    "Летом я король, зимой меня не видно.\nКто меня прихлопнет — тому будет обидно.",
    "Пищу на басах, ловлю ритм с потолка.\nМоя песня тонкая, но очень долга.",
    "Вот и утро, я устал, пора домой.\nЗавтра снова прилечу — я твой герой.",
)
NEW = (
    "А вот енот пришёл, полоскает бельё.\nОн ночной бандит, и всё тут своё.",
    "Енот и комар — два ночных брата.\nОдин шуршит, другой звенит, и вся хата.",
    "Енот моет лапы, комар точит нос.\nКто кого переиграет — вот вопрос.",
    "Утро наступило, енот ушёл в нору.\nКомар остался петь — и снова поутру.",
)
BAR_S = 2.0  # 120 BPM, 4/4


def rap(backing="beat", segments=SEGS):
    return Performance(kind="rap", segments=segments, backing=backing)


def song(backing="beat", segments=SEGS):
    return Performance(kind="song", segments=segments, backing=backing)


def on_bar(sim, t):
    k = (t - sim.track_started_at) / BAR_S
    return abs(k - round(k)) < 1e-6


# --- жизненный цикл ------------------------------------------------------------------------------------------------

def test_rap_with_beat_every_line_starts_on_a_bar_and_beat_outros():
    sim = Sim(rap())
    sim.start()
    started = [e for _, e in sim.effects]
    assert started[0].kind == "block_start"
    assert [s for s in started if isinstance(s, Say)] == []  # пред-синтез ждёт подложку: её такт едет в реплике (#4241)
    (backing,) = sim.backings()
    estimate = sum(len(s) for s in SEGS) / kn.SPEECH_CHARS_PER_S_GUESS
    assert backing.mood == kn.PERFORM_BACKING_MOODS["beat"][0] and not backing.extend
    assert backing.min_s == pytest.approx(estimate * kn.PERFORM_FORM_MARGIN + kn.PERFORM_OUTRO_S, abs=0.1)

    sim.run(300)

    assert sim.block.ended and sim.block.end_reason == "done"
    assert sim.heard[0].text == phrases.text("perform.backing_started")  # «Поехали!» — на первом такте
    assert [h.text for h in sim.segments_heard()] == list(SEGS)
    assert all(h.outcome == "finished" for h in sim.heard)  # 0 cancelled между сегментами
    for h in sim.heard:
        assert h.start == pytest.approx(h.at) and on_bar(sim, h.start)
    for a, b in zip(sim.heard, sim.heard[1:]):
        # не внахлёст и не дольше такта паузы сверх хвоста владельца речи (#3700: такт в хвосте пропускается)
        assert a.end - 1e-6 <= b.start < a.end + kn.SPEECH_RELEASE_TAIL_S + BAR_S
    assert sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]  # outro после речи
    last_end = max(h.end for h in sim.heard)
    stop_t = next(t for t, e in sim.music_log if isinstance(e, MusicStop))
    assert stop_t >= last_end - LATENCY_MS / 1000.0
    (end,) = sim.events("block_end")
    assert (end.segment_no, end.synced, end.reason) == (len(SEGS), True, "done")
    assert [e.segment_no for e in sim.events("segment_started")] == [1, 2, 3, 4, 5, 6]
    assert all(e.synced for e in sim.events("segment_started"))
    assert sim.block.summary()["spoken_chars"] == sum(len(s) for s in SEGS)
    segments = [e for _, e in sim.effects if isinstance(e, Say) and not e.key]
    assert {e.beat_s for e in segments} == {BAR_S}  # пред-синтез и звучание — с тактом подложки


def test_rap_over_playing_music_does_not_replace_or_stop_it():
    """#4694 n810: рэп с ``backing=beat`` поверх играющего трека — без ``AskReplace``, без своего бита и без остановки
    чужой музыки."""
    sim = Sim(rap())  # backing=beat
    sim.start(playing="Existing Beat")
    sim.run(300)
    assert sim.asks == []
    assert sim.backings() == []
    assert sim.music_stops() == []
    assert sim.block.end_reason == "done"
    assert [h.text for h in sim.segments_heard()] == list(SEGS)


def test_without_backing_reads_back_to_back_and_honestly_unsynced():
    sim = Sim(song(backing="none"))
    sim.start()
    sim.run(300)
    assert sim.backings() == [] and sim.music_stops() == []
    heard = sim.segments_heard()
    assert [h.text for h in heard] == list(SEGS) and all(h.at == 0.0 for h in heard)
    for a, b in zip(heard, heard[1:]):
        assert b.start == pytest.approx(a.end)  # очередь владельца речи — встык
    (end,) = sim.events("block_end")
    assert end.synced is False and not any(e.synced for e in sim.events("segment_started"))


def test_a_first_segment_of_unknown_length_leaves_the_next_to_be_edited():
    """Первый сегмент сказки звучит по мере синтеза, длительности его владелец речи не называет. Второй отдаётся на звучание
    к концу первого, а не вместе с ним: «и про енота» посреди первого ещё меняет второй."""
    sim = Sim(song(backing="none"), streamed=SEGS[:1])
    sim.start()
    sim.run(stop=lambda: bool(sim.heard))
    sim.run(1.0)
    assert [line.state for line in sim.block.lines.lines[:2]] == ["active", "pending"]
    sim.apply(sim.block.edit(Performance("song", NEW, from_segment=2), sim.t))
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == [SEGS[0], *NEW]


@pytest.mark.parametrize("cps", [6.0, 12.0, 24.0])
def test_a_wrong_guess_of_the_length_leaves_no_hole(cps):
    """Читает вдвое быстрее или медленнее, чем думали: второй сегмент всё равно сразу за первым."""
    sim = Sim(song(backing="none"), streamed=SEGS[:1], cps=cps)
    sim.start()
    sim.run(300)
    first, second = sim.segments_heard()[:2]
    assert second.start - first.end == pytest.approx(0.0, abs=0.01)


def test_acapella_rap_keeps_its_own_beat():
    """#5542, «зачитай рэп акапелла»: подложки нет, а куплеты шли ровной речью. Теперь строки получают такт на 90
    ударах, и следующий куплет встаёт на половину такта, отсчитанную от первого слова."""
    sim = Sim(rap(backing="none"))
    sim.start()
    sim.run(300)
    assert sim.backings() == [] and sim.music_stops() == []
    heard = sim.segments_heard()
    assert [h.text for h in heard] == list(SEGS) and all(h.outcome == "finished" for h in heard)
    segments = [e for _, e in sim.effects if isinstance(e, Say) and not e.key]
    assert {e.beat_s for e in segments} == {240.0 / kn.RAP_BPM}
    half = kn.RAP_GRID_BEATS * 60.0 / kn.RAP_BPM
    for before, after in zip(heard, heard[1:]):
        steps = (after.start - heard[0].start) / half
        assert steps == pytest.approx(round(steps), abs=1e-6)
        assert before.end <= after.start < before.end + kn.SPEECH_RELEASE_TAIL_S + half
    assert all(e.synced for e in sim.events("segment_started")) and sim.events("block_end")[0].synced
    assert any("рэп держит свой такт, 90 ударов в минуту" in line for line in sim.logs)


def test_rap_without_backing_over_foreign_music_keeps_no_beat_of_its_own():
    sim = Sim(rap(backing="none"))
    sim.start(playing="Existing Beat")
    sim.run(300)
    assert {e.beat_s for _, e in sim.effects if isinstance(e, Say)} == {0.0}
    assert not any(e.synced for e in sim.events("segment_started"))


def test_a_verse_written_in_one_line_goes_to_the_voice_in_lines():
    """Адаптер голоса читает рэп в такт по строкам: куплет, который модель написала сплошь, уходит построчно."""
    verse = SEGS[0].replace("\n", " ")
    sim = Sim(rap(segments=(verse, SEGS[1])))
    sim.start()
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == list(SEGS[:2])
    assert sim.block.lines.segments()[0].text == verse  # модели — как она написала
    told = Sim(song(segments=(verse, SEGS[1])))
    told.start()
    told.run(300)
    assert told.segments_heard()[0].text == verse


def test_an_edit_goes_on_in_the_voice_the_performance_was_asked_in():
    """«Зачитай рэп химерой» → «и про енота»: голоса просьба уже не называет, а рэп один."""
    perf = Performance(kind="rap", segments=SEGS, backing="beat", voice_per_segment=("chimera_male",) * len(SEGS))
    sim = Sim(perf)
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.apply(sim.block.edit(Performance(kind="rap", segments=NEW, from_segment=4), sim.t))
    sim.run(300)
    assert [h.text for h in sim.segments_heard()][-1] == NEW[-1]
    assert {e.voice for _, e in sim.effects if isinstance(e, Say) and not e.key} == {"chimera_male"}


def test_late_start_is_honestly_not_synced():
    """Сегмент встал на 0.3 с позже такта (сбой очереди владельца речи): ``synced=false`` у него и у итога."""
    sim = Sim(rap(), hiccup={SEGS[2]: 0.3})
    sim.start()
    sim.run(300)
    assert [e.synced for e in sim.events("segment_started")] == [True, True, False, True, True, True]
    assert sim.events("block_end")[0].synced is False and sim.block.summary()["synced"] is False


def test_prediction_eta_counts_down():
    sim = Sim(rap())
    sim.start()
    sim.run(300)
    etas = [e.eta_ms for e in sim.events("prediction")]
    assert len(etas) == len(SEGS) and etas == sorted(etas, reverse=True) and etas[-1] > 0


# --- отказ подложки: фолбек и фраза по причине (О10) -----------------------------------------------------------------

def test_quota_twice_then_honest_phrase_and_reading_without_beat():
    sim = Sim(rap(), music=("rejected:quota", "rejected:quota"))
    sim.start()
    sim.run(300)
    assert [b.mood for b in sim.backings()] == list(kn.PERFORM_BACKING_MOODS["beat"])  # вторая попытка — другим
    first = sim.heard[0]
    assert first.key == "perform.no_backing.quota"
    assert first.text == "Всё, братан, приплыли — бит сегодня без денег, читаю так."
    assert [h.text for h in sim.segments_heard()] == list(SEGS)
    assert sim.music_stops() == []
    assert sim.block.summary()["backing"] == "failed" and sim.block.summary()["backing_reason"] == "quota"
    assert {e.beat_s for _, e in sim.effects if isinstance(e, Say) and not e.key} == {240.0 / kn.RAP_BPM}  # свой такт


def test_first_attempt_rejected_second_mood_plays():
    sim = Sim(rap(), music=("rejected:compose_error", "ok"))
    sim.start()
    sim.run(300)
    assert len(sim.backings()) == 2
    assert sim.heard[0].key == "perform.backing_started"
    assert all(on_bar(sim, h.start) for h in sim.heard)


def test_backing_silent_six_seconds_then_timeout_phrase_and_late_start_is_stopped():
    """Бит не встал за срок: читаем без него, деку вслепую не гасим (на ней мог оказаться трек человека, хвост ревью
    PR #4111); поздний исход запроса приходит с id и снимается по нему."""
    sim = Sim(rap(), music=("silent",))
    t0 = sim.t
    sim.start()
    sim.run(kn.PERFORM_BACKING_START_S + 0.05)
    assert sim.music_stops() == []  # вслепую не снимаем
    sim.run(2.0)
    sim.backing_outcome("started", "late", {"bpm": 120, "beat_at": sim.t, "bar_beats": 4})
    assert sim.music_stops()[-1] == MusicStop("now", "backing_late", "late")
    sim.run(300)
    assert sim.heard[0].key == "perform.no_backing.timeout"
    assert sim.heard[0].start - t0 < kn.PERFORM_BACKING_START_S + 3
    assert [h.text for h in sim.segments_heard()] == list(SEGS)


# --- X3: «и про енота» — MERGE в PENDING ---------------------------------------------------------------------------

def test_x3_edit_pending_replaces_not_started_segments_and_keeps_the_beat():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    assert sim.block.active_segment == 2
    sim.apply(sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=3), sim.t))
    sim.run(300)
    heard = sim.segments_heard()
    assert [h.text for h in heard] == [SEGS[0], SEGS[1], *NEW]
    assert heard[1].outcome == "finished" and heard[1].spoken_chars == len(SEGS[1])  # сегмент 2 дочитан
    assert [e.segment_no for e in sim.events("segment_replaced")] == [3, 4, 5, 6]
    assert all(h.outcome == "finished" for h in sim.heard)
    assert sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]  # подложка не прерывалась
    assert all(on_bar(sim, h.start) for h in sim.heard)


def _log_lines(sim):
    """Строки лога ``🗓️ [plan] PlanEvent …`` по событиям симуляции — теми же ``PlanRunner.emit``, что в ноде."""
    lines = []
    runner = PlanRunner(log=lines.append)
    for event in sim.plan_events:
        runner.emit(event)
    return lines


def test_plan_event_log_has_what_the_acceptance_needs_x3():
    """A20 по ``docker logs``: сегмент 2 дочитан и на такте (``spoken_chars == text_len``, ``synced=true``),
    ``segment_replaced`` 3–6, старты — на доле (A19: ``offset_ms``)."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.apply(sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=3), sim.t))
    sim.run(300)
    lines = _log_lines(sim)
    n = len(SEGS[1])
    assert any("PlanEvent segment_finished " in ln and " seg=2 synced=true " in ln
               and f"spoken_chars={n} text_len={n} " in ln for ln in lines), lines
    replaced = [ln for ln in lines if "PlanEvent segment_replaced " in ln and "reason=edit" in ln]
    assert [ln.split(" seg=")[1].split()[0] for ln in replaced] == ["3", "4", "5", "6"]
    starts = [ln for ln in lines if "PlanEvent segment_started " in ln]
    assert len(starts) == 6 and all("synced=true" in ln for ln in starts)
    assert all(abs(e.offset_ms) <= 1 for e in sim.events("segment_started"))  # старт на такте = на доле
    assert all(LOG in ln for ln in lines)


def test_plan_event_log_offset_ms_shows_a_late_segment_a19():
    """Сегмент 3 встал на 0.1 с позже такта (доля 0.5 с — ближайшая своя): его строка ``segment_started`` —
    ``offset_ms=100``, ``synced=false``; позже 0.25 с смещение считается от следующей доли (минус). Без подложки
    смещения нет: ``offset_ms=-``."""
    sim = Sim(rap(), hiccup={SEGS[2]: 0.1})
    sim.start()
    sim.run(300)
    late = [ln for ln in _log_lines(sim) if "PlanEvent segment_started " in ln and " seg=3 " in ln]
    assert len(late) == 1 and "synced=false" in late[0] and "offset_ms=100 " in late[0]
    assert beat_offset_ms(BeatGrid(120.0, 0.0, 4.0), 0.3) == -200  # 0.3 с после доли — ближе к следующей
    bare = Sim(song(backing="none"))
    bare.start()
    bare.run(300)
    assert all("offset_ms=- " in ln for ln in _log_lines(bare) if "PlanEvent segment_started " in ln)


def test_plan_event_log_stop_shows_a_cut_segment_x5():
    """«Хватит»: сегмент 2 дочитан только до конца предложения — ``spoken_chars < text_len``; ``block_end`` — итог."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.run(1.0)
    sim.apply(sim.block.stop(sim.t))
    sim.run(60)
    lines = _log_lines(sim)
    cut = SEGS[1].index(".") + 1
    assert any(" seg=2 " in ln and f"spoken_chars={cut} text_len={len(SEGS[1])} " in ln and "reason=cancelled" in ln
               for ln in lines if "PlanEvent segment_finished " in ln), lines
    (end,) = [ln for ln in lines if "PlanEvent block_end " in ln]
    assert "reason=stopped" in end and f"spoken_chars={len(SEGS[0]) + cut} " in end


def test_x3_longer_edit_adds_segments():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 5)
    sim.apply(sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=6), sim.t))
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == [*SEGS[:5], *NEW]
    assert [e.segment_no for e in sim.events("segment_replaced")] == [6, 7, 8, 9]


def test_o7_edit_not_synthesized_by_the_boundary_yields_to_the_old_segment():
    slow = NEW[0]
    sim = Sim(rap(), synth_s=lambda text: 60.0 if text == slow else 1.0)
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.apply(sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=3), sim.t))
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == [SEGS[0], SEGS[1], SEGS[2], *NEW[1:]]


def test_edit_aimed_at_a_committed_segment_goes_from_the_next_one():
    """Сегмент 3 уже отдан на звучание (граница пройдена): правка «с 3» идёт с 4, её первый куплет не звучит."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2 and sim.block.lines.top(FIXED) == 3)
    sim.apply(sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=3), sim.t))
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == [*SEGS[:3], *NEW[1:]]
    assert [e.segment_no for e in sim.events("segment_replaced")] == [4, 5, 6]


def test_edit_of_a_started_segment_is_rejected_with_a_phrase():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 3)
    sim.apply(sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=2), sim.t))
    (rejected,) = sim.events("rejected")
    assert (rejected.segment_no, rejected.reason) == (2, "edit_started_segment")
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == list(SEGS)
    assert phrases.text("perform.edit_rejected") in [h.text for h in sim.heard]


def test_edit_after_the_end_is_rejected_silently():
    sim = Sim(rap(backing="none"))
    sim.start()
    sim.run(300)
    effects = sim.block.edit(Performance("rap", NEW, from_segment=3), sim.t)
    assert [e.reason for e in effects] == ["not_running"]


# --- X5: «хватит» — до конца предложения, outro ----------------------------------------------------------------------

def test_x5_stop_finishes_the_sentence_drops_the_rest_and_outros():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.run(1.0)
    seg2 = sim.block.lines.first("active")
    t_stop = sim.t
    effects = sim.block.stop(t_stop)
    assert Cancel(seg2.speech_id, "sentence") in effects
    sim.apply(effects)
    sim.run(60)
    heard = sim.segments_heard()
    assert [h.text for h in heard] == list(SEGS[:2])
    assert heard[1].outcome == "cancelled"
    assert heard[1].spoken_chars == SEGS[1].index(".") + 1  # граница первого предложения
    assert heard[1].end - t_stop <= 3.0
    assert sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]
    (end,) = sim.events("block_end")
    assert end.reason == "stopped" and sim.block.ended


def test_stop_before_any_line_cancels_the_pending_backing():
    """«Хватит» до старта бита: деку вслепую не гасим (хвост ревью PR #4111) - исход запроса придёт с id и снимется
    по нему."""
    sim = Sim(rap(), music_delay_s=3.0)
    sim.start()
    sim.run(0.5)
    sim.apply(sim.block.stop(sim.t))
    assert sim.block.ended and sim.music_stops() == []
    sim.run(5.0)  # подложка встала поздно — снять по id
    assert sim.music_stops() == [MusicStop("now", "backing_late", "trk1")]
    assert sim.heard == []


def test_halt_cuts_speech_and_music_now():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    seg2 = sim.block.lines.first("active")
    effects = sim.block.halt(sim.t)
    assert Cancel(seg2.speech_id, "none") in effects and MusicStop("now", "halt", "trk1") in effects
    assert [e.reason for e in effects if getattr(e, "kind", "") == "block_end"] == ["halt"]
    sim.apply(effects)
    sim.run(30)
    assert len(sim.segments_heard()) == 2 and sim.segments_heard()[1].outcome == "cancelled"


def test_3994_stop_keeping_backing_finishes_the_sentence_and_leaves_the_beat_playing():
    """n811: «хватит читать, а музыку оставь» во время рэпа под его бит — предложение дочитано, остальное снято, бит
    без outro доигрывает; дальше он просто музыка: блок его не продлевает и не снимает."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.run(1.0)
    seg2 = sim.block.lines.first("active")
    effects = sim.block.stop(sim.t, keep_backing=True)
    assert Cancel(seg2.speech_id, "sentence") in effects
    assert not [e for e in effects if isinstance(e, MusicStop)]
    sim.apply(effects)
    sim.run(60)
    assert [h.text for h in sim.segments_heard()] == list(SEGS[:2]) and sim.segments_heard()[1].outcome == "cancelled"
    assert sim.block.ended and sim.block.end_reason == "stopped"
    assert sim.music_stops() == [] and sim.block.backing.state == "kept"
    backings = len(sim.backings())
    sim.music_event("nearly_finished", "trk1", {"form_end_beat": 64})
    sim.music_event("finished", "trk1")
    assert len(sim.backings()) == backings and sim.music_stops() == []


def test_3994_halt_keeping_backing_cuts_speech_now_and_leaves_the_beat():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    effects = sim.block.halt(sim.t, keep_backing=True)
    assert not [e for e in effects if isinstance(e, MusicStop)]
    assert [e.reason for e in effects if getattr(e, "kind", "") == "block_end"] == ["halt"]
    assert sim.block.backing.state == "kept"


def test_3994_keep_backing_before_the_beat_started_still_cancels_the_request():
    """Бит ещё не встал — оставлять нечего: заказ снимается, как у простого «хватит» (по id, когда встанет)."""
    sim = Sim(rap(), music_delay_s=3.0)
    sim.start()
    sim.run(0.5)
    sim.apply(sim.block.stop(sim.t, keep_backing=True))
    assert sim.block.ended and sim.music_stops() == []
    sim.run(5.0)
    assert sim.music_stops() == [MusicStop("now", "backing_late", "trk1")]


def test_someone_elses_cancel_stops_the_performance_with_outro():
    """Реплику выступления отменил не этот модуль (перебивание v1): дальше не читаем, подложке outro."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim._cancel(Cancel(sim.block.lines.first("active").speech_id))
    sim.run(30)
    assert len(sim.segments_heard()) == 2 and sim.block.end_reason == "stopped"
    assert sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]


# --- #993: «добавь бит» во время чтения -----------------------------------------------------------------------------

def test_993_add_beat_during_reading_next_segment_on_the_bar_speech_not_cut():
    sim = Sim(song(backing="none"))
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 1)
    effects = sim.block.add_backing("beat", sim.t)
    assert [type(e).__name__ for e in effects] == ["Backing"]
    sim.apply(effects)
    sim.run(300)
    heard = sim.segments_heard()
    assert [h.text for h in heard] == list(SEGS) and all(h.outcome == "finished" for h in heard)
    synced = [e.synced for e in sim.events("segment_started")]
    assert synced == [False, True, True, True, True, True]
    assert all(on_bar(sim, h.start) for h in heard[1:])
    assert sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]
    assert sim.block.add_backing("beat", sim.t) == []  # выступления уже нет


# --- #4085: выступление снимает только свою подложку ---------------------------------------------------------------

def test_4085_music_ordered_during_a_beatless_performance_is_not_stopped_at_its_end():
    """Прослушивание PR-14 27.10: сказка без бита, человек посреди неё: «поставь фоном спокойный бит на Ренардо» —
    трек встал (событие плеера), сказка дочитана — конец выступления его не снимает: это музыка человека."""
    sim = Sim(song(backing="none"))
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.music_event("started", "req11344:02:A", {"bpm": 136.0, "beat_at": sim.t, "bar_beats": 4})
    sim.run(300)
    assert sim.block.ended and sim.block.end_reason == "done"
    assert [h.text for h in sim.segments_heard()] == list(SEGS)
    assert sim.music_stops() == [] and sim.block.backing.state == "none" and sim.block.backing.track_id == ""
    assert not any(e.synced for e in sim.events("segment_started"))  # чужой трек — не наша сетка тактов


def test_4085_enough_reading_keep_music_over_a_beatless_performance_stops_no_music():
    """«Хватит читать, а музыку оставь» (``stop`` с ``keep_backing``) над чтением поверх чужой музыки: речь снята,
    стопа музыки нет."""
    sim = Sim(rap(backing="none"))
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 1)
    sim.music_event("started", "person", {"bpm": 120.0, "beat_at": sim.t, "bar_beats": 4})
    sim.apply(sim.block.stop(sim.t, keep_backing=True))
    sim.run(300)
    assert sim.block.ended and sim.block.end_reason == "stopped" and len(sim.segments_heard()) == 1
    assert sim.music_stops() == []


def test_4085_foreign_track_while_the_beat_is_requested_is_not_adopted():
    """Бит выступления ещё не встал, а плеер сообщил о чужом треке: id неизвестен, но это не исход нашего запроса —
    не наш; наш встаёт по ответу тула, его и снимает outro."""
    sim = Sim(rap(), music_delay_s=3.0)
    sim.start()
    sim.run(1.0)
    sim.music_event("started", "person", {"bpm": 90.0, "beat_at": sim.t, "bar_beats": 4})
    assert sim.block.backing.state == "requested" and sim.block.backing.track_id == ""
    sim.run(300)
    assert sim.block.backing.track_id == "trk1"
    assert sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]


def test_4085_foreign_track_after_the_beat_timed_out_is_not_stopped_as_late():
    """После отказа бита по сроку исход запроса ещё в пути: его поздний ``started`` — наш (снять по id). Чужой трек в
    это окно — событие плеера, не исход нашего запроса: «поздним битом» он не считается и не снимается. Хвост ревью
    PR #4111: таймаут сам деку не гасит — трек человека, заказанный в эти секунды, он не снимал бы."""
    sim = Sim(rap(), music=("silent",))
    sim.start()
    sim.run(kn.PERFORM_BACKING_START_S + 0.05)
    assert sim.music_stops() == []
    sim.run(1.0)
    sim.music_event("started", "person", {"bpm": 120, "beat_at": sim.t, "bar_beats": 4})
    sim.run(300)
    assert sim.music_stops() == []


def test_4111_person_track_in_the_wait_window_survives_while_our_late_beat_is_stopped_by_id():
    """Человек поставил трек, пока бит просили; бит не встал за срок и встал позже. Снимается ровно наш бит по id,
    трек человека - нет (``MusicStop`` без id больше не существует)."""
    sim = Sim(rap(), music=("silent",))
    sim.start()
    sim.run(2.0)
    sim.music_event("started", "person", {"bpm": 90.0, "beat_at": sim.t, "bar_beats": 4})
    sim.run(kn.PERFORM_BACKING_START_S)
    assert sim.music_stops() == [] and sim.block.backing.state == "failed"
    sim.backing_outcome("started", "our-beat", {"bpm": 120, "beat_at": sim.t, "bar_beats": 4})
    assert sim.music_stops() == [MusicStop("now", "backing_late", "our-beat")]
    sim.music_event("started", "person-2", {"bpm": 100, "beat_at": sim.t, "bar_beats": 4})  # ещё один чужой
    sim.run(300)
    assert [s.track_id for s in sim.music_stops()] == ["our-beat"]


def test_4111_not_started_beat_with_id_is_cancelled_by_id_after_the_performance_gave_up():
    """Отказ ``not_started`` с id: трек поставлен владельцу, но не встал и может встать позже. Выступление сдалось
    (срок) - отмена по этому id; отказ без id (нечего отменять) ничего не снимает."""
    sim = Sim(rap(), music=("silent",))
    sim.start()
    sim.run(kn.PERFORM_BACKING_START_S + 0.05)
    sim.backing_outcome("rejected", "pending-beat", {"reason": "not_started"})
    assert sim.music_stops() == [MusicStop("now", "backing_late", "pending-beat")]

    quiet = Sim(rap(), music=("silent",))
    quiet.start()
    quiet.run(kn.PERFORM_BACKING_START_S + 0.05)
    quiet.backing_outcome("rejected", None, {"reason": "error"})
    assert quiet.music_stops() == []


def test_4111_only_the_outcome_of_our_own_request_is_ours():
    """Исход запроса - один раз: второй ответ тула (чужой, поздний) после того, как исход принят, не наш."""
    sim = Sim(rap(), music=("silent",))
    sim.start()
    sim.run(kn.PERFORM_BACKING_START_S + 0.05)
    sim.backing_outcome("started", "late-1", {"bpm": 120, "beat_at": sim.t, "bar_beats": 4})
    sim.backing_outcome("started", "someone-else", {"bpm": 120, "beat_at": sim.t, "bar_beats": 4})
    assert [s.track_id for s in sim.music_stops()] == ["late-1"]


def test_4111_music_stop_without_a_track_id_cannot_be_built():
    """Структура, а не договорённость (ADR-0148): снять вслепую выступление не может - у ``MusicStop`` id обязателен."""
    with pytest.raises(TypeError):
        MusicStop("now", "halt")  # type: ignore[call-arg]


def test_4085_person_track_replacing_the_beat_is_not_stopped_at_the_end():
    """Свой бит играл, человек поставил другой трек (деку заняла другая музыка): тактов больше нет, конец выступления
    чужой трек не снимает."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.music_event("started", "person", {"bpm": 90.0, "beat_at": sim.t, "bar_beats": 4})
    sim.run(300)
    assert sim.block.backing.state == "ended" and sim.music_stops() == []
    assert [e.synced for e in sim.events("segment_started")][2:] == [False] * 4


# --- человек заказал песню или пьесу посреди чтения: чтение уступает -----------------------------------------------

def ordered(sim, track, content="", **fields):
    """Событие плеера: на деке музыка человека. ``content`` - песня с голосом, названная пьеса или фон (поля нет)."""
    base = {"bpm": 176.0, "beat_at": sim.t, "bar_beats": 4, "ts": sim.t, **fields}
    sim.music_event("started", track, {**base, **({"content": content} if content else {})})


def reading(backing="beat", no=2, **kw):
    """Чтение, у которого звучит сегмент ``no``."""
    sim = Sim(rap(backing), **kw)
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == no)
    return sim


@pytest.mark.parametrize("backing", ["beat", "none"])
def test_a_song_ordered_over_the_reading_silences_it_at_once(backing):
    """Живой 24.12 12:53:17: рэп под свой бит, «робот хором спой эту песню» - хор запел, а рэп читался поверх него ещё
    15 с. Два голоса разом не разобрать: чтение замолкает сразу, с середины предложения; чужую песню не снимает."""
    sim = reading(backing)
    sim.run(1.0)
    sang_at = sim.t
    ordered(sim, "gen_05bf5fe1", kn.MUSIC_SONG)
    assert sim.block.ended and sim.block.end_reason == "stopped"
    sim.run(300)
    last = sim.segments_heard()[-1]
    assert last.text == SEGS[1] and last.outcome == "cancelled" and last.spoken_chars < SEGS[1].index(".")
    assert last.end == pytest.approx(sang_at + LATENCY_MS / 1000.0)
    assert sim.music_stops() == [] and len(sim.events("block_end")) == 1
    assert any("заиграла песня gen_05bf5fe1 — чтение уступает" in line for line in sim.logs)


def test_a_song_over_a_reading_whose_beat_is_on_its_way_takes_that_beat_off_by_its_id():
    """Бит ещё просили, а запела песня человека: чтения не будет, поздний бит снимается по id, песня остаётся."""
    sim = Sim(rap(), music=("silent",))
    sim.start()
    sim.run(1.0)
    ordered(sim, "choir", kn.MUSIC_SONG)
    assert sim.block.ended and sim.music_stops() == [] and sim.segments_heard() == []
    sim.backing_outcome("started", "our-beat", {"bpm": 120, "beat_at": sim.t, "bar_beats": 4})
    sim.run(300)
    assert sim.music_stops() == [MusicStop("now", "backing_late", "our-beat")] and sim.segments_heard() == []


def test_a_piece_that_took_our_beat_lets_the_sentence_finish_and_no_more():
    """Живой 21.12 09:18:03: рэп под свой бит, «робот я имел ввиду возьми продиджи произведение» - пьеса заиграла вместо
    бита, а рэп читался поверх неё ещё 40 с. Начатое предложение досказывается, дальше - только пьеса."""
    sim = reading()
    sim.run(1.0)
    ordered(sim, "classic:firestar:A", kn.MUSIC_PIECE)
    assert not sim.block.ended and sim.block.phase == "stopping"
    sim.run(300)
    last = sim.segments_heard()[-1]
    assert last.text == SEGS[1] and last.outcome == "cancelled"
    assert last.spoken_chars == SEGS[1].index(".") + 1
    assert sim.block.end_reason == "stopped" and sim.music_stops() == []
    assert any("заиграла пьеса classic:firestar:A — чтение уступает" in line for line in sim.logs)


@pytest.mark.parametrize("backing, content", [("beat", ""), ("none", ""), ("none", kn.MUSIC_PIECE)])
def test_background_music_and_a_piece_under_a_beatless_reading_do_not_silence_it(backing, content):
    """Бит, трек под настроение и сет - фон: читаем поверх. Пьеса без своего бита у чтения - тоже подклад («почитай
    стих под Лунную»)."""
    sim = reading(backing)
    ordered(sim, "person", content)
    sim.run(300)
    assert sim.block.end_reason == "done" and [h.text for h in sim.segments_heard()] == list(SEGS)
    assert all(h.outcome == "finished" for h in sim.segments_heard()) and sim.music_stops() == []


def test_music_that_started_before_the_reading_is_what_it_reads_over():
    """«Агитируй толпу под Калинку-Малинку» (решение Шифу 28.10): песню и чтение заказала одна команда, песня встала
    раньше чтения, а событие плеера дошло уже до блока. Чтение идёт поверх неё."""
    sim = Sim(rap(backing="none"))
    sim.start()
    ordered(sim, "kalinka", kn.MUSIC_SONG, ts=sim.t - 0.2)
    sim.run(300)
    assert sim.block.end_reason == "done" and [h.text for h in sim.segments_heard()] == list(SEGS)


def test_a_song_event_without_its_time_counts_as_ordered_now():
    sim = reading("none")
    ordered(sim, "choir", kn.MUSIC_SONG, ts=None)
    assert sim.block.ended and sim.block.end_reason == "stopped"


@pytest.mark.parametrize("content", [kn.MUSIC_SONG, kn.MUSIC_PIECE])
def test_while_the_person_is_asked_about_the_playing_music_no_song_cancels_the_reading(content):
    """«Сейчас играет X, выключить и зачитать?» - решает ответ человека, а не следующая песня."""
    sim = Sim(song())
    sim.start(playing="Existing Song")
    sim.run(1.0)
    ordered(sim, "next", content)
    assert sim.block.backing.state == "asking" and not sim.block.ended
    sim.apply(sim.block.answer(False, sim.t))
    sim.run(300)
    assert sim.block.end_reason == "done" and [h.text for h in sim.segments_heard()] == list(SEGS)


def test_our_own_beat_is_never_the_song_that_silences_the_reading():
    sim = reading()
    ordered(sim, "trk1", kn.MUSIC_SONG)
    sim.run(300)
    assert sim.block.end_reason == "done" and sim.music_stops() == [MusicStop("bar", "perform_end", "trk1")]


def test_only_a_started_track_silences_the_reading():
    """Поле ``content`` есть и у других событий трека (``finished`` песни, что пела до чтения)."""
    sim = reading("none")
    sim.music_event("finished", "choir", {"content": kn.MUSIC_SONG, "ts": sim.t})
    sim.run(300)
    assert sim.block.end_reason == "done"


def test_a_song_after_enough_cuts_the_sentence_and_a_piece_lets_it_finish():
    """«Хватит» уже сказано, предложение досказывается: песня обрывает и его, пьеса - нет; конец выступления один."""
    for content, outcome in ((kn.MUSIC_SONG, "cut"), (kn.MUSIC_PIECE, "sentence")):
        sim = reading()
        sim.run(1.0)
        sim.apply(sim.block.stop(sim.t))
        cancels = sum(isinstance(effect, Cancel) for _, effect in sim.effects)
        ordered(sim, "person", content)
        again = sum(isinstance(effect, Cancel) for _, effect in sim.effects) - cancels
        sim.run(300)
        whole = sim.segments_heard()[-1].spoken_chars == SEGS[1].index(".") + 1
        assert (whole, again) == ((True, 0) if outcome == "sentence" else (False, 1)), content
        assert len(sim.events("block_end")) == 1 and sim.block.end_reason == "stopped" and sim.music_stops() == []


def test_a_song_after_the_reading_has_ended_changes_nothing():
    sim = reading("none")
    ordered(sim, "choir", kn.MUSIC_SONG)
    effects, logs = len(sim.effects), len(sim.logs)
    ordered(sim, "choir", kn.MUSIC_SONG)
    ordered(sim, "next", kn.MUSIC_PIECE)
    assert (len(sim.effects), len(sim.logs)) == (effects, logs)


# --- подложка: продление и конец -----------------------------------------------------------------------------------

def test_nearly_finished_extends_the_backing_when_speech_is_longer():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 1)
    sim.music_event("nearly_finished", "trk1", {"form_end_beat": 32 + 16, "lead_beats": 8})  # конец формы через 8 с
    (ext,) = [b for b in sim.backings() if b.extend]
    assert ext.min_s > 20


def test_nearly_finished_ignored_when_form_outlasts_speech():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 1)
    sim.music_event("nearly_finished", "trk1", {"form_end_beat": 32 + 400, "lead_beats": 8})
    assert [b for b in sim.backings() if b.extend] == []


def test_backing_ending_early_continues_without_bars():
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    sim.music_event("finished", "trk1")
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == list(SEGS)
    assert [e.synced for e in sim.events("segment_started")][2:] == [False] * 4
    assert sim.music_stops() == []  # нечего снимать


def test_presynth_rejected_line_goes_with_synthesis_in_path():
    sim = Sim(rap(), fail_presynth=(SEGS[2],))
    sim.start()
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == list(SEGS)


# --- что видят валидатор и LLM -------------------------------------------------------------------------------------

def test_context_block_has_done_and_active_verbatim_and_first_pending_number():
    sim = Sim(rap())
    assert sim.block.active_segment == 0
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    ctx = context_block(sim.block, sim.t)
    assert ctx["done"] == [SEGS[0]] and ctx["active"] == {"no": 2, "text": SEGS[1]}
    assert ctx["first_pending"] == 3 and ctx["next_fixed"] == [] and ctx["segments_total"] == 6
    assert ctx["backing"] == "playing" and ctx["synced"] is True and ctx["remaining_s"] > 10
    assert sim.block.active_segment == 2
    sim.run(300)
    assert sim.block.active_segment is None


def test_3930_stream_break_is_not_a_finished_segment():
    """Обрыв потока после звука (#3930): сегмент не дочитан и не успешный.

    ``rejected`` с долей сказанного закрывает строку сразу. Иначе ``overdue`` через ``PLAN_WAIT_SLACK_S``
    ставит ``done`` на всю длину — хвост, которого не было, считается прозвучавшим."""
    block = PerformBlock(rap(backing="none"), "b1", log=lambda _: None)
    first = next(e for e in block.start(0.0) if isinstance(e, Say) and not e.key)
    block.on_speech("synthesized", first.speech_id, 0.5, duration_ms=0)
    block.on_speech("started", first.speech_id, 1.0, duration_ms=0)
    spoken = 12
    effects = block.on_speech("rejected", first.speech_id, 2.0, spoken_chars=spoken)
    finished = [e for e in effects if getattr(e, "kind", "") == "segment_finished"]
    assert len(finished) == 1 and finished[0].reason == "cancelled" and finished[0].spoken_chars == spoken
    line = block.lines.find(first.speech_id)
    assert line is not None and line.state == "cancelled"
    assert block.summary()["segments_done"] == 0
    assert block.tick(2.0 + kn.PLAN_WAIT_SLACK_S + 1) == []  # дочитанным задним числом не становится
    assert block.summary()["spoken_chars"] == spoken


def test_lost_events_end_the_block():
    """Сегмент звучит без длительности (поток, #3930), а ``finished`` не пришёл и событий больше нет: выступление не
    висит вечно — снимается по сроку ``RESOURCE_STALE_S``. Владелец, молчащий с самого начала (ни synthesized, ни
    rejected), снимается раньше — сторожем речи (#4151, ``test_perform_long_4151``)."""
    block = PerformBlock(rap(backing="none"), "b1", log=lambda _: None)
    first = next(e for e in block.start(0.0) if isinstance(e, Say))
    block.on_speech("synthesized", first.speech_id, 0.5, duration_ms=0)
    block.on_speech("started", first.speech_id, 1.0, duration_ms=0)
    assert block.tick(kn.RESOURCE_STALE_S - 1) == []
    effects = block.tick(kn.RESOURCE_STALE_S + 2)
    assert block.ended and block.end_reason == "lost"
    assert [e.kind for e in effects if hasattr(e, "kind")][-1] == "block_end"


# --- голос и эмоция сегмента ---------------------------------------------------------------------------------------

def test_segment_voice_and_emotion_reach_the_speech_owner():
    """Сказка разными голосами (#3269): голос и эмоция сегмента — в запросе речи; голос робота это не меняет."""
    perf = Performance(kind="tale", segments=("Жил-был кот.", "А потом пришла лиса."),
                       voice_per_segment=("", "Wise_Woman"),
                       expression_per_segment=(Expression("happy"), Expression("neutral")))
    says = [e for e in PerformBlock(perf, "b1", log=lambda _: None).start(0.0) if isinstance(e, Say)]
    assert [(s.text, s.voice, s.emotion, s.commit) for s in says] == [
        ("Жил-был кот.", "", "happy", False), ("А потом пришла лиса.", "Wise_Woman", "", False)]


# --- пред-синтез, который уже не прозвучит, отменяется (PR-7c ч.3, Г4) --------------------------------------------

def test_replaced_and_dropped_lines_release_their_presynth():
    """Правка заменила сегменты, «хватит» снял не начатые: их отмена выбрасывает готовый PCM у владельца речи."""
    sim = Sim(rap())
    sim.start()
    sim.run(200, stop=lambda: sim.active_no() == 2)
    old_tail = {line.speech_id for line in sim.block.lines.lines if line.no >= 3}
    effects = sim.block.edit(Performance("rap", NEW, backing="beat", from_segment=3), sim.t)
    released = {e.speech_id for e in effects if isinstance(e, Cancel)}
    spare = {line.fallback.speech_id for line in sim.block.lines.lines if line.fallback is not None}
    assert released == old_tail - spare  # готовые прежние версии — запас на границу (О7), остальные — отменены
    sim.apply(effects)
    sim.run(200)
    released_later = {e.speech_id for _, e in sim.effects if isinstance(e, Cancel)}
    assert spare <= released_later  # запас, уступивший правке на границе, тоже отменён


def test_busy_music_is_not_retried_and_reading_goes_over_it():
    """Музыка встала между вопросом и заказом (``busy`` от движка): вторая попытка бессмысленна — чтение без бита
    поверх неё (не в тишину), без фразы об отказе бита."""
    sim = Sim(rap(), music=("rejected:busy", "ok"))
    sim.start()
    sim.run(300)
    assert len(sim.backings()) == 1
    assert [h.text for h in sim.heard] == list(SEGS)


# --- О9 (б), О9′: играет чужая музыка — спросить «выключить и зачитать?» ---------------------------------------------

def _asked(sim):
    sim.start(playing="Still Dre")
    question = phrases.text("perform.ask_replace_music", title="Still Dre")
    (ask,) = sim.asks
    assert sim.backings() == [] and ask.title == "Still Dre"
    sim.run(30, stop=lambda: any(h.text == question and h.outcome for h in sim.heard))
    assert sim.heard[0].text == question and sim.segments_heard() == []  # ждём ответа, куплеты не начаты
    return ask


def test_yes_replaces_the_playing_music_with_the_beat():
    sim = Sim(song())  # песня с beat поверх чужой музыки — по-прежнему спрашивает (контроль #4694)
    _asked(sim)
    sim.apply(sim.block.answer(True, sim.t))
    (backing,) = sim.backings()
    assert backing.replace is True  # хост сначала снимет играющую музыку
    sim.run(300)
    assert [h.text for h in sim.segments_heard()] == list(SEGS)
    assert all(e.synced for e in sim.events("segment_started"))


def test_no_reads_over_the_playing_music_without_a_beat():
    sim = Sim(song())  # песня с beat — отказ на AskReplace, читаем без своего бита поверх чужой музыки
    _asked(sim)
    sim.apply(sim.block.answer(False, sim.t))
    sim.run(300)
    assert sim.backings() == [] and sim.music_stops() == []  # чужую музыку не трогаем
    assert [h.text for h in sim.heard[1:]] == list(SEGS)
    assert sim.block.answer(True, sim.t) == []  # ответ после конца — ничего


def test_silence_after_the_question_is_no():
    sim = Sim(song())  # песня с beat — молчание в окне ответа трактуется как «нет»
    t0 = sim.t
    _asked(sim)
    sim.run(300)
    assert sim.backings() == []
    first = sim.segments_heard()[0]
    assert first.start - t0 >= kn.PERFORM_ASK_WAIT_S - 1  # ждали окно ответа целиком
    assert [h.text for h in sim.segments_heard()] == list(SEGS)


@pytest.mark.parametrize("backing, segments, foreign, asks", [
    # живой 28.10 01:19:53: правка куплетов поверх чужой музыки, модель вернула backing=beat - подложку не просим
    ("beat", ("А вот и комарик.",), True, False),
    ("beat", ("А вот и комарик.", "Писклявый злодей."), True, False),
    # тишина или свой бит: правка куплетов с названной подложкой просит её, как раньше (A22 #3700)
    ("beat", ("Бит пошёл.",), False, True),
    # «добавь бит» без куплетов - отдельная просьба, чужая музыка её не отменяет (ответит плеер)
    ("beat", (), True, True),
    ("beat", (), False, True),
    # подложка не названа - не просим ни при каких условиях
    ("none", ("А вот и комарик.",), True, False),
    ("none", ("А вот и комарик.",), False, False),
    ("none", (), False, False),
])
def test_4029_tail_edit_asks_for_a_backing_only_when_it_can_get_one(backing, segments, foreign, asks):
    assert edit_asks_backing(rap(backing, segments), foreign) is asks
