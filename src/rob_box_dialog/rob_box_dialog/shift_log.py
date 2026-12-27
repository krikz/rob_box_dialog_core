"""Журнал смены: кто приходил, что звучало, что сделал робот — структурой со временем (ADR-0148).

Решение товарища Шифу 27.10: «можно просто вести лог событий и туда смотреть». Марафон 27.10, n1001 «подведи итог
ночи: кто к нам приходил, что мы слушали»: источника фактов смены не было (память о собеседнике и урезанное окно
диалога), и модель утверждала отрицательное — «никто, кроме тебя, не подходил, музыку мы не слушали». Теперь факты
смены ведёт код, записи пишут владельцы событий:

* приход (:data:`VISIT`) — голос из снимка сессии (``SessionChanged`` ``set_speaker``; имя — только уверенное,
  ``speaker_adapter.speaker_block``: гипотеза и спор голоса — без имени, A30) и встреча лицом (``meeting``). Тот же
  человек в пределах ``knowledge.SHIFT_VISIT_GAP_S`` — продолжение прихода (``until`` — когда видели последний раз).
  Человек без имени записан под кличкой профиля (ADR-0164 §4.1): другим робот рассказывает о нём по ней, самому ему —
  нет (:func:`_own_unnamed`). Назвался или кличка сменилась — прежние записи профиля (``refs``) переходят на новое
  имя; попросил забыть его — остаются без имени и клички (:func:`_forget_person`). Все голоса без имени и клички
  одного канала — одно «появление» (ключ ``?voice``), а не число людей;
* музыка (:data:`TRACK`) — снимок владельца плеера (``/voice/music/state``): название, источник, как кончилось — по
  правилу ``music_state.MusicStateMemory`` (``last_ended``: доиграл / остановлен / сменён), второго правила нет.
  Название и источник уточняет повторный снимок того же трека (имя мелодии сета приходит после старта);
* действия и выступления (:data:`ACTION`, :data:`PERFORM`) — исходы владельцев из журнала ходов
  (``TurnLog(on_outcome=...)``): тул, статус и исход по правилу ``respond`` (:func:`verdict`: провал — ``failed``,
  вопрос тула человеку — ``asks``; второго понятия «провала» здесь нет). Поздний итог после ``timeout`` и конец
  выступления обновляют запись на месте. Чтение (класс ``query``), обещание ``pending`` и тулы
  ``knowledge.SHIFT_SKIP_TOOLS`` не пишутся;
* тишина (:data:`SILENCE`) — кадр ``Silence`` сессии.

Журнал — в памяти процесса: кольцо ``SHIFT_LOG_MAX_EVENTS`` записей за ``SHIFT_LOG_WINDOW_S``. Новая сессия разговора
(«забудь всё», ``Session.reset``) его не чистит — это журнал смены, а не разговора. Рестарт процесса журнал обнуляет,
и раздел говорит об этом сам: ``covers_min`` — сколько минут журнал покрывает, фраза-итог — «за последние N мин».
Журнал — наблюдатель: его сбой пишется в лог и не роняет колбэк владельца, который его вызвал (:func:`_quiet`).

Раздел снимка ``shift_log`` (:meth:`ShiftLog.section`) идёт модели, когда человек спрашивает о смене
(:func:`shift_asked`): записи и фраза-итог ``summary``, которую строит код из записей (:func:`summary`, тексты —
``phrases/ru.yaml``). Пустой журнал — фраза кода «в журнале смены ничего не записано», а не догадка модели.
"""

from __future__ import annotations

import functools
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from typing import Any, Callable, Deque, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, TypeVar

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.about_only import about_only, nickname_of
from rob_box_dialog.music_state import UNNAMED_TRACK
from rob_box_dialog.respond import ActionResult, asks, failed, person_forgotten
from rob_box_dialog.session import SpeakerRef
from rob_box_dialog.speaker_adapter import speaker_block
from rob_box_dialog.turn_log import PERFORM_TOOL
from rob_box_dialog.words import has_form, has_word, without_forms

_LOG = logging.getLogger(__name__)

