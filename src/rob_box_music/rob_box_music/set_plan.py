"""План сета ``SetPlan`` и ``seeded_plan(profile, seed)`` без LLM (ADR-0149 §4.4–§4.6; PR-3b).

* **Один темп на сет** (§4.4, решение Шифу В6): ``SetPlan.bpm`` — сидом сета в окне жанра (``knowledge.STYLES``,
  club 128–138), у темы из таблицы — в её диапазоне темпа; не ближе ``BPM_NEAR`` к темпу прошлого сета (#6884 Т1,
  :func:`plan_bpm`). У треков своего темпа нет: ``compose`` берёт его из плана.
* **Длина сета и дуга энергии** (ADR-0147 §3.4, встроена по §4.6): сет конечный — ``n_tracks`` треков (по
  умолчанию :data:`DEFAULT_TRACKS`, число из фразы человека — :data:`MAX_TRACKS` максимум; 06.10 сет без конца дошёл
  до 53-го трека). Энергия — волна ``knowledge.ENERGY_WAVE`` по номеру трека (длинный сет повторяет её), последний
  трек — спад к уровню интро (:func:`arc_energy`); короткий сет начинает волну позже, чтобы пик был перед спадом.
* **Ход тоники** (§8.1: перенос ``dj_set_walk.related_root``): чистая квинта вверх на трек — соседи по кругу
  квинт делят 6 из 7 нот (Camelot +1), за 12 треков все 12 тоник. Старый ``dj_set_walk`` импортирует
  :func:`root_shift` отсюда — одна реализация.
* **Жанровое окно** (ADR-0152 §3.5, PR-8, В1): ``SetPlan.genre`` — окно стиля (``Style.genre_windows``, у клуба
  club/deep) выбирается на сет сидом со штрафом за окна прошлых сетов (:func:`pick_genre`); темп сета — в окне
  (:func:`plan_bpm`), пул бочек и пэдов, рисунок бочки дропа — из окна (``knowledge.genre_style``). Внутри сета окно
  не меняется. Окно — не стиль (ADR-0153): стиль — набор таблиц, окно — подвыбор внутри него.
* **Свинг сета** — в окне стиля, от сида; один на весь сет, как грув у диджея.
* **Материал партитуры** (ADR-0154 §3.5, PR-5): ``TrackPlan.material`` — как ``kick``/``template``, решает план
  (:func:`plan_materials`): тема нашла партитуры по названию — первые треки берут их по одной; очередь seeded-плана
  зависит от сида и стиля (#3550), поверх неё действуют правила свежести и годности.
* **Тоника сета** (PR-3d, ось «тоника» ``music_history``): тоника темы, если её не было в последних
  ``TONIC_MEMORY`` треках истории; иначе — выбор сидом (``diversity.weighted_pick``) среди тоник, которых там не
  было.
* **Названное человеком** (``seeded_plan(ask=…)``, rob_box_project#3845): «BPM 124.5, C major» — темп и тональность сета
  как есть, вместо выбора сидом; ход тоники стоит: все треки в названной тональности.

Уточнение плана от LLM по JSON-схеме — ``reasoner`` (PR-10): ``reasoner.apply`` меняет ``tracks``, не темп.
"""

from __future__ import annotations

import random
import threading
from dataclasses import dataclass, field, replace
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import knowledge as kn
from .diversity import last_opener, opening_order, recent_hooks, recent_values, weighted_pick
from .sound_ask import SoundAsk
from .theme import ThemeProfile

#: Шаг тоники между соседними треками: чистая квинта вверх, полутонов.
FIFTH = 7
#: Длина сета без числа, потолок и средний трек — из ``knowledge`` (одна таблица знания), здесь — короткие имена.
DEFAULT_TRACKS = kn.SET_TRACKS
MAX_TRACKS = kn.SET_MAX_TRACKS
TRACK_SECONDS = kn.SET_TRACK_SECONDS
#: Сколько последних треков истории не должна повторять тоника нового сета.
TONIC_MEMORY = 4


