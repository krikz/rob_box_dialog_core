"""Вереница действий (ADR-0165, #4403): команда модели → шаги, оценка времени и тип задачи, фразы плана, хода и итога.

Чистый модуль без портов и часов. Знание (классы в веренице, лимиты типов задач, глаголы фраз) - в ``knowledge``
(``CHAIN_*``), тексты - ``phrases/ru.yaml`` (``chain.*``). Из этого
модуля читают валидатор команды (:func:`runs_as_chain`, :func:`mixed`, :func:`plan_claims`) и раннер шагов хода
(``turn.run_chain``: план, шаги по одному, итог).

Имя не ``chain``: «цепочка» в коде - цепочка провайдеров LLM (``status_feed.describe_chain``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.words import done_claims

if TYPE_CHECKING:  # command импортирует этот модуль (валидатор): типы - только для проверки
    from rob_box_dialog.command import Command, ToolCall

#: Исход шага «сделано»; остальные исходы исполнителя (``rejected``, ``timeout``, ``cancelled``) - «не сделано».
_DONE = "done"
#: Шаг начат, итог придёт позже (озвучка ``say_aloud``: «Озвучил (N с)» скажет её поздний итог): в итоге вереницы его
#: нет - ни «сделал», ни «не сделал».
_PENDING = "pending"


@dataclass(frozen=True)
class Step:
    """Шаг вереницы: вызов модели, его класс (``knowledge.call_class``) и ожидаемая длительность, с."""

    call: "ToolCall"
    cls: str
    expected_s: float


@dataclass(frozen=True)
class Chain:
    """Шаги одной команды в порядке модели и тип задачи (``knowledge.CHAIN_TASKS``)."""

    steps: Tuple[Step, ...]
    task: str

    @property
    def estimate_s(self) -> float:
        """Оценка времени - сумма ожидаемых длительностей шагов (ADR-0165 §4)."""
        return sum(step.expected_s for step in self.steps)

    @property
    def long(self) -> bool:
        """Вереница со фразой плана: дольше ``CHAIN_PLAN_AFTER_S`` (решение Шифу В1). Короче - короткая команда."""
        return self.estimate_s > kn.CHAIN_PLAN_AFTER_S

    @property
    def trips(self) -> int:
        return _trips(self.steps)


@dataclass(frozen=True)
class StepOutcome:
    """Исход шага для итога: статус исполнителя или ``CHAIN_STEP_SKIPPED`` (шаг не начинался); ``note`` - фраза
    владельца о причине провала (``respond``), её итог говорит после «не сделал». ``cut`` - шаг шёл, когда стоп погасил
    вереницу (ADR-0165 §6): его статус - исход владельца (``step_status``), а причины нет - исполнитель подменил исход
    на ``cancelled{stale_epoch}``, и фраза владельца о нём («Остановился.») - о подмене, а не о шаге. ``said`` - шаг
    сделан и на остановке прозвучали слова: реплика (``ToolCall.say``, rob_box_project#5756) или слова хода по приезде
    (``ToolCall.then``): человек слышал, что робот приехал и что он там сказал, - итог такой шаг сделанным не
    перечисляет. ``preempted`` - поездку вытеснила другая (``knowledge.NAV_PREEMPTED``): о ней скажет та. ``result`` -
    сам исход исполнителя (``respond.ActionResult``): у поездки в одно место итог - фраза тула (``turn.lone_result``)."""

    step: Step
    status: str
    note: str = ""
    cut: bool = False
    said: bool = False
    preempted: bool = False
    result: Any = None


def _trips(steps: Sequence[Step]) -> int:
    """Сколько шагов везут робота к цели (``CHAIN_TRIP_TOOLS``): по ним маршрут отличается от поручения."""
    return sum(1 for step in steps if step.call.tool in kn.CHAIN_TRIP_TOOLS)


def step_label(call: "ToolCall") -> str:
    """Чем шаг назвать человеку: первое непустое строковое значение аргументов не из перечня схемы тула (имя точки,
    слова запроса музыки; ``intent=track`` и ``action=louder`` - коды, не слова), не код по имени аргумента
    (``id``, ``speaker_id`` - ``CHAIN_LABEL_CODE_SUFFIX``) и не длиннее ``CHAIN_LABEL_MAX_CHARS`` (текст озвучки
    целиком - не имя). Нет такого - ``""``: шаг назовёт слово тула или класса. Шаг озвучки
    (``knowledge.CHAIN_QUOTED_TOOLS``) - цитата своих слов (:func:`quoted`). У тула с ``knowledge.CHAIN_LABEL_ARG``
    смотрим один этот аргумент: к дивану у окна робот едет «к дивану», а не «к окну»."""
    if call.tool in kn.CHAIN_QUOTED_TOOLS:
        return quoted(call)
    props = get_tool(call.tool).parameters.get("properties", {})
    only = kn.CHAIN_LABEL_ARG.get(call.tool)
    for name, value in ((only, call.args.get(only)),) if only else call.args.items():
        text = value.strip() if isinstance(value, str) else ""
        if text and (only or _wordy(name, props.get(name, {}))) and len(text) <= kn.CHAIN_LABEL_MAX_CHARS:
            return text
    return ""


def quoted(call: "ToolCall") -> str:
    """Цитата слов шага озвучки (:func:`quote`): «Купите слона!»; слов нет - ``""``."""
    return quote(str(call.args.get("text") or ""), kn.CHAIN_LABEL_MAX_CHARS)


def quote(text: str, limit: int) -> str:
    """Цитата «…»: слова длиннее ``limit`` - начало целыми словами и «…»; слов нет - ``""``."""
    text = " ".join(text.split())
    if len(text) > limit:
        head = text[:limit]
        text = (head.rsplit(" ", 1)[0] if " " in head else head).rstrip(" ,.;:!?—-") + "…"
    return f"«{text}»" if text else ""


def turns_in_place(call: "ToolCall") -> bool:
    """Шаг поворачивает робота на месте: разворот к людям рядом (``knowledge.FACE_GROUP_TOOL``), взгляд, куда показали
    (``LOOK_POINTED_TOOL``), или ``move_direction`` налево/направо (``TURN_DIRECTIONS``); вперёд и назад - езда."""
    if call.tool in (kn.FACE_GROUP_TOOL, kn.LOOK_POINTED_TOOL):
        return True
    return call.tool == kn.MOVE_DIRECTION_TOOL and call.args.get("direction") in kn.TURN_DIRECTIONS


def _named(steps: Sequence[Step], chain_steps: Sequence[Step]) -> List[Step]:
    """Шаги ``steps``, что фраза вереницы называет: в веренице с поездками поворот на месте (:func:`turns_in_place`) -
    часть приезда («на точке развернись к гостям», правило ``tour``), а не свой шаг: «Еду: столовая, аудитория 101,
    холл.», а не «… Делаю: поездка.» (стенд 19.12.2026 06:02Z). Без поездок поворот - сам шаг, его называют
    (поворот и сам шаг вереницы с поручением, ``knowledge.CHAIN_TRIP_TOOLS``, - поездкой здесь он не считается)."""
    if not any(step.call.tool in kn.CHAIN_TRIP_TOOLS and not turns_in_place(step.call) for step in chain_steps):
        return list(steps)
    return [step for step in steps if not turns_in_place(step.call)]


def describe(chain: Chain) -> List[str]:
    """Шаги вереницы для строки лога: тул, имя шага (:func:`step_label`) и начало слов на остановке - поручения по
    приезде (``+пометка«…»``) или реплики (``+реплика«…»``), до ``knowledge.CHAIN_LOG_WORDS_CHARS`` знаков."""
    rows = []
    for step in chain.steps:
        label = step_label(step.call)
        row = f"{step.call.tool}({label})" if label else step.call.tool
        if step.call.then:
            row += f"+пометка«{step.call.then[:kn.CHAIN_LOG_WORDS_CHARS]}»"
        elif step.call.say:
            row += f"+реплика«{step.call.say[:kn.CHAIN_LOG_WORDS_CHARS]}»"
        rows.append(row)
    return rows


def _wordy(name: str, prop: Mapping[str, Any]) -> bool:
    """Аргумент несёт слова, а не код: не перечень схемы и не ``id``/``*_id`` (``CHAIN_LABEL_CODE_SUFFIX``)."""
    return ("enum" not in prop and name not in kn.CHAIN_LABEL_CODE_ARGS
            and not f"_{name}".endswith(kn.CHAIN_LABEL_CODE_SUFFIX))


def expected_s(cls: str, call: "ToolCall") -> float:
    """Ожидаемая длительность шага: замер ``CHAIN_EXPECTED_S``, до замера - срок класса (верхняя граница). Поездка
    (``LATE_SPOKEN_TOOLS``) - весь срок, что шаг её ждёт (``TRIP_WAIT_S``, rob_box_project#5632): со сроком класса
    вереница с дорогой дольше двух минут закрывалась «Не успел за отведённое время.» и бросала остаток. У класса без
    срока (озвучка: срок задаёт длина речи) - текст вызова на скорость речи ``SPEECH_CHARS_PER_S_GUESS``."""
    if call.tool in kn.LATE_SPOKEN_TOOLS:
        return float(kn.TRIP_WAIT_S)
    if cls in kn.CHAIN_EXPECTED_S:
        return kn.CHAIN_EXPECTED_S[cls]
    timeout = kn.ACTION_CLASSES[cls].timeout_s
    if timeout is not None:
        return float(timeout)
    chars = sum(len(v) for v in call.args.values() if isinstance(v, str))
    return chars / kn.SPEECH_CHARS_PER_S_GUESS


def task_of(trips: int) -> str:
    """Тип задачи по числу поездок: в лимите поручения - поручение, больше - маршрут (ADR-0165 §5)."""
    errand = kn.CHAIN_TASKS[kn.CHAIN_ERRAND]
    return kn.CHAIN_ERRAND if errand.trips_max is None or trips <= errand.trips_max else kn.CHAIN_ROUTE


def _known(actions: Sequence["ToolCall"]) -> Tuple["ToolCall", ...]:
    """Вызовы тулов из таблицы классов; тул вне неё судит валидатор своим нарушением (``unknown_tool``)."""
    return tuple(call for call in actions if call.tool in kn.TOOL_CLASSES)


def chain_of(actions: Sequence["ToolCall"]) -> Chain:
    """Шаги команды: действия классов-шагов (``ChainClass.step``) в порядке модели; ``query``, знакомство и
    выступление шагами не бывают."""
    steps = []
    for call in _known(actions):
        cls = kn.call_class(call.tool, call.args)
        if kn.CHAIN_CLASSES[cls].step:
            steps.append(Step(call, cls, expected_s(cls, call)))
    return Chain(tuple(steps), task_of(_trips(steps)))


def task_limits(task: str) -> "kn.ChainTask":
    """Лимиты типа задачи (:data:`knowledge.CHAIN_TASKS`): шаги, поездки, срок. Одно место для валидатора и раннера."""
    return kn.CHAIN_TASKS[task]


def term_s(chain: Chain) -> Optional[float]:
    """Срок вереницы, с: число типа задачи, иначе сумма сроков классов шагов (ADR-0165 §5). ``None`` - срока нет
    (пустая вереница: оценивать нечего)."""
    named = task_limits(chain.task).term_s
    if named is not None:
        return float(named)
    if not chain.steps:
        return None
    return chain.estimate_s


def over_limit(chain: Chain) -> bool:
    """Вереница за лимитом своего типа - не начинается (код говорит ``CHAIN_TOO_LONG_PHRASE``, ADR-0165 §5)."""
    task = task_limits(chain.task)
    named = task.term_s
    return (
        len(chain.steps) > task.steps_max
        or (task.trips_max is not None and chain.trips > task.trips_max)
        or (named is not None and chain.estimate_s > named)
    )


def past_term(chain: Chain, elapsed_s: float) -> bool:
    """Срок вереницы вышел (:func:`term_s`): новый шаг не начинается, идущий доживает (ADR-0165 §5, §7). Часы
    снаружи - модуль их не читает."""
    limit = term_s(chain)
    return limit is not None and float(elapsed_s) > limit


def stop_cuts(kind: Optional[str]) -> bool:
    """Вид Tier-1 гасит вереницу (``CHAIN_STOP_KINDS``: «стой», «хватит»). «Замолчи» и «хватит говорить» - нет
    (решение Шифу В4). Решение кода, не текста промпта."""
    return kind in kn.CHAIN_STOP_KINDS


def _stays_short(known: Sequence["ToolCall"]) -> bool:
    """В команде ``query`` (данные идут модели - query-цикл хода до плана, §4.1) или тул с вопросом подтверждения
    (``TOOL_QUESTIONS``: удаление трека, склейка лиц, публикация в топик - вопрос ждёт ответа человека в ходе, а не
    посреди вереницы)."""
    asking = {tool for tool, _ in kn.TOOL_QUESTIONS}
    return any(kn.call_class(call.tool, call.args) == "query" or call.tool in asking for call in known)


def _crowded(steps: Sequence[Step]) -> bool:
    """Два шага класса «один на вереницу» (``ChainClass.single``: два стопа музыки одной командой) - одно действие
    владельца, а не вереница: команда идёт, как раньше."""
    counts: Dict[str, int] = {}
    for step in steps:
        counts[step.cls] = counts.get(step.cls, 0) + 1
    return any(n > 1 and kn.CHAIN_CLASSES[cls].single for cls, n in counts.items())


def speaks_at_stops(chain: Chain) -> bool:
    """У шага вереницы есть дело на остановке: реплика (``ToolCall.say``, rob_box_project#5756) или поручение по
    приезде (``ToolCall.then``, шаг 2). Сказать слова и исполнить поручение может только шаг вереницы - после своего
    исхода. Такая команда идёт вереницей и из одного шага: «едь на базу и когда приедешь, скажи бугагашеньки» -
    поездка и слова по приезде, а не поездка с обещанием «Еду к точке …» и потерянными словами."""
    return any(step.call.say or step.call.then for step in chain.steps)


def lone(chain: Chain) -> bool:
    """Поездка в одно место (``knowledge.LONE_TRIP_TOOLS``), без слов и поручения по приезде: вереница из одного шага
    у голосового агента (``turn.goes_by_steps``), у остальных - обычный вызов тула."""
    return len(chain.steps) == 1 and chain.steps[0].call.tool in kn.LONE_TRIP_TOOLS and not speaks_at_stops(chain)


def _worth_steps(chain: Chain) -> bool:
    """Шаги стоит вести по одному с фразой плана: их не меньше ``CHAIN_MIN_STEPS`` и оценка дольше
    ``CHAIN_PLAN_AFTER_S`` - или у шага есть реплика остановки (:func:`speaks_at_stops`)."""
    return (len(chain.steps) >= kn.CHAIN_MIN_STEPS and chain.long) or speaks_at_stops(chain)


def runs_as_chain(actions: Sequence["ToolCall"]) -> bool:
    """Команда идёт вереницей (ADR-0165 §4): шагов без тихих (``CHAIN_QUIET_TOOLS``: «Привет, Саша!» +
    ``memory_save`` - ответ, а не план) не меньше ``CHAIN_MIN_STEPS``, оценка дольше ``CHAIN_PLAN_AFTER_S``, и среди них
    поездка или их больше ``CHAIN_SHORT_STEPS_MAX``. Иначе - короткая команда, как раньше: один шаг (решение
    координатора 09.11) и до трёх быстрых действий без поездки (таблица §4) исполняются разом, итог - фраза исхода.
    Реплика остановки у шага (:func:`speaks_at_stops`) делает вереницей и один шаг: сказать её больше некому."""
    known = _known(actions)
    if _stays_short(known):
        return False
    chain = chain_of(known)
    if _crowded(chain.steps):
        return False
    if speaks_at_stops(chain):
        return True
    loud = [step for step in chain.steps if step.call.tool not in kn.CHAIN_QUIET_TOOLS]
    if len(loud) < kn.CHAIN_MIN_STEPS or not chain.long:
        return False
    return chain.trips > 0 or len(loud) > kn.CHAIN_SHORT_STEPS_MAX


def step_status(status: str, reason: Optional[str], data: Mapping[str, Any]) -> str:
    """Исход шага для итога: ``cancelled{stale_epoch}`` с исходом владельца до подмены (``STALE_OUTCOME_KEY``) -
    этот исход. Непрерываемый шаг дожил до конца после стопа: точка удалена - «удалил» (ADR-0165 §6)."""
    if status == "cancelled" and reason == "stale_epoch":
        return str(data.get(kn.STALE_OUTCOME_KEY) or status)
    return status


def near_miss(outcome: StepOutcome) -> bool:
    """Не вышел поворот на месте или подъезд к человеку рядом (``knowledge.STOP_MOTION_TOOLS``): робот почти там же, где
    был. «Тесно развернуться», «никого не вижу» отменяли всю экскурсию - «Дальше не еду: столовая»."""
    missed = outcome.status not in (_DONE, _PENDING, kn.CHAIN_STEP_SKIPPED)
    return missed and (turns_in_place(outcome.step.call) or outcome.step.call.tool in kn.STOP_MOTION_TOOLS)


def stops_rest(outcome: StepOutcome) -> bool:
    """Гасит ли исход остаток вереницы: несостоявшаяся поездка - да, робот неизвестно где; :func:`near_miss` - нет. Руль
    занят - откажет и следующая поездка."""
    missed = outcome.status not in (_DONE, _PENDING, kn.CHAIN_STEP_SKIPPED)
    return missed and kn.CHAIN_CLASSES[outcome.step.cls].stops_rest and not near_miss(outcome)


def mixed(cmd: "Command") -> Tuple[str, ...]:
    """Классы команды, которым рядом с длинной вереницей нельзя (``ChainClass.alongside``: знакомство, выступление).
    Вереница короткая или из одного шага (``CHAIN_MIN_STEPS``) - ``()``: команда идёт как сейчас (ADR-0165 §4.1,
    нарушение ``chain_mixed``). Один шаг по оценке сроком класса бывает «долгим» (звук - 10 с), а «звук и шутка»
    (``play_sound`` + ``perform``) - законная команда живого прогона."""
    classes = [kn.call_class(call.tool, call.args) for call in _known(cmd.actions)]
    if cmd.perform is not None:
        classes.append("action.perform")
    banned = tuple(dict.fromkeys(cls for cls in classes if not kn.CHAIN_CLASSES[cls].alongside))
    if not banned or not _worth_steps(chain_of(cmd.actions)):
        return ()
    return banned


def plan_claims(speech: Optional[str]) -> Tuple[str, ...]:
    """Что речь плана утверждает сделанным (``words.done_claims``). До первого шага сделанного нет: любое утверждение -
    неправда, даже если тул в команде есть (ADR-0165 §3, §9.1). «Пришлю фото» - обещание (``MusicPromise.promise``), план и есть."""
    return tuple(kind for kind in done_claims(speech or "") if not kn.DONE_CLAIMS[kind].promise)


def _item(step: Step) -> str:
    noun = kn.CHAIN_TURN_NOUN if turns_in_place(step.call) else kn.CHAIN_CLASS_NOUNS[step.cls]
    return step_label(step.call) or kn.CHAIN_TOOL_NOUNS.get(step.call.tool) or noun


def _grouped(steps: Sequence[Step], key: str) -> List[str]:
    """Фразы шагов по глаголам (``CHAIN_VERBS``) в порядке первого появления: «Удаляю: хил-один, хил-два.»."""
    groups: Dict[str, List[str]] = {}
    for step in steps:
        verb = kn.CHAIN_VERBS.get(step.call.tool, kn.CHAIN_VERB_DEFAULT)
        groups.setdefault(getattr(verb, key), []).append(_item(step))
    return [phrases.text(phrase, items=", ".join(dict.fromkeys(items))) for phrase, items in groups.items()]


def code_plan(chain: Chain) -> str:
    """Фраза плана кода из действий - запасная при плане модели (ADR-0165 §3): о будущем, без слов о сделанном.
    Поворот на месте у поездки фраза не называет (:func:`_named`)."""
    return " ".join(_grouped(_named(chain.steps, chain.steps), "plan"))


def plan(chain: Chain, speech: Optional[str]) -> Tuple[str, str]:
    """Кто говорит план и что: ``("model", речь)`` - речь команды, если план модели (``CHAIN_PLAN_BY``), она не пуста и
    ничего не утверждает сделанным (:func:`plan_claims`); иначе ``("code", фраза кода)``."""
    text = (speech or "").strip()
    if kn.CHAIN_PLAN_BY == "model" and text and not plan_claims(text):
        return "model", text
    return "code", code_plan(chain)


def _head(outcomes: Sequence[StepOutcome], stopped: bool, timed_out: bool) -> Optional[str]:
    if stopped:
        return kn.CHAIN_STOPPED_PHRASE
    if timed_out:
        return kn.CHAIN_TIMEOUT_PHRASE
    return kn.CHAIN_DONE_PHRASE if all(o.status in (_DONE, _PENDING) for o in outcomes) else None


def _skipped_phrase(outcomes: Sequence[StepOutcome], skipped: Sequence[Step], stopped: bool) -> str:
    """Остаток после несостоявшейся поездки - «Дальше не еду», иначе (стоп, срок) - «Не стал». Стоп погасил и поездку,
    и остаток - «Не стал»: остаток отменил человек, а не провал поездки (ADR-0165 §12 HIL п. 3). Ехать в остатке некуда -
    тоже «Не стал»: «Дальше не еду: снимок.» слышал тот, кто просил найти, где пищит, и прислать фото."""
    rides_on = any(step.call.tool in kn.CHAIN_TRIP_TOOLS for step in skipped)
    if stopped or not rides_on:
        return kn.CHAIN_SKIPPED_PHRASE
    return kn.CHAIN_MOTION_FAILED_PHRASE if any(map(stops_rest, outcomes)) else kn.CHAIN_SKIPPED_PHRASE


def _reason(outcome: StepOutcome) -> str:
    """Фраза владельца о причине без начала, которое уже сказала фраза «не сделал» шага: после «Не доехал: спальня.» и
    «Не доехал: навигация прервалась.», и «Не доехал до точки спальня: навигация прервалась.» - «Навигация
    прервалась.»."""
    verb = kn.CHAIN_VERBS.get(outcome.step.call.tool, kn.CHAIN_VERB_DEFAULT)
    head = phrases.text(verb.missed, items="\x00").split("\x00")[0].strip(" :")
    note = outcome.note.strip()
    said, _, why = note.partition(": ")
    return why[0].upper() + why[1:] if head and said.startswith(head) and why else note


def _told(outcomes: Sequence[StepOutcome], stopped: bool, chain_steps: Sequence[Step] = ()) -> List[str]:
    """Что итог говорит о шагах: сделанные (кроме сказавших свою реплику остановки, ``StepOutcome.said``), не
    сделанные и причины их владельцев (кроме шага, что шёл при стопе: ``StepOutcome.cut``), не начатые. Сделанный и не
    начатый поворот на месте у поездок - часть приезда (:func:`_named`); не сделанный поворот итог называет. Последними -
    дела на потом и доклад обхода (:func:`_own_words`); не вышло, и тул сказал почему - его слова раньше остатка.
    ``chain_steps`` - шаги всей вереницы, когда ``outcomes`` - только часть её (:func:`step_news`)."""
    steps = chain_steps or [o.step for o in outcomes]
    said, rest = _own_words(outcomes)
    why, own = _why_first(said)
    done = _named([o.step for o in rest if o.status == _DONE and not o.said], steps)
    skipped = _named([o.step for o in rest if o.status == kn.CHAIN_STEP_SKIPPED], steps)
    missed = [o for o in rest if o.status not in (_DONE, _PENDING, kn.CHAIN_STEP_SKIPPED)]
    told = _grouped(done, "did")
    told += _grouped([o.step for o in missed], "missed")
    told += list(dict.fromkeys(_reason(o) for o in missed if o.note and not o.cut)) + why
    if skipped:
        items = ", ".join(dict.fromkeys(map(_item, skipped)))
        told.append(phrases.text(_skipped_phrase(outcomes, skipped, stopped), items=items))
    return told + own


def _why_first(said: Sequence[Tuple[bool, str]]) -> Tuple[List[str], List[str]]:
    """Слова тулов (:func:`_own_words`): почему дорога сорвалась - и остальные."""
    return [text for lost, text in said if lost], [text for lost, text in said if not lost]


def _own_words(outcomes: Sequence[StepOutcome]) -> Tuple[List[Tuple[bool, str]], List[StepOutcome]]:
    """Слова тулов, что говорят о себе сами (``knowledge.CHAIN_OWN_WORDS``), и остальные исходы: «Через десять минут вернусь на
    точку старта.», а не «Сделал: через десять минут»; «Кухня: открыто окно.», а не «Обошёл: комнаты.». До дела на потом не
    дошло - «На потом не поставил: …». У слов - сорвалась ли на этом шаге дорога: тогда они - причина (:func:`stops_rest`)."""
    own = {id(o): str(getattr(o.result, "data", {}).get("summary") or "") for o in outcomes
           if o.step.call.tool in kn.CHAIN_OWN_WORDS and not o.cut}
    skipped = [o for o in outcomes if o.step.call.tool == kn.LATER_TOOL and o.status == kn.CHAIN_STEP_SKIPPED]
    said = [(stops_rest(o), own[id(o)]) for o in outcomes if own.get(id(o))]
    if skipped:
        said.append((False, phrases.text(kn.CHAIN_LATER_SKIPPED_PHRASE, items=", ".join(_item(o.step) for o in skipped))))
    return said, [o for o in outcomes if not own.get(id(o)) and o not in skipped]


def summary(outcomes: Sequence[StepOutcome], stopped: bool = False, timed_out: bool = False) -> str:
    """Итог вереницы кодом по исходам шагов (ADR-0165 §7, ADR-0148): начало по исходу и слова о шагах
    (:func:`_told`). Одна реплика. Всё сделано, и каждый сделанный шаг сказал свою реплику остановки - перечислять
    нечего, итога нет (``""``): «Готово. Доехал: …» после слов робота на последней точке - шум
    (rob_box_project#5756). То же, когда всё сделано и последним словом вереницы были слова робота на последней
    остановке (шаг 2: доклад «Фёдора Ивановича на кафедре нет.»): «Готово. Доехал: кафедра.» следом - про остановку,
    где робот промолчал сам, потому что говорить было некому."""
    head = _head(outcomes, stopped, timed_out)
    told = _told(outcomes, stopped)
    if head == kn.CHAIN_DONE_PHRASE and outcomes and outcomes[-1].said:
        return ""
    if not told and head == kn.CHAIN_DONE_PHRASE and any(o.said for o in outcomes):
        return ""
    return " ".join(([phrases.text(head)] if head else []) + told)


#: Как взять фразу каталога: ключ и слоты (``phrases.text``; у хода - выбор варианта без повтора, ``phrases.Picker``).
Pick = Callable[..., str]


def step_news(chain: Chain, fresh: Sequence[StepOutcome], k: int, pick: Pick = phrases.text) -> str:
    """Новое по ходу вереницы (ADR-0165 §9.5): что стало с шагами после прошлых слов (``fresh``) и какой идёт теперь:
    «Доехал: столовая. Дальше: аудитория 101.», «Не удалил: кухня. Такой точки нет. Дальше: диван.». Остановка, где
    робот говорил сам (``StepOutcome.said``), не называется. ``""`` - нового нет: идёт первый шаг (его только что назвал
    план) или поворот на месте у поездок - он часть приезда (:func:`_named`), о приезде скажет следующий шаг."""
    step = chain.steps[k]
    if not k or not _named([step], chain.steps):
        return ""
    verb = kn.CHAIN_VERBS.get(step.call.tool, kn.CHAIN_VERB_DEFAULT)
    return " ".join([*_told(fresh, False, chain.steps), pick(verb.next, items=_item(step))])


def step_still(chain: Chain, k: int, pick: Pick = phrases.text, left: Optional[float] = None) -> str:
    """Долгий шаг ещё идёт: «Ещё еду: столовая.» (``ChainVerb.still``); ``""`` - шаг не долгий, говорить о нём нечего.
    ``left`` - сколько метров пути осталось по словам навигации: «Ещё метров 15 — и столовая.» (``ChainVerb.left``), а
    ближе ``CHAIN_NEAR_M`` - «Почти на месте: столовая.»."""
    step = chain.steps[k]
    verb = kn.CHAIN_VERBS.get(step.call.tool, kn.CHAIN_VERB_DEFAULT)
    if left is None or not verb.left:
        return pick(verb.still, items=_item(step)) if verb.still else ""
    if left <= kn.CHAIN_NEAR_M:
        return pick(kn.CHAIN_NEAR_PHRASE, items=_item(step))
    return pick(verb.left, meters=about(left), items=_item(step))


def places(steps: Sequence[Step]) -> Tuple[str, ...]:
    """Куда везут робота шаги: места их поездок (``knowledge.LATE_SPOKEN_TOOLS``) по порядку."""
    return tuple(step_label(step.call) or kn.STOP_PLACE_UNNAMED for step in steps
                 if step.call.tool in kn.LATE_SPOKEN_TOOLS)


def place_of(chain: Chain, k: int) -> str:
    """Место, к которому относится шаг ``k``: его поездка или ближайшая перед ним - разворот и слова на точке пропускают
    вместе с ней. До первой поездки - ``""``."""
    return "".join(places(chain.steps[:k + 1])[-1:])


def step_way(chain: Chain, k: int, left: Optional[float]) -> Optional[int]:
    """Остаток пути шага, каким его назовут (:func:`rough_meters`); навигация молчит или одного пути до места у шага
    нет - ``None``."""
    verb = kn.CHAIN_VERBS.get(chain.steps[k].call.tool, kn.CHAIN_VERB_DEFAULT)
    return rough_meters(left) if verb.left and left is not None else None


def way_changed(told: int, now: int) -> bool:
    """Заметно ли изменился остаток пути с тех пор, как его назвали: стал на треть меньше или в полтора раза больше
    (объезд). «Ещё метров 40» два раза подряд - будто робот стоит."""
    return 3 * now <= 2 * told or 2 * now >= 3 * told


def rough_meters(left: float) -> int:
    """Остаток пути, как его назвал бы человек: до десяти метров - с точностью до метра, до тридцати - до пяти, дальше -
    до десяти."""
    step = 1 if left < 10 else 5 if left < 30 else 10
    return max(1, int(left / step + 0.5) * step)


def about(left: float) -> str:
    """Остаток пути словами, на глаз: «метра 3», «метров 15»."""
    meters = rough_meters(left)
    return f"{'метра' if meters in (2, 3, 4) else 'метров'} {meters}"


__all__ = [
    "Chain",
    "Step",
    "StepOutcome",
    "about",
    "chain_of",
    "code_plan",
    "describe",
    "expected_s",
    "lone",
    "mixed",
    "over_limit",
    "past_term",
    "place_of",
    "places",
    "plan",
    "plan_claims",
    "quote",
    "quoted",
    "rough_meters",
    "runs_as_chain",
    "speaks_at_stops",
    "step_label",
    "step_news",
    "step_status",
    "step_still",
    "step_way",
    "stop_cuts",
    "summary",
    "task_limits",
    "task_of",
    "term_s",
    "turns_in_place",
    "way_changed",
]