#: Раздел снимка хода (``knowledge.CONTEXT_SECTIONS``).
SECTION = "shift_log"
#: Виды записей журнала.
VISIT, TRACK, ACTION, PERFORM, SILENCE = "visit", "track", "action", "perform", "silence"
#: Каналы прихода.
VOICE, FACE = "voice", "face"
#: ``ShiftEvent.status`` записи без конца: трек ещё звучит, тишина ещё идёт.
ONGOING = "ongoing"
#: ``ShiftEvent.status`` конца тишины.
ENDED = "ended"
#: Исход действия (:func:`verdict`): выполнено, провал (``respond.failed``), вопрос тула человеку (``respond.asks``).
DONE, FAILED, ASKED = "done", "failed", "asked"
_QUERY = "query"

_Writer = TypeVar("_Writer", bound=Callable[..., None])


@dataclass(frozen=True)
class ShiftEvent:
    """Запись журнала. ``at`` — начало (приход, старт трека, исход действия), ``until`` — последнее обновление (видели
    последний раз, трек кончился); ``key`` — по нему владелец обновляет запись на месте."""

    kind: str
    at: float
    until: float
    key: str
    who: str = ""  # VISIT: имя (только уверенное); "" — без подтверждённого имени
    what: str = ""  # TRACK: название; ACTION: тул; PERFORM: вид выступления
    status: str = ""  # ACTION/PERFORM: статус исхода; TRACK/SILENCE: ONGOING или как кончилось
    detail: str = ""  # VISIT: каналы через запятую; TRACK: источник; ACTION: причина
    verdict: str = ""  # ACTION: исход по правилу ``respond`` (:func:`verdict`)
    nickname: str = ""  # VISIT: кличка человека без имени — рассказать о нём другим (``about_only``)
    refs: Tuple[str, ...] = ()  # VISIT: профили человека с именем или кличкой (:func:`_profile`)


def verdict(result: ActionResult) -> str:
    """Исход действия одним словом по правилам ``respond`` — одно понятие «провала» на весь диалог: вопрос тула
    («Удалить «X»?», ``respond.asks``) — :data:`ASKED`, а не провал; провал (``respond.failed``) —
    :data:`FAILED`; иначе статус как есть (``done``, ``cancelled``)."""
    if asks(result):
        return ASKED
    return FAILED if failed(result) else result.status


def shift_asked(text: str) -> bool:
    """Спрашивает ли человек о смене («подведи итог ночи», «кто ещё был», «что мы слушали»): основа
    ``knowledge.SHIFT_ASK_STEMS`` или пара целых слов ``SHIFT_ASK_PAIRS`` (вопросительное слово и глагол прошлого) в
    реплике без слов ``SHIFT_ASK_NOT``. Таблицы — одна, ``knowledge``."""
    plain, _ = without_forms(text or "", kn.SHIFT_ASK_NOT)
    if has_word(plain, kn.SHIFT_ASK_STEMS):
        return True
    return any(has_form(plain, ask) and has_form(plain, about) for ask, about in kn.SHIFT_ASK_PAIRS)


def _quiet(write: _Writer) -> _Writer:
    """Запись журнала не роняет колбэк владельца (сессия, плеер, журнал ходов, встреча лицом): сбой — в лог."""

    @functools.wraps(write)
    def guarded(self: "ShiftLog", *args: Any, **kwargs: Any) -> None:
        try:
            write(self, *args, **kwargs)
        except Exception:  # noqa: BLE001 — наблюдатель не ломает владельца события
            _LOG.exception("журнал смены: запись %s не удалась", write.__name__)

    return guarded  # type: ignore[return-value]