@dataclass(frozen=True)
class TrackPlan:
    no: int  # с 1
    energy: int  # 1..5
    root_shift: int  # полутонов от тоники сета, 0..11
    kick: str = ""  # бочка из пула стиля (``knowledge.KICK_SOUNDS``); пусто — ``compose`` выбирает по истории сам
    template: str = ""  # форма трека (ключ ``Style.forms``); пусто — ``compose`` выбирает по энергии и истории сам
    #: Материал партитуры трека (``ScoreMaterial.material_id``, ADR-0154 §3.5); None — хук темы, как раньше. Вне
    #: ``repr``: ``repr(step)`` входит в sha трека, трек без материала не меняется ни байтом.
    material: Optional[str] = field(default=None, repr=False)


@dataclass(frozen=True)
class SetPlan:
    set_id: str
    seed: int
    profile: ThemeProfile  # тема, лад, хуки, тоника сета
    bpm: int  # единственный темп сета
    swing: float  # доля восьмой, на которую опаздывают нечётные 16-е хэтов
    tracks: Tuple[TrackPlan, ...]  # первые треки; дальше — :meth:`track`
    genre: str = kn.DEFAULT_GENRE  # жанровое окно клуба сета (``Style.genre_windows``), не меняется внутри сета
    timbre: str = ""  # семья тембров сета (ключ ``Style.timbres``); пусто — по строке темы (:attr:`family`)
    #: Очередь материалов, решаемая по треку при компоновке (``seeded_plan(lazy_materials=True)``, M7 #3542): в
    #: ``tracks`` — только материал трека 1, остальные — :meth:`material`. None — всё решено в ``tracks``.
    materials: Optional["MaterialQueue"] = field(default=None, repr=False, compare=False)
    written_bpm: int = 0  # темп до правок на ходу (:meth:`at_tempo`); 0 — темп не меняли
    key_named: bool = field(default=False, repr=False)  # тональность назвал человек: одна на все треки сета

    @property
    def song_bpm(self) -> int:
        """Темп, под который ``compose`` решает мелодию, тему и форму: правка темпа на ходу их не меняет."""
        return self.written_bpm or self.bpm

    def at_tempo(self, bpm: int) -> "SetPlan":
        """Тот же план в другом темпе — правка «ускорь» играющего трека (rob_box_project#4029): мелодия, тема и форма
        прежние, меняются только часы. Темп, поставленный в план как есть, заново подгонял мелодию: трек из партитуры
        после «ускорь» играл другую фразу (форма 80 → 48 тактов)."""
        return replace(self, bpm=bpm, written_bpm=self.song_bpm)

    def track(self, no: int) -> TrackPlan:
        """План трека ``no`` (с 1): из ``tracks`` (поправка LLM, PR-10); за концом сета — волна (одиночный трек
        ``request_music`` и тесты)."""
        if 1 <= no <= len(self.tracks):
            return self.tracks[no - 1]
        return track_plan(no, key_named=self.key_named)

    def material(self, no: int) -> Optional[str]:
        """Материал партитуры трека ``no``: из ``tracks`` или — у ленивого плана — из очереди :attr:`materials` (то
        же решение, что у :func:`plan_materials` целиком; считается по требованию, в фоне компоновки трека)."""
        step = self.track(no)
        if step.material or self.materials is None or not 1 <= no <= len(self.tracks):
            return step.material
        return self.materials.pick(no)

    def root(self, no: int) -> int:
        """Тоника трека ``no``, pitch class 0..11."""
        return (self.profile.root + self.track(no).root_shift) % 12

    @property
    def family(self) -> str:
        """Семья тембров сета: выбранная планом (:func:`pick_timbre`) или, если её нет, по строке темы."""
        return self.timbre or kn.family_of(kn.STYLES[self.style], self.profile.row)

    @property
    def style(self) -> str:
        """Ключ ``knowledge.STYLES`` сета (ADR-0153: один стиль на сет) — стиль профиля темы."""
        return self.profile.style

    def track_seed(self, no: int) -> str:
        """Сид трека ``no`` — ключ ГСЧ осей ``compose`` (#3550): сид сета, стиль и окно. Один сид в двух стилях или двух
        окнах не собирает один трек (S7 08.10: «клубный» сет в окне ``breaks`` и стиль ``breaks`` на одной теме дали
        трек 1 с той же бочкой, каркасом, формой и рисунком баса)."""
        return f"{self.seed}:{self.style}:{self.genre}:{no}"

    @property
    def table(self) -> kn.Style:
        """Таблицы стиля сета в его жанровом окне: то, что читают ``arrange/*`` (``knowledge.genre_style``)."""
        return kn.genre_style(kn.STYLES[self.style], self.genre)


