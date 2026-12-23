"""Правка ИГРАЮЩЕГО трека (#4029, ADR-0148: решает код, LLM говорит) — чистые функции, без ROS и Renardo.

Живой робот 27.10 (кейс Шифу): посреди рэпа под бит «сделай бит потяжелее, более металлический» шло в
``request_music(intent=track)`` → платная генерация, мост ``synth:breaks``, рэп без тактов и «Включаю музыку.»
посреди выступления; марафон 27.10: «ускорь», «добавь баса», «помрачнее, как в киберпанке» — новый трек 60 BPM или
ничего. Правка играющего — отдельный узкий путь, а не заказ нового:

* :func:`edits_in` — виды правки в словах человека (единственная таблица ``knowledge.TRACK_EDITS``): сначала ходы со
  слоями («убери бас», «оставь одни барабаны», ``layer_words``), в остальных словах — по частям реплики, с
  отрицанием, предметом-басом и встречными видами одной оси;
* :func:`music_edits` — те из них, что про ИГРАЮЩУЮ музыку (``knowledge.EDIT_TOPIC``, ревью PR #4116): часть реплики
  называет играющее («бит», «трек», «темп», «бас», «атмосфера») или вся реплика — правка («Робот, ускорь»); вопрос —
  не правка. «Иди быстрее к двери», «сделай лицо мрачнее», «продолжай рассказывать» — не правка музыки;
* :func:`edit_route` — путь хода «правка играющего» для формы команды диалога v2: музыка играет, в реплике правка
  играющего (:func:`music_edits`), а не заказ другой музыки (``knowledge.EDIT_NEW_ORDER_WORDS``);
* :func:`plan_edit` — что правка сделает с тем, что играет (:class:`EditTarget`): слои (``layers``), темп, семья
  тембров, бас; под диджей-сетом — смена настроения сета стилем (``knowledge.SET_VIBES``, #4173) — или честный отказ
  (готовая запись, пьеса, сет без такой правки, темп под выступлением: ``knowledge.EDIT_REFUSALS``);
* :func:`with_entry`, :func:`edit_text` — фраза исхода из исхода, а не из слов модели.

Исполняет решение ``rob_box_mcp_tools.engine.track_edit`` (пересборка своего синт-трека и замена на такте).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import knowledge as kn
from .layer_words import read_layers
from .layers import (
    LayerCut,
    LayerPlan,
    enters_in,
    enters_phrase,
    is_layer_move,
    layer_phrases,
    layer_roles,
    missing_phrase,
    plan_layers,
)
from .model import Track
from .source import _clauses, _phrase, _words

#: Голова id пути хода «правка играющего»: ``edit:<вид>+<вид>`` (``edit:heavier+more_bass``).
EDIT_ROUTE = "edit"
#: Виды играющего (:attr:`EditTarget.kind`): свой синт-трек правится на ходу, остальное — честный отказ.
SYNTH, FILE, PIECE, SET, OTHER, NONE = "synth", "file", "piece", "set", "other", "none"
#: Слово, которое прочитал ход со слоем: таблице правок его не видно, а музыку оно называет.
_TAKEN = "·"
#: Баса в треке не слышно: «добавь баса» — вернуть его, «убавь бас» — он и так молчит.
_SILENT_BASS: Mapping[str, str] = {"more_bass": "bass_back", "less_bass": "no_bass"}


@dataclass(frozen=True)
class EditTarget:
    """Что играет. ``kind`` — :data:`SYNTH` (свой синт-трек, его можно пересобрать), :data:`FILE` (готовая запись: кэш
    или генерация), :data:`PIECE` (пьеса или мелодия по нотам), :data:`SET` (диджей-сет), :data:`OTHER`, :data:`NONE`
    (тишина); ``bpm`` — темп, ``style`` — стиль (``knowledge.STYLES``), ``timbre`` — семья тембров, ``bass_db`` —
    сдвиг баса прошлыми правками, ``backing`` — бит идущего выступления, ``roles`` — роли трека, ``cut`` — что со
    слоями уже сделано."""

    kind: str
    bpm: float = 0.0
    style: str = kn.DEFAULT_STYLE
    timbre: str = ""
    bass_db: float = 0.0
    backing: bool = False
    roles: Tuple[str, ...] = tuple(kn.ROLES)
    cut: LayerCut = LayerCut()


@dataclass(frozen=True)
class EditPlan:
    """Решение правки: параметры трека после неё и исход по видам. ``applied`` — виды, что меняют звук; ``limited`` —
    упёрлись в предел (звук тот же); ``kept`` — «продолжай»: играет дальше как есть; ``refused`` — ключ
    ``knowledge.EDIT_REFUSALS``: что не сделано и почему; ``restyle`` — стиль, в котором продолжится идущий диджей-сет
    (``knowledge.SET_VIBES``, #4173): правка сета — не пересборка трека, а смена его настроения; ``on_set`` — правка
    под сетом (фразы исхода — из ``SET_VIBES``); ``cut`` — слои после правки, ``missing`` — ходы со слоями, которых в
    треке нет; ``enters`` — через сколько тактов вернувшийся слой зазвучит (``layers.enters_in``)."""

    kinds: Tuple[str, ...]
    bpm: float = 0.0
    timbre: str = ""
    bass_db: float = 0.0
    applied: Tuple[str, ...] = ()
    limited: Tuple[str, ...] = ()
    kept: Tuple[str, ...] = ()
    refused: str = ""
    restyle: str = ""
    on_set: bool = False
    cut: LayerCut = LayerCut()
    missing: Tuple[str, ...] = ()
    enters: Optional[int] = 0

    @property
    def changes_sound(self) -> bool:
        """Правка меняет звучащее (пересобрать трек и заменить на такте)."""
        return bool(self.applied) and not self.on_set

    @property
    def varies(self) -> bool:
        """«Развивай»: с правкой приходит следующая вариация темы (``TrackEdit.vary``)."""
        return any(kn.TRACK_EDITS[kind].vary for kind in self.applied)

    def limit_all(self) -> "EditPlan":
        """Пересобранный трек звучит так же, как играющий (бас уже на потолке ``amp``): всё сделанное — предел."""
        return replace(self, applied=(), limited=self.limited + self.applied)


@dataclass(frozen=True)
class _Reply:
    """Реплика для чтения правок: ``clauses`` — её части (те же, что у вилки пения, ``source._clauses``), место первого
    слова и слова, вместо прочитанных ходами со слоями — :data:`_TAKEN`; ``layers`` — эти ходы, место и вид."""

    clauses: Tuple[Tuple[int, Tuple[str, ...]], ...]
    layers: Tuple[Tuple[int, str], ...]


def _reply(text: str) -> _Reply:
    phrase = _phrase(text)
    heard = read_layers(phrase.tokens)
    clauses = tuple(
        (start, tuple(_TAKEN if start + k in heard.taken else word for k, word in enumerate(words)))
        for start, words in _clauses(phrase)
    )
    return _Reply(clauses, heard.kinds)


def _in_order(found: Iterable[Tuple[int, str]]) -> Tuple[str, ...]:
    """Виды правки по местам в речи, без повторов."""
    return tuple(dict.fromkeys(kind for _at, kind in sorted(found)))


def _matches(words: Sequence[str]) -> List[Tuple[int, int, str]]:
    """Все записи ``TRACK_EDITS`` в речи: ``(первое слово, слово после записи, вид)``."""
    found: List[Tuple[int, int, str]] = []
    for kind, edit in kn.TRACK_EDITS.items():
        for entry in edit.words:
            parts = entry.split()
            for i in range(len(words) - len(parts) + 1):
                hit = words[i].startswith(parts[0]) if len(parts) == 1 else list(words[i : i + len(parts)]) == parts
                if hit:
                    found.append((i, i + len(parts), kind))
    return found


def _opposed(kind: str, kinds: Sequence[str]) -> bool:
    """В части реплики есть другой вид той же оси (``knowledge.EDIT_OPPOSED_GROUPS``): «быстрее или медленнее»."""
    group = kn.TRACK_EDITS[kind].group
    return group in kn.EDIT_OPPOSED_GROUPS and any(k != kind and kn.TRACK_EDITS[k].group == group for k in kinds)


def _negated(clause: Sequence[str], first: int) -> bool:
    """Отрицание (``knowledge.EDIT_NEGATIONS``) раньше слова правки в части реплики. «Не» перед повелительным
    совершенного вида (``knowledge.EDIT_NEGATION_SLIP_VERBS``: «не добавь баса») — оговорка STT, а не запрет."""
    return any(
        word in kn.EDIT_NEGATIONS and clause[at + 1] not in kn.EDIT_NEGATION_SLIP_VERBS
        for at, word in enumerate(clause[:first])
    )


def _clause_edits(clause: Sequence[str]) -> List[Tuple[int, str]]:
    """Виды правки одной части реплики и их места в ней. Запись длиннее побеждает перекрытую («слишком много» —
    не «много»); отрицание раньше в части («не быстрее», «не надо больше баса», :func:`_negated`) снимает правку;
    правке с предметом (``TrackEdit.about``: бас) нужен предмет в этой части; встречные виды одной оси — не правка
    (:func:`_opposed`)."""
    taken: set = set()
    picked: List[Tuple[int, str]] = []
    for first, end, kind in sorted(_matches(clause), key=lambda m: (m[0] - m[1], m[0])):
        span = set(range(first, end))
        if taken & span:
            continue
        taken |= span
        about = kn.TRACK_EDITS[kind].about
        negated = _negated(clause, first)
        if not negated and (not about or set(clause) & set(about)):
            picked.append((first, kind))
    kinds = [kind for _first, kind in picked]
    return sorted((first, kind) for first, kind in picked if not _opposed(kind, kinds))


def edits_in(text: str) -> Tuple[str, ...]:
    """Виды правки играющего в словах человека — ходы со слоями и таблица правок по частям реплики
    (:func:`_clause_edits`), по порядку в речи, без повторов. Про что правка — не решает: это :func:`music_edits`."""
    reply = _reply(text)
    table = [(start + first, kind) for start, clause in reply.clauses for first, kind in _clause_edits(clause)]
    return _in_order([*reply.layers, *table])


def _names_music(clause: Sequence[str]) -> bool:
    """Часть реплики называет играющую музыку (``knowledge.EDIT_TOPIC``): «бит», «трек», «темп», «бас», «атмосфера» —
    или в ней ход со слоем."""
    topic = kn.EDIT_TOPIC
    return any(word == _TAKEN or word in topic.forms or word.startswith(topic.stems) for word in clause)


def _leads_with(clause: Sequence[str]) -> Tuple[str, ...]:
    """Виды правки, чьё повелительное (``TrackEdit.lead``) начинает часть реплики после обращения и служебных слов:
    «ускорь там, а то мы тут засыпаем» — просьба править темп играющего, что бы ни шло дальше (n506 28.10)."""
    topic = kn.EDIT_TOPIC
    skip = set(topic.address) | set(topic.fillers) | set(topic.lead_skip)
    lead = next((w for w in clause if w not in skip), "")
    return tuple(kind for kind, edit in kn.TRACK_EDITS.items() if lead in edit.lead)


def _play_verbs(clause: Sequence[str]) -> List[int]:
    """Позиции глаголов «включить музыку» (``knowledge.EDIT_PLAY_VERBS``) в части реплики."""
    return [i for i, word in enumerate(clause) if word in kn.EDIT_PLAY_VERBS]


def _leans(clause: Sequence[str], at: int) -> bool:
    """Глагол на позиции ``at`` стоит вплотную к слову правки: до него или после, между ними - только обращение,
    служебные слова (``knowledge.EDIT_TOPIC``) и предмет этой правки: «помягче поставь», «поставь потяжелее», «Робот,
    включи ка побыстрее», «включи бас погромче»; «поставь джаз помягче» - между ними «джаз», это заказ джаза."""
    for first, end, kind in _matches(clause):
        spare = {*kn.EDIT_TOPIC.address, *kn.EDIT_TOPIC.fillers, *kn.TRACK_EDITS[kind].about}
        if end <= at:  # слово правки раньше глагола
            gap = clause[end:at]
        elif first > at:  # позже
            gap = clause[at + 1 : first]
        else:
            continue
        if all(word in spare for word in gap):
            return True
    return False


def _plays_edit(clause: Sequence[str]) -> bool:
    """Часть реплики просит править играющее глаголом «включить»: хоть один такой глагол стоит вплотную к слову правки
    (:func:`_leans`, #4173: «помягче поставь, спокойно» под сетом). Глагол называет играющую музыку, как слово «трек»."""
    return any(_leans(clause, at) for at in _play_verbs(clause))


def _only_edits(clauses: Sequence[Sequence[str]]) -> bool:
    """Вся реплика — правка: кроме записей ``TRACK_EDITS`` с их предметом и ходов со слоями только обращение и
    служебные слова («Робот, давай побыстрее»). «Иди быстрее», «расскажи сказку побыстрее» — нет: там есть своё
    дело."""
    spare = {_TAKEN, *kn.EDIT_TOPIC.address, *kn.EDIT_TOPIC.fillers}
    for clause in clauses:
        hits = _matches(clause)
        covered = {i for first, end, _kind in hits for i in range(first, end)}
        about = {word for _first, _end, kind in hits for word in kn.TRACK_EDITS[kind].about}
        if any(i not in covered and word not in spare | about for i, word in enumerate(clause)):
            return False
    return True


def asks(text: str) -> bool:
    """Реплика — вопрос, а не просьба («Это тот же трек?», «Робот, а как развивается ситуация»): первое слово после
    обращения — вопросительное, или в ней частица «ли» (``knowledge.EDIT_TOPIC``). Знак «?» один не решает: «можешь
    сделать бит потяжелее?» — просьба."""
    topic = kn.EDIT_TOPIC
    words = _words(text)
    lead = next((w for w in words if w not in topic.address and w not in topic.lead_skip), "")
    return lead in topic.question_leads or bool(set(words) & set(topic.question_particles))


def music_edits(text: str) -> Tuple[str, ...]:
    """Виды правки ИГРАЮЩЕЙ музыки в реплике (ревью PR #4116): ход со слоем; правка, чья часть реплики называет
    играющее (:func:`_names_music`); правка в реплике из одних правок (:func:`_only_edits`) — ``TrackEdit.bare``
    («Робот, ускорь») или любая, если музыку назвала другая часть («верни бас, помягче»); повелительное темпа первым в
    части реплики (:func:`_leads_with`: «ускорь там, а то засыпаем»). Вопрос — не правка. «Иди быстрее к двери»,
    «сделай лицо мрачнее», «продолжай рассказывать», «в комнате стало теплее» — пусто: слова правки там не про
    музыку."""
    if asks(text):
        return ()
    reply = _reply(text)
    clauses = [clause for _start, clause in reply.clauses]
    only = _only_edits(clauses)
    named = any(_names_music(clause) for clause in clauses)
    table = [
        (start + first, kind)
        for start, clause in reply.clauses
        for first, kind in _clause_edits(clause)
        if _names_music(clause) or _plays_edit(clause) or (only and (named or kn.TRACK_EDITS[kind].bare))
        or kind in _leads_with(clause)
    ]
    return _in_order([*reply.layers, *table])


def new_order(text: str) -> bool:
    """Реплика заказывает другую музыку («поставь что-нибудь помрачнее», «включи другую», «поставь джаз»): слово правки
    там - каким быть новому треку, а не правка играющего. Заказ - слово «другая/новая/что-нибудь»
    (``knowledge.EDIT_NEW_ORDER_OBJECTS``) или глагол «включить» (``knowledge.EDIT_PLAY_VERBS``) не вплотную к слову
    правки: «помягче поставь» (#4173) - правка, «поставь джаз помягче» - заказ. «Включи барабаны» - ход со слоем."""
    if set(_words(text)) & set(kn.EDIT_NEW_ORDER_OBJECTS):
        return True
    return any(not _leans(clause, at) for _start, clause in _reply(text).clauses for at in _play_verbs(clause))


def edit_route(text: str, playing: bool) -> str:
    """Путь хода «правка играющего» (``edit:<вид>+…``) или «»: музыка играет, реплика правит именно её
    (:func:`music_edits`), и это не заказ другой музыки. Решает код по снимку плеера и словам, а не модель (форма
    команды закрывает заказ нового и требует ``edit_music``)."""
    if not playing or new_order(text):
        return ""
    kinds = music_edits(text)
    return f"{EDIT_ROUTE}:{'+'.join(kinds)}" if kinds else ""


def route_edits(route: str) -> Tuple[str, ...]:
    """Виды правки из id пути (:func:`edit_route`); не путь правки — пусто."""
    head, _, tail = (route or "").partition(":")
    if head != EDIT_ROUTE:
        return ()
    return tuple(k for k in tail.split("+") if k in kn.TRACK_EDITS)


def next_family(style: str, current: str) -> str:
    """Следующая семья тембров стиля по кругу (``Style.timbres``): «смени тембр» без названной семьи."""
    families = tuple(kn.STYLES.get(style, kn.STYLES[kn.DEFAULT_STYLE]).timbres)
    at = families.index(current) if current in families else -1
    return families[(at + 1) % len(families)]


def _tempo(bpm: float, step: float) -> float:
    low, high = kn.BPM_RANGE
    return float(min(high, max(low, round(bpm * step))))


def _bass(db: float, step: float) -> float:
    low, high = kn.EDIT_BASS_DB_RANGE
    return min(high, max(low, db + step))


def _step(edit: kn.TrackEdit, style: str, sound: Tuple[float, str, float]) -> Tuple[float, str, float]:
    """Звук ``(темп, семья тембров, сдвиг баса)`` после одной правки — в пределах темпа и баса."""
    bpm, timbre, bass_db = sound
    if edit.tempo != 1.0:
        bpm = _tempo(bpm, edit.tempo)
    if edit.timbre:
        timbre = next_family(style, timbre) if edit.timbre == kn.EDIT_NEXT_TIMBRE else edit.timbre
    if edit.bass_db:
        bass_db = _bass(bass_db, edit.bass_db)
    return bpm, timbre, bass_db


def _plan_layers(kinds: Tuple[str, ...], target: EditTarget) -> Tuple[Tuple[str, ...], LayerPlan]:
    """Ходы со слоями и виды правки после них: где баса не слышно, «добавь баса» — тоже ход со слоем
    (:data:`_SILENT_BASS`)."""
    plan = plan_layers(kinds, target.roles, target.cut)
    if "bass" in plan.cut.audible(target.roles) or not set(kinds) & set(_SILENT_BASS):
        return kinds, plan
    kinds = tuple(dict.fromkeys(_SILENT_BASS.get(kind, kind) for kind in kinds))
    return kinds, plan_layers(kinds, target.roles, target.cut)


def _table_edits(
    kinds: Iterable[str], target: EditTarget, outcome: Mapping[str, List[str]]
) -> Tuple[float, str, float]:
    """Виды правки без ходов со слоями — по исходам ``outcome``; возвращает звук после них. Темп бита выступления не
    меняется (``backing_tempo``), и тема под голосом остаётся той же."""
    sound = (target.bpm, target.timbre, target.bass_db)
    for kind in kinds:
        edit = kn.TRACK_EDITS[kind]
        if edit.group == "develop":
            outcome["applied" if edit.vary and not target.backing else "kept"].append(kind)
        elif edit.tempo != 1.0 and target.backing:
            outcome["refused"].append("backing_tempo")
        else:
            after = _step(edit, target.style, sound)
            outcome["applied" if after != sound else "limited"].append(kind)
            sound = after
    return sound


def plan_edit(kinds: Sequence[str], target: EditTarget) -> EditPlan:
    """Что правка ``kinds`` сделает с играющим ``target``. Не свой синт-трек (готовая запись, пьеса, сет) или тишина —
    честный отказ (``refused``), звук не трогаем; видов нет — «не понял, что поменять». Темп бита выступления не
    меняется: сетка куплетов стоит на тактах этого темпа (``backing_tempo``); остальные виды правки — делаются. Ход со
    слоем, после которого осталась бы тишина, не делается (``last_layer``)."""
    kinds = tuple(k for k in dict.fromkeys(kinds) if k in kn.TRACK_EDITS)
    if target.kind == SET:
        return _plan_set(kinds, target)
    if target.kind != SYNTH:
        return EditPlan(kinds, refused=target.kind if target.kind in kn.EDIT_REFUSALS else OTHER)
    if not kinds:
        return EditPlan(kinds, target.bpm, target.timbre, target.bass_db, refused="unknown")
    kinds, layers = _plan_layers(kinds, target)
    outcome: Dict[str, List[str]] = {
        "applied": list(layers.applied),
        "limited": list(layers.limited),
        "kept": [],
        "refused": ["last_layer"] if layers.silent else [],
    }
    sound = _table_edits((kind for kind in kinds if not is_layer_move(kind)), target, outcome)
    return EditPlan(
        kinds,
        *sound,
        tuple(outcome["applied"]),
        tuple(outcome["limited"]),
        tuple(outcome["kept"]),
        next(iter(outcome["refused"]), ""),
        cut=layers.cut,
        missing=layers.missing,
    )


def with_entry(plan: EditPlan, was: LayerCut, track: Track, bar: int, loops: bool = False) -> EditPlan:
    """Решение с тактом, на котором вернувшийся слой зазвучит (``EditPlan.enters``): по форме он может ещё молчать.
    ``was`` — слои до правки, ``track`` — трек после неё, ``bar`` — такт формы, с которого она слышна, ``loops`` — форма
    идёт по кругу."""
    asked = [kind for kind in (*plan.applied, *plan.limited) if kn.TRACK_EDITS[kind].move == "back"]
    named = frozenset().union(*(layer_roles(kind) for kind in asked))
    back = named or (plan.cut.audible(track.parts) - was.audible(track.parts))
    return replace(plan, enters=enters_in(track, back, bar, loops)) if asked and back else plan


def _plan_set(kinds: Tuple[str, ...], target: EditTarget) -> EditPlan:
    """Правка под диджей-сетом (#4173): первая правка настроения (``knowledge.SET_VIBES``) — сет продолжится в её стиле
    (``restyle``); сет уже в нём — предел. Остальное (темп, бас) треки сета на ходу не меняет — честный отказ."""
    kind = next((k for k in kinds if k in kn.SET_VIBES), "")
    if not kind:
        return EditPlan(kinds, refused=SET, on_set=True)
    if target.style == kn.SET_VIBES[kind].style:
        return EditPlan(kinds, limited=(kind,), on_set=True)
    return EditPlan(kinds, applied=(kind,), restyle=kn.SET_VIBES[kind].style, on_set=True)


def _bass_room_db(track: Track) -> float:
    """Потолок уровня баса трека, дБ: потолок роли и сумма пиков секций с басом (``model._check_levels``)."""
    limit = 10.0 ** (kn.LEVEL_CEILINGS["master_peak_db"] / 10.0)
    room = kn.role_ceiling("bass")
    for sec in track.form.sections:
        if "bass" not in sec.roles:
            continue
        others = sum(10.0 ** (track.parts[r].level_db / 10.0) for r in sec.roles if r != "bass")
        room = min(room, 10.0 * math.log10(limit - others) if limit > others else -math.inf)
    return room


def with_bass(track: Track, db: float) -> Track:
    """Трек с басом громче/тише на ``db`` дБ (правка «добавь баса»): уровень партии и микса — одна ось громкости, не
    выше потолка роли и суммы пиков секций. Упёрлось в потолок — уровень на потолке (звук может не измениться: это
    видно по программе, ``engine.track_edit``)."""
    part = track.parts.get("bass")
    if not db or part is None:
        return track
    level = round(part.level_db + db, 2)
    if db > 0:
        level = max(part.level_db, min(level, math.floor(_bass_room_db(track) * 100) / 100))
    parts = {**track.parts, "bass": replace(part, level_db=level)}
    return replace(track, parts=parts, mix=replace(track.mix, level_db={**track.mix.level_db, "bass": level}))


def _sentence(parts: Sequence[str]) -> str:
    """Предложение из частей: «добавил баса и играю дальше», «убрал бас, вернул мелодию и ускорил»; где «и» уже есть
    внутри части — через запятую: «убрал бас и барабаны, ускорил»."""
    parts = [part for part in parts if part]
    if any(" и " in part for part in parts):
        text = ", ".join(parts)
    else:
        text = " и ".join(part for part in (", ".join(parts[:-1]), *parts[-1:]) if part)
    return f"{text[:1].upper()}{text[1:]}." if text else ""


def edit_text(plan: EditPlan) -> str:
    """Фраза исхода правки (ADR-0148: из исхода, а не из слов модели): сделанное, предел, отказ — по порядку."""
    if plan.on_set and not plan.refused:
        return _sentence([kn.SET_VIBES[k].done for k in plan.applied] + [kn.SET_VIBES[k].limit for k in plan.limited])
    bpm = f"{plan.bpm:g}"
    done, limits = _phrases((*plan.applied, *plan.kept), "done"), _phrases(plan.limited, "limit")
    said = [[text.format(bpm=bpm) for text in texts] for texts in (done, limits)]
    said += [[missing_phrase(plan.missing)], [enters_phrase(plan.enters)]]
    return " ".join(s for s in (*(_sentence(parts) for parts in said), kn.EDIT_REFUSALS.get(plan.refused, "")) if s)


def _phrases(kinds: Sequence[str], template: str) -> List[str]:
    """Фразы исхода видов правки: ходы со слоями вместе («убрал бас и барабаны»), дальше таблица правок по одной."""
    moves = [kind for kind in kinds if is_layer_move(kind)]
    table = [kn.TRACK_EDITS[kind] for kind in kinds if not is_layer_move(kind)]
    return layer_phrases(moves, template) + [getattr(edit, template) or edit.done for edit in table]


__all__ = [
    "EDIT_ROUTE",
    "EditPlan",
    "EditTarget",
    "FILE",
    "NONE",
    "OTHER",
    "PIECE",
    "SET",
    "SYNTH",
    "asks",
    "edit_route",
    "edit_text",
    "edits_in",
    "music_edits",
    "new_order",
    "next_family",
    "plan_edit",
    "route_edits",
    "with_bass",
    "with_entry",
]