class ShiftLog:
    """Журнал смены одного процесса: пишут владельцы событий, читает раздел снимка хода."""

    def __init__(self, clock: Callable[[], float] = time.time, window_s: float = kn.SHIFT_LOG_WINDOW_S,
                 max_events: int = kn.SHIFT_LOG_MAX_EVENTS) -> None:
        self._clock = clock
        self._window_s = float(window_s)
        self._events: Deque[ShiftEvent] = deque(maxlen=int(max_events))
        self._lock = threading.RLock()  # пишут колбэки ROS (свои потоки) и ход (поток asyncio)
        self.started_at = float(clock())
        self._track: Optional[str] = None  # трек, который звучит по последнему снимку плеера
        self._ended: Any = None  # последний учтённый ``MusicStateMemory.last_ended``
        self._silenced = False  # кадр ``Silence`` в последнем снимке сессии
        self._silences = 0  # сколько раз включали тишину (ключ записи)

    # -- запись: владельцы событий ------------------------------------------------------------------------------

    @_quiet
    def observe(self, change: Any) -> None:
        """Подписчик сессии (``Session.subscribe``): голос собеседника — приход, кадр ``Silence`` — тишина."""
        snap = change.snapshot
        with self._lock:
            if change.change == "set_speaker" and snap.speaker is not None:
                heard = speaker_block(snap.speaker)
                self._seen(heard["name"], VOICE, nickname_of(heard), snap.speaker.person_ref or "")
            self._silence(snap.top("Silence") is not None)

    @_quiet
    def seen(self, name: Optional[str], via: str = VOICE, nickname: str = "", ref: str = "") -> None:
        """Человек замечен каналом ``via`` (голос, лицо): имя — только уверенное, ``None`` — без подтверждённого имени;
        тогда ``nickname`` — кличка его профиля, если есть. ``ref`` — id профиля в канале. Тот же человек после паузы
        меньше ``SHIFT_VISIT_GAP_S`` — продолжение прихода, иначе — новый приход."""
        self._seen(name, via, nickname, ref)

    @_quiet
    def music(self, snapshot: Any, ended: Any = None) -> None:
        """Снимок владельца плеера (``MusicPlayerState``) после ``MusicStateMemory.observe_state``: ``ended`` — её
        ``last_ended`` (как и когда замолчал прошлый трек). Новый звучащий ``track_id`` — запись трека; повторный
        снимок того же трека уточняет название и источник (имя мелодии сета владелец публикует после старта)."""
        with self._lock:
            at = float(getattr(snapshot, "ts", None) or self._clock())
            if ended is not None and ended is not self._ended:
                self._ended = ended
                self._close(TRACK, str(ended.track_id or ""), float(ended.at), str(ended.how))
            track = snapshot.track_id if snapshot.is_playing(at) else None
            info = getattr(snapshot, "dj_info", None) or {}
            if track and track != self._track:
                self._events.append(ShiftEvent(TRACK, at, at, track, what=_title(info), status=ONGOING,
                                               detail=_source(info)))
            elif track:
                self._refresh_track(track, info)
            self._track = track

    @_quiet
    def outcome(self, result: ActionResult) -> None:
        """Исход действия или выступления из журнала ходов (``TurnLog`` ``on_outcome``): ``result.turn_id`` — id вызова
        (``<ход>/<n>``) или выступления хода (``<ход>/perform``). Конец выступления и поздний итог после
        ``SHIFT_LATE_REPLACES`` того же тула обновляют запись на месте; прочий повтор id — другой вызов (итерации
        хода нумеруют вызовы заново), новая запись."""
        if result.cls == _QUERY or result.tool in kn.SHIFT_SKIP_TOOLS or result.status in kn.SHIFT_SKIP_STATUSES:
            return
        perform = result.tool == PERFORM_TOOL
        kind = PERFORM if perform else ACTION
        what = str((result.data or {}).get("kind") or "") if perform else result.tool
        with self._lock:
            _forget_person(self._events, result)
            now = self._clock()
            fresh = ShiftEvent(kind, now, now, result.turn_id, what=what, status=result.status,
                               detail=str(result.reason or ""), verdict="" if perform else verdict(result))
            slot = self._find(kind, result.turn_id)
            if slot is not None and _updates(self._events[slot], fresh):
                old = self._events[slot]
                self._events[slot] = replace(fresh, at=old.at, what=what or old.what)
            else:
                self._events.append(fresh)

    def _seen(self, name: Optional[str], via: str, nickname: str = "", ref: str = "") -> None:
        who = (name or "").strip()
        nickname = "" if who else (nickname or "").strip()
        refs = (_profile(via, ref),) if ref and (who or nickname) else ()
        with self._lock:
            now = self._clock()
            fresh = ShiftEvent(VISIT, now, now, _visit_key(who, nickname, via), who=who, detail=via,
                               nickname=nickname, refs=refs)
            self._rename(fresh)
            slot = self._find(VISIT, fresh.key)
            if slot is not None and now - self._events[slot].until <= kn.SHIFT_VISIT_GAP_S:
                old = self._events[slot]
                self._events[slot] = replace(old, until=now, detail=_with_channel(old.detail, via),
                                             refs=tuple(dict.fromkeys((*old.refs, *refs))))
            else:
                self._events.append(fresh)

    def _rename(self, fresh: ShiftEvent) -> None:
        """Прежние записи того же профиля под кличкой переходят на его нынешнее имя или новую кличку: иначе в журнале
        один человек — двое. Имя на кличку не меняется."""
        for slot, old in enumerate(tuple(self._events)):
            if old.nickname and old.key != fresh.key and set(old.refs) & set(fresh.refs):
                self._events[slot] = replace(old, key=fresh.key, who=fresh.who, nickname=fresh.nickname)

    def _refresh_track(self, track: str, info: Mapping[str, Any]) -> None:
        """Повторный снимок звучащего трека: имя (``name``) заменяет общий заголовок деки, пустой источник
        заполняется; снимок без имени уже записанное имя не стирает."""
        slot = self._find(TRACK, track)
        if slot is None:
            return
        old = self._events[slot]
        name = str(info.get("name") or "")
        what = name or (_title(info) if old.what == UNNAMED_TRACK else old.what)
        detail = old.detail or _source(info)
        if (what, detail) != (old.what, old.detail):
            self._events[slot] = replace(old, what=what, detail=detail)

    def _silence(self, on: bool) -> None:
        """Кадр ``Silence`` появился — запись тишины; снят (сам, словом, по TTL) — её конец."""
        if on == self._silenced:
            return
        self._silenced = on
        now = self._clock()
        if on:
            self._silences += 1
            self._events.append(ShiftEvent(SILENCE, now, now, _silence_key(self._silences), status=ONGOING))
        else:
            self._close(SILENCE, _silence_key(self._silences), now, ENDED)

    def _find(self, kind: str, key: str) -> Optional[int]:
        """Индекс последней записи вида ``kind`` с ключом ``key``; выпала из кольца или не было — ``None``."""
        for i in range(len(self._events) - 1, -1, -1):
            if self._events[i].kind == kind and self._events[i].key == key:
                return i
        return None

    def _close(self, kind: str, key: str, until: float, status: str) -> None:
        slot = self._find(kind, key)
        if slot is not None:
            self._events[slot] = replace(self._events[slot], until=until, status=status)

    # -- чтение ---------------------------------------------------------------------------------------------------

    def events(self, now: Optional[float] = None) -> List[ShiftEvent]:
        """Записи окна ``SHIFT_LOG_WINDOW_S`` (по последнему обновлению) в порядке появления."""
        now = self._clock() if now is None else float(now)
        with self._lock:
            return [e for e in self._events if now - e.until <= self._window_s]

    def view(self, now: Optional[float] = None, speaker: Optional[SpeakerRef] = None) -> Dict[str, Any]:
        """Раздел ``shift_log``: фраза-итог кода (:func:`summary`), сколько минут журнал покрывает, записи по видам
        (новые, не больше ``SHIFT_SECTION_MAX_ITEMS`` каждого); вид без записей пропущен. ``speaker`` — кому робот
        отвечает: его самого кличкой не зовут (:func:`_own_unnamed`)."""
        now = self._clock() if now is None else float(now)
        events = _own_unnamed(self.events(now), speaker)
        covers = min(max(0.0, now - self.started_at), self._window_s)
        data: Dict[str, Any] = {"summary": summary(events, covers), "covers_min": _minutes(covers)}
        for name in kn.SHIFT_PART_PHRASES:
            value = _VIEW[name](events, now)
            if value:
                data[name] = value
        return data

    def section(self, text: str, now: Optional[float] = None,
                speaker: Optional[SpeakerRef] = None) -> Dict[str, Any]:
        """Разделы снимка хода: ``{shift_log: ...}``, когда человек (``speaker``) спрашивает о смене
        (:func:`shift_asked`), иначе пусто — журнал не занимает бюджет снимка в каждом ходе."""
        return {SECTION: self.view(now, speaker)} if shift_asked(text) else {}