def track_energy(no: int) -> int:
    """Энергия трека ``no`` (с 1) по волне ``knowledge.ENERGY_WAVE``."""
    return kn.ENERGY_WAVE[(max(1, no) - 1) % len(kn.ENERGY_WAVE)]


def arc_energy(no: int, n_tracks: int) -> int:
    """Энергия трека ``no`` (с 1) сета из ``n_tracks`` треков: волна ``ENERGY_WAVE``, последний трек — спад к уровню
    интро (``ENERGY_WAVE[0]``). Сет короче волны начинает её позже — пик на предпоследнем треке: 3 трека → 4, 5, 2."""
    wave = kn.ENERGY_WAVE
    if n_tracks > 1 and no >= n_tracks:
        return wave[0]
    shift = max(0, wave.index(max(wave)) - (n_tracks - 2))
    return wave[(shift + max(1, no) - 1) % len(wave)]


def set_tracks(tracks: object) -> int:
    """Длина сета, названная человеком: целое 1..:data:`MAX_TRACKS` (строка из цифр — тоже), иначе ``ValueError`` с
    понятной причиной."""
    if isinstance(tracks, str) and tracks.strip().isdigit():
        tracks = int(tracks)
    if type(tracks) is not int or not 1 <= tracks <= MAX_TRACKS:
        raise ValueError(f"tracks={tracks!r}: длина сета — целое число треков от 1 до {MAX_TRACKS}")
    return tracks


def root_shift(no: int) -> int:
    """Сдвиг тоники трека ``no`` (с 1) от тоники сета: трек 1 — 0, каждый следующий — квинта выше."""
    return FIFTH * (max(1, no) - 1) % 12


def track_plan(no: int, n_tracks: int = 0, key_named: bool = False) -> TrackPlan:
    """План трека ``no``; ``n_tracks`` — длина сета (дуга :func:`arc_energy`), 0 — волна без конца. ``key_named`` —
    тональность назвал человек: тоника стоит, хода по квинтам нет."""
    return TrackPlan(no, arc_energy(no, n_tracks) if n_tracks else track_energy(no), 0 if key_named else root_shift(no))


def plan_salt(profile: ThemeProfile) -> str:
    """Соль ГСЧ осей сета (#3550): стиль и тема. Оси плана (тоника, окно, темп, свинг, бочки, формы, семья тембров) с
    одним сидом и одной темой в разных стилях выбираются разными ГСЧ — свежесть по истории (#3495) поверх них та же."""
    return f"{profile.style}:{profile.theme}"


def set_root(profile: ThemeProfile, seed: int, history: Sequence[Mapping] = ()) -> int:
    """Тоника сета: тоника темы, если её не было в последних ``TONIC_MEMORY`` треках, иначе — сидом из остальных."""
    recent = recent_values(history[:TONIC_MEMORY], "root")
    if kn.ROOTS[profile.root] not in recent:
        return profile.root
    options = [r for r in kn.ROOTS if r not in recent]
    return kn.ROOTS.index(weighted_pick(options, recent, random.Random(f"root:{seed}:{plan_salt(profile)}")))