def summary(events: Sequence[ShiftEvent], covers_s: float) -> str:
    """Фраза-итог из записей журнала (не из памяти диалога): части ``knowledge.SHIFT_PART_PHRASES`` по видам, где есть
    записи. Записей нет — честное «в журнале смены за последние N мин ничего не записано»."""
    span = span_words(covers_s)
    parts = []
    for name, key in kn.SHIFT_PART_PHRASES.items():
        slots = _SLOTS[name](events)
        if slots:
            parts.append(phrases.text(key, **slots))
    if not parts:
        return phrases.text(kn.SHIFT_EMPTY_PHRASE, span=span)
    return phrases.text(kn.SHIFT_SUMMARY_PHRASE, span=span, events="; ".join(parts))


def span_words(seconds: float) -> str:
    """Длительность словами для фразы: «25 мин», «3 ч», «3 ч 20 мин» (не меньше минуты)."""
    hours, minutes = divmod(max(1, _minutes(seconds)), 60)
    if not hours:
        return f"{minutes} мин"
    return f"{hours} ч {minutes} мин" if minutes else f"{hours} ч"


# -- части раздела: записи окна → данные ---------------------------------------------------------------------------

def _people(events: Sequence[ShiftEvent], now: float) -> List[Dict[str, Any]]:
    """Узнанные люди: имя, сколько приходов, когда впервые и в последний раз (минут назад), каналы."""
    return [{"name": rows[0].who, **_visits(rows, now)} for rows in _latest(events) if rows[0].who]


def _nicknamed(events: Sequence[ShiftEvent], now: float) -> List[Dict[str, Any]]:
    """Люди без имени: то же, что :func:`_people`, а вместо имени — кличка под ``about_only``; у самого собеседника —
    ``who: knowledge.SHIFT_SELF_LABEL``."""
    return [{**_nickname_row(rows[0].nickname), **_visits(rows, now)} for rows in _latest(events) if rows[0].nickname]


def _nickname_row(nickname: str) -> Dict[str, Any]:
    return {"who": nickname} if nickname == kn.SHIFT_SELF_LABEL else about_only(nickname)


def _latest(events: Sequence[ShiftEvent]) -> List[List[ShiftEvent]]:
    """Приходы по людям (ключ записи): кого видели последним — первым, с именем и с кличкой вместе не больше
    ``SHIFT_SECTION_MAX_ITEMS``."""
    return _by_person(e for e in events if e.who or e.nickname)[:kn.SHIFT_SECTION_MAX_ITEMS]


def _by_person(visits: Iterable[ShiftEvent]) -> List[List[ShiftEvent]]:
    people: Dict[str, List[ShiftEvent]] = {}
    for e in visits:
        people.setdefault(e.key, []).append(e)
    return sorted(people.values(), key=lambda rows: max(e.until for e in rows), reverse=True)


def _visits(rows: Sequence[ShiftEvent], now: float) -> Dict[str, Any]:
    """Приходы одного человека. Запись ближе ``SHIFT_VISIT_GAP_S`` к прошлой — тот же приход: назвался посреди
    разговора — под одним ключом две записи, под кличкой и под именем."""
    count, last = 1, rows[0].until
    for e in rows[1:]:
        count += e.at - last > kn.SHIFT_VISIT_GAP_S
        last = max(last, e.until)
    channels = {channel for e in rows for channel in e.detail.split(",")}
    return {"visits": count, "first_min_ago": _minutes(now - rows[0].at), "last_min_ago": _minutes(now - last),
            "via": ",".join(sorted(channels))}


def _own_unnamed(events: Sequence[ShiftEvent], speaker: Optional[SpeakerRef]) -> List[ShiftEvent]:
    """Записи о самом собеседнике, чьего имени нет (его профиль голоса среди ``refs``), — с пометкой
    ``knowledge.SHIFT_SELF_LABEL`` вместо клички: в лицо её не говорят (ADR-0164 §4.1)."""
    profile = _profile(VOICE, speaker.person_ref or "") if speaker is not None else ""
    own = {e.key for e in events if e.nickname and profile in e.refs}
    return [replace(e, nickname=kn.SHIFT_SELF_LABEL) if e.key in own else e for e in events]


def _unnamed(events: Sequence[ShiftEvent], _now: float) -> Dict[str, int]:
    """Появления голоса/лица без подтверждённого имени и без клички по каналу (``{"voice": 3, "face": 1}``) — не число
    людей."""
    counts: Dict[str, int] = {}
    for e in filter(_nobody, events):
        counts[e.detail] = counts.get(e.detail, 0) + 1
    return counts