def recent_set_values(history: Sequence[Mapping], field: str) -> list:
    """Значения оси ``field`` прошлых СЕТОВ, свежие первыми: строки истории (свежие первыми) свёрнуты по ``set_id``
    (у сета одно значение); строки без значения (записаны до появления оси) пропускаются."""
    out: list = []
    last = object()
    for row in history:
        value, set_id = row.get(field), row.get("set_id")
        if not value or (out and set_id == last):
            continue
        out.append(value)
        last = set_id
    return out


def recent_genres(history: Sequence[Mapping]) -> list:
    """Окна прошлых СЕТОВ, свежие первыми (:func:`recent_set_values`)."""
    return recent_set_values(history, "genre")


def pick_timbre(style: kn.Style, row: Optional[str], history: Sequence[Mapping], rng: random.Random) -> str:
    """Семья тембров сета (#3460, A16b). Тема из таблицы — её семья (``knowledge.THEME_TIMBRE``). Тема вне таблицы —
    сид (``rng`` от сида и темы) со штрафом за семьи прошлых сетов (``weighted_pick``, ось ``timbre``); с прошлым
    сетом подряд одна семья не повторяется. Раньше такие темы всегда получали ``default_timbre`` (все пять тем
    случайной серии 06.10 звучали ``warm``)."""
    if row in kn.THEME_TIMBRE:
        return kn.THEME_TIMBRE[row]
    recent = recent_set_values(history, "timbre")
    families = tuple(style.timbres)
    options = [f for f in families if not recent or f != recent[0]] or list(families)
    return weighted_pick(options, recent, rng)


def pick_genre(style: kn.Style, history: Sequence[Mapping], rng: random.Random, bpm: Optional[int] = None) -> str:
    """Окно сета: сид + штраф за окна прошлых сетов (``weighted_pick``, ось ``genre``); с прошлым сетом подряд одно
    окно не повторяется. ``bpm`` — темп, названный человеком: окна с этим темпом, нет таких — любые."""
    recent = recent_genres(history)
    windows = tuple(style.genre_windows)
    if bpm is not None:
        windows = tuple(w for w in windows if bpm in range(style.genre_windows[w].bpm[0],
                                                           style.genre_windows[w].bpm[1] + 1)) or windows
    options = [g for g in windows if not recent or g != recent[0]] or list(windows)
    return weighted_pick(options, recent, rng)


#: Темп сета — не ближе стольких BPM к темпу прошлого сета, если окно это позволяет (#6884 Т1).
BPM_NEAR = 3


def plan_bpm(window: kn.GenreWindow, seed: int, salt: str, span: Optional[Tuple[int, int]] = None,
             recent: Sequence[float] = ()) -> int:
    """Темп сета (один на сет, ADR-0149 I7): сидом внутри окна жанра; у темы из таблицы — внутри её диапазона
    (``span``, ``knowledge.ThemeRow.bpm``), если он пересекается с окном. ``recent`` — темпы прошлых сетов, свежие
    первыми: ближе :data:`BPM_NEAR` к последнему не берётся, пока есть другой. Раньше темп темы шёл от хеша её текста:
    «включи synthwave» звучал одним темпом во всех сетах (#6884, замер ``style_variety.py``). ``salt`` —
    :func:`plan_salt`."""
    lo, hi = window.bpm
    if span is not None and max(lo, span[0]) <= min(hi, span[1]):
        lo, hi = max(lo, span[0]), min(hi, span[1])
    options = list(range(lo, hi + 1))
    if recent:
        options = [b for b in options if abs(b - float(recent[0])) > BPM_NEAR] or options
    return random.Random(f"bpm:{seed}:{salt}").choice(options)


def pick_kick(style: kn.Style, history: Sequence[Mapping], rng: random.Random) -> str:
    """Бочка трека из пула стиля: сид + штраф за недавние в истории (``weighted_pick``, ось ``kick``), с прошлым
    треком подряд не повторяется."""
    recent = recent_values(history, "kick")
    options = [k for k in style.kick_pool if not recent or k != recent[0]] or list(style.kick_pool)
    return weighted_pick(options, recent, rng)