def _nobody(e: ShiftEvent) -> bool:
    return e.kind == VISIT and not (e.who or e.nickname)


def _music(events: Sequence[ShiftEvent], now: float) -> List[Dict[str, Any]]:
    """Треки: название, источник, минут назад начался, сколько звучал и как кончился (``ongoing`` — звучит)."""
    rows = []
    for e in [e for e in events if e.kind == TRACK][-kn.SHIFT_SECTION_MAX_ITEMS:]:
        row: Dict[str, Any] = {"track": e.what, "min_ago": _minutes(now - e.at), "ended": e.status}
        if e.detail:
            row["source"] = e.detail
        if e.status != ONGOING:
            row["played_min"] = _minutes(e.until - e.at)
        rows.append(row)
    return rows


def _performances(events: Sequence[ShiftEvent], now: float) -> List[Dict[str, Any]]:
    """Выступления: вид, исход (``started`` — ещё идёт), минут назад."""
    performs = [e for e in events if e.kind == PERFORM][-kn.SHIFT_SECTION_MAX_ITEMS:]
    return [{"kind": e.what, "status": e.status, "min_ago": _minutes(now - e.at)} for e in performs]


def _actions(events: Sequence[ShiftEvent], _now: float) -> Dict[str, Dict[str, int]]:
    """Исходы действий по тулам (:func:`verdict`): ``{"request_music": {"done": 3, "failed": 1}}`` — тулы с самым
    свежим исходом, не больше ``SHIFT_SECTION_MAX_ITEMS``; фраза-итог считает все."""
    counts: Dict[str, Dict[str, int]] = {}
    for e in reversed([e for e in events if e.kind == ACTION]):
        if e.what not in counts and len(counts) >= kn.SHIFT_SECTION_MAX_ITEMS:
            continue
        by_verdict = counts.setdefault(e.what, {})
        by_verdict[e.verdict] = by_verdict.get(e.verdict, 0) + 1
    return {tool: counts[tool] for tool in reversed(list(counts))}


def _silence_view(events: Sequence[ShiftEvent], now: float) -> Dict[str, Any]:
    """Тишина одной строкой: сколько раз просили, сколько минут всего (идущая — до сейчас), последний раз минут назад;
    ``ongoing`` — тишина идёт сейчас."""
    rows = [e for e in events if e.kind == SILENCE]
    if not rows:
        return {}
    total = sum((now if e.status == ONGOING else e.until) - e.at for e in rows)
    out: Dict[str, Any] = {"times": len(rows), "total_min": _minutes(total),
                           "last_min_ago": _minutes(now - rows[-1].at)}
    if rows[-1].status == ONGOING:
        out["ongoing"] = True
    return out


_VIEW: Mapping[str, Callable[[Sequence[ShiftEvent], float], Any]] = {
    "people": _people, "nicknamed": _nicknamed, "unnamed": _unnamed, "music": _music, "performances": _performances,
    "actions": _actions, "silence": _silence_view,
}


# -- части фразы-итога: записи окна → слоты фразы ------------------------------------------------------------------

def _people_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    names = list(dict.fromkeys(e.who for e in events if e.kind == VISIT and e.who))
    return {"names": ", ".join(names)} if names else None


def _nicknamed_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    """Клички тех, кого видели последними, и сколько людей ещё: имён за смену единицы, а кличек в людном месте —
    десятки."""
    nicknames = [rows[0].nickname for rows in _by_person(e for e in events if e.nickname)]
    names, more = ", ".join(nicknames[:kn.SHIFT_SECTION_MAX_ITEMS]), len(nicknames) - kn.SHIFT_SECTION_MAX_ITEMS
    if more > 0:
        names = phrases.text(kn.SHIFT_NICKNAMED_MORE_PHRASE, names=names, count=more)
    return {"names": names} if names else None


def _unnamed_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    count = sum(1 for _ in filter(_nobody, events))
    return {"count": count} if count else None


def _music_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    tracks = [e for e in events if e.kind == TRACK]
    return {"count": len(tracks), "last": tracks[-1].what} if tracks else None


def _performance_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    kinds = list(dict.fromkeys(e.what for e in events if e.kind == PERFORM and e.what))
    return {"kinds": ", ".join(kinds)} if kinds else None


def _action_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    """Каждый записанный исход — в своей части: выполнено, не вышло, спросил подтверждения (``SHIFT_ACTION_PHRASES``),
    прочие статусы словами окна (``WINDOW_ACTION_STATUS``: «отменено»)."""
    counts: Dict[str, int] = {name: 0 for name in kn.SHIFT_ACTION_PHRASES}
    for e in events:
        if e.kind == ACTION:
            counts[e.verdict] = counts.get(e.verdict, 0) + 1
    parts = [_action_part(name, n) for name, n in counts.items() if n]
    return {"counts": ", ".join(parts)} if parts else None


def _action_part(name: str, count: int) -> str:
    key = kn.SHIFT_ACTION_PHRASES.get(name)
    if key is not None:
        return phrases.text(key, count=count)
    return phrases.text(kn.SHIFT_ACTION_OTHER_PHRASE, status=kn.WINDOW_ACTION_STATUS.get(name, name), count=count)


def _silence_slots(events: Sequence[ShiftEvent]) -> Optional[Dict[str, Any]]:
    count = sum(1 for e in events if e.kind == SILENCE)
    return {"count": count} if count else None


_SLOTS: Mapping[str, Callable[[Sequence[ShiftEvent]], Optional[Dict[str, Any]]]] = {
    "people": _people_slots, "nicknamed": _nicknamed_slots, "unnamed": _unnamed_slots, "music": _music_slots,
    "performances": _performance_slots, "actions": _action_slots, "silence": _silence_slots,
}


def _updates(old: ShiftEvent, fresh: ShiftEvent) -> bool:
    """Исход ``fresh`` с тем же id обновляет запись ``old``, а не новый вызов: конец выступления; поздний итог того же
    тула после ``SHIFT_LATE_REPLACES``. Иначе id повторился в другой итерации хода — это другой вызов."""
    if fresh.kind == PERFORM:
        return True
    return old.what == fresh.what and old.status in kn.SHIFT_LATE_REPLACES


def _forget_person(events: Deque[ShiftEvent], result: ActionResult) -> None:
    """«Забудь меня» исполнено (rob_box_project ADR-0123 §11): приходы стёртого голоса остаются в журнале, но уже
    ничьими — на «кто приходил?» робот забытого не назовёт. Другой исход журнал приходов не трогает."""
    if not person_forgotten(result):
        return
    own = _profile(VOICE, str(result.data.get(kn.PERSON_ARG) or ""))
    gone = {e.key for e in events if own in e.refs}
    for slot, old in enumerate(tuple(events)):
        if old.key in gone:
            events[slot] = replace(old, key=_visit_key("", "", VOICE), who="", nickname="", refs=())


def _visit_key(who: str, nickname: str, via: str) -> str:
    """Ключ прихода: имя, у безымянного — кличка (общая у лица и голоса одного человека), нет и её — канал."""
    return who.lower() or (f"~{nickname.lower()}" if nickname else f"?{via}")


def _profile(via: str, ref: str) -> str:
    """Профиль человека в канале: id голоса и id лица — разные нумерации."""
    return f"{via}:{ref}"


def _with_channel(channels: str, via: str) -> str:
    have = [c for c in channels.split(",") if c]
    return ",".join(have if via in have else have + [via])


def _title(info: Mapping[str, Any]) -> str:
    """Название трека из снимка плеера: имя трека, иначе заголовок деки, иначе «без названия»."""
    return str(info.get("name") or info.get("title") or "") or UNNAMED_TRACK


def _source(info: Mapping[str, Any]) -> str:
    """Источник трека из снимка плеера (синтез, генерация, библиотека, кэш) или движок."""
    return str(info.get("source") or info.get("engine") or "")


def _silence_key(n: int) -> str:
    return f"silence/{n}"


def _minutes(seconds: float) -> int:
    return max(0, int(round(float(seconds) / 60.0)))


__all__ = ["ACTION", "ASKED", "DONE", "ENDED", "FACE", "FAILED", "ONGOING", "PERFORM", "SECTION", "SILENCE",
           "ShiftEvent", "ShiftLog", "TRACK", "VISIT", "VOICE", "shift_asked", "span_words", "summary", "verdict"]