def plan_kicks(style: kn.Style, seed: int, salt: str, n_tracks: int,
               history: Sequence[Mapping] = ()) -> Tuple[str, ...]:
    """Бочки первых ``n_tracks`` треков сета: каждая выбрана со штрафом за прошлые сеты и предыдущие треки плана;
    ``salt`` — :func:`plan_salt`."""
    recent = [k for k in recent_values(history, "kick") if k]
    kicks = []
    for no in range(1, n_tracks + 1):
        rows = [{"kick": k} for k in kicks[::-1] + recent]
        kicks.append(pick_kick(style, rows, random.Random(f"kick:{seed}:{salt}:{no}")))
    return tuple(kicks)


def pick_template(style: kn.Style, energy: int, history: Sequence[Mapping], rng: random.Random) -> str:
    """Форма трека энергии ``energy`` из ``Style.energy_forms``: сид + штраф за недавние (ось ``template``), с
    прошлым треком подряд не повторяется."""
    recent = recent_values(history, "template")
    allowed = style.energy_forms.get(energy) or tuple(style.forms)
    options = [t for t in allowed if not recent or t != recent[0]] or list(allowed)
    return weighted_pick(options, recent, rng)


def plan_templates(style: kn.Style, seed: int, salt: str, energies: Sequence[int],
                   history: Sequence[Mapping] = ()) -> Tuple[str, ...]:
    """Формы первых треков сета (энергия — по номеру): трек 1 — ``Style.opening_form`` (блэнда на входе нет, тему
    человек ждёт сразу, #3427), остальные — :func:`pick_template` со штрафом за прошлые сеты и предыдущие треки;
    ``salt`` — :func:`plan_salt`."""
    recent = [t for t in recent_values(history, "template") if t]
    out = []
    for no, energy in enumerate(energies, 1):
        rows = [{"template": t} for t in out[::-1] + recent]
        out.append(style.opening_form if no == 1
                   else pick_template(style, energy, rows, random.Random(f"template:{seed}:{salt}:{no}")))
    return tuple(out)


class MaterialQueue:
    """Очередь материалов сета (:func:`plan_materials`), решаемая по требованию: :meth:`pick` трека ``no`` проверяет
    кандидатов по порядку треков 1..``no`` и запоминает решения — результат тот же, что у отбора всех треков сразу,
    но годность материалов треков 2+ считается при компоновке своего трека (в фоне), а не на пути запроса (M7,
    #3542: 8 партитур на Pi — 315 мс). ``salt`` seeded-плана перемешивает кандидаты до сортировки свежести (#3550);
    без соли сохраняется порядок профиля. ``on_reject(material_id, причина)`` — строка лога отказа в момент решения."""

    def __init__(self, materials: Sequence[str], history: Sequence[Mapping] = (), set_id: Optional[str] = None,
                 fit: Optional[Callable[[str, int], Optional[str]]] = None,
                 rejected: Optional[Dict[str, str]] = None,
                 on_reject: Optional[Callable[[str, str], None]] = None, salt: str = "") -> None:
        recent = recent_hooks(history, set_id, {m: m for m in materials})
        ids = list(dict.fromkeys(materials))
        if salt:
            random.Random(f"material:{salt}").shuffle(ids)
        self._queue = opening_order(ids, recent, last_opener(history, set_id))
        self._fit, self._rejected, self._on_reject = fit, rejected, on_reject
        self._picked: List[Optional[str]] = []
        self._lock = threading.Lock()

    def pick(self, no: int) -> Optional[str]:
        """Материал трека ``no`` (с 1); решения треков до него — тоже, по порядку."""
        with self._lock:
            while len(self._picked) < no:
                track_no, pick = len(self._picked) + 1, None
                while self._queue and pick is None:
                    reason = self._fit(self._queue[0], track_no) if self._fit is not None else None
                    if reason is None:
                        pick = self._queue[0]
                    else:
                        if self._rejected is not None:
                            self._rejected.setdefault(self._queue[0], reason)
                        if self._on_reject is not None:
                            self._on_reject(self._queue[0], reason)
                    self._queue.pop(0)
                self._picked.append(pick)
            return self._picked[no - 1]


def plan_materials(materials: Sequence[str], n_tracks: int, history: Sequence[Mapping] = (),
                   set_id: Optional[str] = None, fit: Optional[Callable[[str, int], Optional[str]]] = None,
                   rejected: Optional[Dict[str, str]] = None) -> Tuple[Optional[str], ...]:
    """Материалы партитур первых треков сета (ADR-0154 §3.5): трек 1 — материал №1 темы, следующие — по одному
    следующему, пока материалы не кончились (дальше — хуки темы, ``None``). Очередь — та же, что у хуков первого
    трека (:func:`diversity.opening_order`, #3399/#3495): звучавший в последних ``HOOK_FRESH_SETS`` сетах — после
    свежих, открывший прошлый сет — последним; в истории материал записан как ``melody_name`` (``Hook.source``).

    ``fit(material_id, track_no)`` — причина негодности материала для трека или ``None`` (#3500; критерий —
    ``hook.material_unfit``, тот же ``from_material``, что у ``compose``): негодный выбывает из очереди сета, порядок
    очереди сохраняется — свежесть считается по годным. Выбывает навсегда: отказ почти не зависит от тоники трека
    (мотив, размер, ``key_fit`` — нет; только перенос октавой), а перепроверка отвергнутых на каждом треке стоила
    ×треки (замер на роботе 159 мс вместо ≤ 50, M7); назначенный треку материал проверен на тонике именно этого
    трека. Причина — в ``rejected`` (вызывающий пишет её в лог); ``fit=None`` — без отбора."""
    if not materials:
        return (None,) * n_tracks
    queue = MaterialQueue(materials, history, set_id, fit, rejected)
    return tuple(queue.pick(no) for no in range(1, n_tracks + 1))


def _material_fit(materials: Mapping[str, object], window: kn.Style, bpm: int, profile: ThemeProfile,
                  references: Sequence[str] = (), key_named: bool = False) -> Callable[[str, int], Optional[str]]:
    """``fit`` для :func:`plan_materials`: ``hook.material_unfit`` с темпом сета, тоникой трека (``key_named`` — одной
    на сет), коридором хука окна и RTTTL-эталонами темы ``references`` — как в ``compose._from_material`` (#3542:
    материал без главного мотива эталона уступает трек следующему годному, а не RTTTL-хуку). Материал не читается
    (``materials`` не отдал) — это тоже причина."""
    from .arrange.compose import hook_register  # compose импортирует set_plan — импорт здесь, не наверху
    from .arrange.hook import material_unfit, motif_references
    register = hook_register(window)
    refs = motif_references(profile.theme, references)

    def fit(material_id: str, no: int) -> Optional[str]:
        try:
            material = materials[material_id]
        except (KeyError, OSError, ValueError) as exc:
            return f"не читается: {type(exc).__name__}: {exc}"
        root = (profile.root + (0 if key_named else root_shift(no))) % 12
        return material_unfit(material, bpm, root, profile.mode, register, refs)  # type: ignore[arg-type]

    return fit


def asked_key(profile: ThemeProfile, ask: SoundAsk) -> Optional[ThemeProfile]:
    """Профиль в тональности, названной человеком, — в ладу, который стиль играет (:meth:`SoundAsk.key_in`); не
    названа — ``None``."""
    key = ask.key_in(kn.STYLES[profile.style].modes)
    return None if key is None else replace(profile, root=key[0], mode=key[1])


def _picked(queue: Optional[MaterialQueue], n_tracks: int, lazy: bool) -> List[Optional[str]]:
    """Материалы треков плана; ``lazy`` — решён только материал трека 1, остальные — :meth:`SetPlan.material`."""
    if queue is None:
        return [None] * n_tracks
    return [queue.pick(no) if no == 1 or not lazy else None for no in range(1, n_tracks + 1)]


def seeded_plan(profile: ThemeProfile, seed: int, n_tracks: int = DEFAULT_TRACKS, set_id: str = "v2",
                history: Sequence[Mapping] = (), genre: Optional[str] = None,
                materials: Optional[Mapping[str, object]] = None,
                rejected: Optional[Dict[str, str]] = None, references: Sequence[str] = (),
                lazy_materials: bool = False, on_reject: Optional[Callable[[str, str], None]] = None,
                ask: SoundAsk = SoundAsk()) -> SetPlan:
    """План сета мгновенно, без сети и LLM: детерминирован по ``(profile, seed, history)``; ``history`` — строки
    ``music_history`` (свежие первыми). ``n_tracks`` — длина сета: треков в плане столько, сколько сыграет сет.
    ``genre`` — окно, заданное явно (тема, оператор); ``None`` — :func:`pick_genre`. ``materials`` —
    ``{material_id: ScoreMaterial}`` для отбора годных (#3500, :func:`plan_materials`); нет — без отбора;
    ``rejected`` получает ``{material_id: причина}`` негодных; ``references`` — RTTTL ``profile.theme_hooks``
    (эталоны главного мотива, как у ``compose``). ``lazy_materials`` — синхронно решается только материал трека 1,
    остальные — :meth:`SetPlan.material` при компоновке (M7, #3542); ``on_reject`` — лог отказа в момент решения.
    ``ask`` — темп и тональность, названные человеком: они важнее выбора сидом (#3845)."""
    named = asked_key(profile, ask)
    profile = named or replace(profile, root=set_root(profile, seed, history))
    salt = plan_salt(profile)
    base = kn.STYLES[profile.style]
    genre = pick_genre(base, history, random.Random(f"genre:{seed}:{salt}"), ask.bpm) if genre is None else genre
    window = kn.genre_style(base, genre)
    row = kn.THEMES.get(profile.row) if profile.row else None
    bpm = ask.bpm or plan_bpm(base.genre_windows[genre], seed, salt, row.bpm if row is not None else None,
                              recent_set_values(history, "bpm"))
    s_lo, s_hi = window.swing
    swing = round(s_lo + random.Random(f"plan:{seed}:{salt}").random() * (s_hi - s_lo), 3)
    n = max(1, n_tracks)
    kicks = plan_kicks(window, seed, salt, n, history)
    plans = [track_plan(no, n, named is not None) for no in range(1, n + 1)]
    forms = plan_templates(window, seed, salt, [p.energy for p in plans], history)
    fit = None if materials is None else _material_fit(materials, window, bpm, profile, references, named is not None)
    queue = (MaterialQueue(profile.materials, history, set_id, fit, rejected, on_reject, salt=f"{profile.style}:{seed}")
             if profile.materials else None)
    picked = _picked(queue, n, lazy_materials)
    tracks = tuple(replace(p, kick=kicks[p.no - 1], template=forms[p.no - 1], material=picked[p.no - 1])
                   for p in plans)
    timbre = pick_timbre(base, profile.row, history, random.Random(f"timbre:{seed}:{salt}"))
    return SetPlan(set_id, seed, profile, bpm, swing, tracks, genre, timbre, queue if lazy_materials else None,
                   key_named=named is not None)


__all__ = ["BPM_NEAR", "DEFAULT_TRACKS", "FIFTH", "MAX_TRACKS", "MaterialQueue", "SetPlan", "TONIC_MEMORY",
           "TRACK_SECONDS", "TrackPlan", "arc_energy", "asked_key", "pick_genre", "pick_kick",
           "pick_template", "pick_timbre", "plan_bpm", "plan_materials", "plan_kicks", "plan_salt", "plan_templates", "recent_genres", "recent_set_values", "root_shift", "seeded_plan",
           "set_root", "set_tracks", "track_energy", "track_plan"]
