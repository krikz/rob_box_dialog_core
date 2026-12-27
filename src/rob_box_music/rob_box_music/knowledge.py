"""Одна таблица знания аранжировщика v2 (ADR-0149 §2.1, §2.2; ADR-0148).

Лады, тоники, роли, палитра синтов и их свойства, коридоры регистров, потолки
уровней, стили аранжировщика (``STYLES``, ADR-0153). Остальные модули пакета только импортируют отсюда.

Значения перенесены из старого кода (ADR-0149 §9); старые таблицы удалены вместе
со старым путём (PR-13b), источник истины — этот модуль.
"""

from __future__ import annotations

import functools
import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

#: Тоники по высоте звука, индекс = pitch class 0..11 (``Root.default`` Renardo).
ROOTS: Tuple[str, ...] = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
CHROMATIC = "chromatic"

#: Интервалы ладов Renardo (``Scale.py``; источник — ``core/renardo_events.SCALES``).
SCALES: Mapping[str, Tuple[int, ...]] = {
    CHROMATIC: tuple(range(12)),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "major": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "harmonicMinor": (0, 2, 3, 5, 7, 8, 11),
    "majorPentatonic": (0, 2, 4, 7, 9),
    "minorPentatonic": (0, 3, 5, 7, 10),
}

#: Роли партий трека (ADR-0149 §3.1); ритмические — сетка, тональные — высоты.
#: ``toms`` (ADR-0153 S5, рок) — филл томами на стыке секций, файлом пака (``Style.drum_files``), слот лупа деки.
ROLES: Tuple[str, ...] = ("kick", "hats", "clap", "perc", "bass", "pad", "lead", "sample", "loop", "fx", "toms")
TONAL_ROLES: Tuple[str, ...] = ("bass", "pad", "lead")
#: Пульс трека (ADR-0157 §3.5, H1): в каждом такте дропа (вид ``drop*``, :func:`section_kind`) звучит хотя бы одна из
#: этих ролей (``clap`` — малый/клэп); вне брейка и окон блэнда (``break*``, ``intro*``, ``outro*``) пауза пульса — не
#: длиннее ``PULSE_GAP_MAX_BEATS`` долей. Проверяет ``model.validate``.
PULSE_ROLES: Tuple[str, ...] = ("kick", "clap", "bass")
PULSE_GAP_MAX_BEATS = 8
PULSE_GAP_FREE_KINDS: Tuple[str, ...] = ("break", "intro", "outro")
#: Сустейн длиннее 2 тактов (ADR-0157 H6) — только у пэда (``held``, педаль build); у лида — ``HOLD_LAST_BEATS``.
LONG_SUS_BEATS = 8.0
LONG_SUS_ROLES: Tuple[str, ...] = ("pad",)

#: Коридоры регистров MIDI (I13): бас < пэд < лид ≤ 88 (``harmonize.BASS_MIDI_FLOOR``,
#: ``rtttl_compose._LEAD_MAX_CEILING``, ADR-0149 §3.5–§3.7).
#: Пэд: обычный низ — ``registers["pad"][0] + PAD_WIDEN``; коридор пэда на ``PAD_WIDEN`` полутонов ниже. Под низким лидом
#: (верх пэда = низ лида − 3) окно 50..59 не содержит нот C и C#, и трезвучие с ними негде поставить; окно в 12 нот
#: (верх − 11) содержит каждый звук лада, поэтому пэд опускается ниже обычного низа только когда иначе не помещается
#: (``arrange.compose._pad_chords``), остальные треки звучат как раньше. 48 = C3 (бас клуба — до 52).
PAD_WIDEN = 2
_CLUB_REGISTERS: Mapping[str, Tuple[int, int]] = {"bass": (36, 52), "pad": (48, 70), "lead": (58, 84)}
LEAD_MAX_MIDI = 88
#: Хук темы в тональности трека (I12): доля длительности нот лида в ладу не ниже порога; хроматика — проходящие.
HOOK_KEY_FIT_MIN = 0.6
#: Хроматический подход баса — нота вне лада не длиннее этого, доли (ADR-0149 §3.5); стиль с walking-басом держит
#: свой потолок (``Style.approach_max_beats``: подход — целая доля, ADR-0153 §2.2).
APPROACH_MAX_BEATS = 0.5
#: Перевод размера материала в 4/4 клуба (ADR-0154 §3.6, #3517) — данные, не ветки кода: размер →
#: ``(долей клуба на такт материала, узлы)``. Узлы ``(доля в такте материала, доля в тактах клуба)`` от ``(0, 0)``
#: до ``(длина такта, конец музыки)`` задают кусочно-линейное отображение (``material.MeterMap``); хвост такта клуба
#: после конца музыки — пауза. Размеры одного пульса (4/4, 2/2; 2/4 — два такта в один 4/4) — во всех режимах.
_SAME_PULSE: Mapping[Tuple[int, int], tuple] = {(4, 4): (4.0, ((0, 0), (4, 4))), (2, 2): (4.0, ((0, 0), (4, 4))),
                                                (2, 4): (2.0, ((0, 0), (2, 2)))}
#: Группа из трёх восьмих (пунктирная четверть) → доля клуба, 16-е «2+1+1»: первая восьмая целиком, вторая и
#: третья — шестнадцатые (шаффл на прямой сетке).
_GROUP_211 = ((0, 0), (0.5, 0.5), (1.0, 0.75), (1.5, 1.0))
#: Две группы (такт 6/8) → полтакта клуба «3+3+2» шестнадцатых (тресильо): восьмые — шестнадцатыми, последняя
#: восьмая тянется на две шестнадцатых; вторая пунктирная доля встаёт на «и» первой доли (синкопа хабанеры).
_TRESILLO = ((0, 0), (2.5, 1.25), (3.0, 2.0))


def _tile(knots: tuple, times: int, src: float, dst: float) -> tuple:
    """Узлы группы, повторённые ``times`` раз подряд (группа ``src`` долей материала → ``dst`` долей клуба)."""
    return ((0, 0),) + tuple((k * src + a, k * dst + b) for k in range(times) for a, b in knots[1:])


METER_MODES: Mapping[str, Mapping[Tuple[int, int], tuple]] = {
    # Не переводить: материал в 3/4, 6/8, 3/8, 12/8 негоден в хук (``hook.material_unfit``).
    "unfit": dict(_SAME_PULSE),
    # В5 (б): такт 3/4 с начала такта 4/4, 4-я доля — пауза (6 долей музыки + 2 тишины под ×2 — хромает, #3517).
    "pause": {**_SAME_PULSE, (3, 4): (4.0, ((0, 0), (3, 3)))},
    # Растяжение ×4/3: такт в такт, доли 2 и 3 на 2⅓ и 3⅔ — квантование к 16-м даёт триольное ощущение.
    "stretch": {**_SAME_PULSE, (3, 4): (4.0, ((0, 0), (3, 4))), (6, 8): (4.0, ((0, 0), (3, 4))),
                (3, 8): (2.0, ((0, 0), (1.5, 2))), (12, 8): (8.0, ((0, 0), (6, 8)))},
    # Долгая первая доля «2+1+1» (вальс «в четыре»): 1-я доля 3/4 — половинная, 2-я и 3-я — на 3 и 4; сложные
    # размеры — пунктирная четверть = доля клуба, внутри «2+1+1» шестнадцатых. Всё остаётся на сетке 16-х.
    "long": {**_SAME_PULSE, (3, 4): (4.0, ((0, 0), (1, 2), (3, 4))), (6, 8): (2.0, _tile(_GROUP_211, 2, 1.5, 1)),
             (3, 8): (1.0, _GROUP_211), (12, 8): (4.0, _tile(_GROUP_211, 4, 1.5, 1))},
    # Долгая третья доля «1+1+2» (затакт тянется к следующей сильной): 3/4 — 3-я доля половинная; 6/8 и 12/8 —
    # тресильо «3+3+2»; 3/8 — третья восьмая на две шестнадцатых.
    "lift": {**_SAME_PULSE, (3, 4): (4.0, ((0, 0), (2, 2), (3, 4))), (6, 8): (2.0, _TRESILLO),
             (3, 8): (1.0, ((0, 0), (1.0, 0.5), (1.5, 1.0))), (12, 8): (4.0, _tile(_TRESILLO, 2, 3, 2))},
}
#: Режим перевода из :data:`METER_MODES`. ``"unfit"`` — пока Шифу не принял перевод на слух (#3517).
TRIPLE_METER_MODE = "unfit"

#: Ступени энергии трека в сете (ADR-0147): 1 — интро/спад, 5 — пик.
ENERGY_LEVELS: Tuple[int, ...] = (1, 2, 3, 4, 5)
#: Смещение громкости трека по энергии, дБ, ПОСЛЕ динамики мастер-шины (ADR-0147 §3.2; проводка — PR-7).
#: Источник для старого ``core/club_energy`` (там импорт отсюда, ADR-0149 §4.6 в).
ENERGY_TRIM_DB: Mapping[int, float] = {1: -9.0, 2: -6.0, 3: -4.0, 4: -2.0, 5: 0.0}
#: Волна энергии сета по номеру трека (ADR-0147 §3.4, ADR-0149 §4.6): трек 1 — превью/интро (2),
#: дальше период 5 «разгон → пик → спад»: 2 3 4 5 4 | 2 3 4 5 4 | …; последний трек сета — спад к ``ENERGY_WAVE[0]``.
ENERGY_WAVE: Tuple[int, ...] = (2, 3, 4, 5, 4)
#: Длина DJ-сета, треков, если человек не назвал число (решение Шифу 06.10: сет без конца дошёл до 53-го трека).
SET_TRACKS = 10
#: Самый длинный сет по просьбе человека («на два часа» зажимается сюда): ≈ 75 мин при ``SET_TRACK_SECONDS``.
SET_MAX_TRACKS = 60
#: Средняя длина трека сета, с: «сет на полчаса» → треки (живой прогон 06.10: 5–6 треков ≈ 7 мин).
SET_TRACK_SECONDS = 75
#: Межсетовая свежесть хуков (#3399, живой факт 07.10: одна фраза темы — popcorn/axelf первым в каждом сете): мелодия,
#: звучавшая в последних ``HOOK_FRESH_SETS`` сетах (любая её версия — общий контур начала), уходит в очереди хуков
#: за несыгранные — и на ПЕРВОМ треке; хук, открывший прошлый сет, открывает новый только когда других нет.
#: Три сета: тема из 8 находок (``rtttl.THEME_HOOKS``) расходуется за два сета по 3–4 трека, третий — уже по давности,
#: а пул (21) и жанр (30) держат три сета без повтора мелодии; сыгранное раньше — забыто, снова «свежее».
HOOK_FRESH_SETS = 3
#: Штраф хука с дефектами записи (#3580, ADR-0152): очередь хуков (``compose.hook_order``) сдвигает мелодию назад на
#: ``HOOK_DEFECT_PLACES · дефект`` мест; дефект 0..1 — доля нот-выбросов (скачок > октавы с возвратом за 1–2 ноты) и
#: нот короче 1/16 доли при темпе трека (``hook.hook_defect``). Чистая мелодия не сдвигается; «Celebrat» (0.3) — на ≈ 2.
HOOK_DEFECT_PLACES = 6.0
#: Версии одной мелодии внутри сета (#3497, живой сет 07.10: tetris, tetris_2 подряд): после трека с мелодией её версии
#: (общий ``rtttl.contour`` — ключ ``consensus_order`` и межсетовой свежести) не ставятся ещё ``HOOK_TUNE_GAP``
#: треков, пока есть другие мелодии; одна мелодия на всю тему — версии идут по очереди, иначе нечего ставить.
HOOK_TUNE_GAP = 2
#: Сколько треков прошлых сетов помнит память сетов (``SetMemory``): три полных сета с заранее собранным N+1.
HOOK_MEMORY_TRACKS = HOOK_FRESH_SETS * (SET_TRACKS + 1)
#: Настроение одиночного трека (``request_music.mood``, ADR-0149 §5.1) → энергия; перечисление тула — ключи.
MOOD_ENERGY: Mapping[str, int] = {"calm": 2, "groove": 3, "bright": 3, "playful": 3, "dark": 4, "epic": 5}
#: Плотность по энергии — составом ролей секций, а не множителями уровней (ADR-0149 §4.6 б): роли, которых
#: нет в треке такой энергии. Бочку и бас энергия не снимает (ADR-0147 §3.3).
ENERGY_THIN_ROLES: Mapping[int, Tuple[str, ...]] = {1: ("clap",), 2: ("clap",)}

#: Потолки уровней, дБ пика (К7). ``master_peak_db`` — потолок суммы одновременно
#: звучащих ролей секции; остальное — потолок одной роли. Стартовые значения
#: ADR-0149 §3.10 (эталон ``ref_dj_16k``: пик −9 дБFS), не замер: уточняет PR-7.
LEVEL_CEILINGS: Mapping[str, float] = {
    "master_peak_db": -3.0,
    "kick": -6.0, "bass": -8.0, "pad": -12.0, "lead": -10.0,
    "hats": -14.0, "clap": -10.0, "perc": -14.0, "sample": -10.0, "loop": -10.0, "fx": -14.0,
    "toms": -10.0,  # ADR-0153 S5: филл томами — как малый
}

#: Рисунки бочки, 16 шагов (``core/club_arranger.KICK_PATTERNS``).
KICK_PATTERNS: Mapping[str, str] = {
    "by_design": "X..X..X..(.X)X.....",
    "four_on_floor": "X...X...X...X...",
    "half_time": "X.........X.....",
    "breakbeat": "X.X.......X..X..",
    "outrun": "X...X...X...X..X",
    # ADR-0153 S4 (lo-fi): бочка на 1, «и» 2, «и» 3 — сетка восьмых (оффбит-восьмые качает свинг стиля); в build — 1 и «и» 3
    "boombap": "X.....X...X.....",
    "lazy": "X.........X.....",
    # ADR-0153 S5 (рок): 1, «и» 2, 3 — рок-бит (§3); 1, 3, «и» 3 — прямой; гранж — плюс «и» 4 (тяжелее); half — 1 и 3
    "rock": "X.....X.X.......",
    "rock_straight": "X.......X.X.....",
    "grunge": "X.....X.X.....X.",
}

BPM_RANGE = (60, 180)  # ``arranger.BPM_RANGE``: за пределами Renardo-тракт не принимает темп.


@dataclass(frozen=True)
class ThemeRow:
    """Строка закрытой таблицы тем (ADR-0149 §4.7): основы слов, окно темпа, лад плана, хуки темы.

    ``hooks`` — ``name`` мелодий ЛОКАЛЬНОЙ RTTTL-библиотеки (архив ``rtttl_melodies.jsonl.gz``):
    поиск по русским словам темы в латинском архиве не находит ничего (тема → хук 0/14, эпик #3312),
    поэтому тема указывает мелодии явно. Каждая годится в хук ``arrange.hook.from_rtttl``
    (``test_theme.py`` сверяет с архивом).
    """

    stems: Tuple[str, ...]
    bpm: Tuple[int, int]
    mode: str
    hooks: Tuple[str, ...]
    #: Хуки строки идут в общий пул тем без находок (``theme.HOOK_POOL``). ``False`` — праздничные и детские
    #: мелодии: только по своей теме, «интерстеллар» не получает «Happy Birthday» (#3455).
    pooled: bool = True
    #: Стиль сета темы, когда человек стиль не назвал (``dj_set(style=auto)``, ADR-0153 §4.2): ключ :data:`STYLES`;
    #: ``None`` — :data:`DEFAULT_STYLE`. Слова стиля в реплике важнее строки (``theme.style_for``).
    style: Optional[str] = None


#: Темы сета → материал. Порядок строк решает ничью по числу совпавших основ: «новогодний праздник» — зима, а не
#: «Happy Birthday», поэтому ``winter`` стоит до ``kids``. Одно «новый» — не зима («новый сет» играл Jingle Bells);
#: «новый год» двумя словами узнаёт ``theme.new_year_spans``.
THEMES: Mapping[str, ThemeRow] = {
    "space": ThemeRow(
        ("косм", "звёзд", "звезд", "галакт", "планет", "ракет", "луна", "марс", "space", "star"), (128, 132), "minor",
        ("starwars_6", "starwars_2", "the_x_files", "xfiles1", "startrek_3", "startrek_5",
         "deepspac", "spacecha", "doctorwh")),
    "cyber": ThemeRow(
        ("кибер", "робот", "матриц", "неон", "техно", "будущ", "cyber", "robot"), (134, 138), "phrygian",
        ("axelf_3", "axel_f", "robotroc", "robot", "popcorn", "popcorn_6", "aroundth"), style="synthwave"),
    "winter": ThemeRow(
        ("новогод", "зим", "рождеств", "ёлк", "елк", "снег", "мороз"), (128, 132), "major",
        ("jinglebe_6", "jinglebe_3", "lastchri_5", "haveyour"), pooled=False),
    "kids": ThemeRow(
        ("детск", "дети", "детей", "праздн", "рожден", "мульт", "игрушк", "kids"), (128, 132), "major",
        ("happybir", "chickend", "macarena", "yellowsu", "teletubb", "bobthebu", "spongebo", "flintsto_2",
         "barbiegi"), pooled=False, style="chiptune"),
    "slavic": ThemeRow(
        ("славян", "русск", "народн", "калинк", "балалайк", "деревен", "казач"), (130, 136), "minor",
        ("kalinkav", "kalinkav_2", "tetris", "tetris_2")),
}
#: Хуки без темы (тема не из таблицы): узнаваемые мелодии, тоже из локальной библиотеки. #6884: «Around the World» —
#: запись ``aroundth`` (риф вступления, 125 bpm, дефект хука 0), а не ``aroundth_3`` (200 bpm, половина нот короче
#: шага сетки в темпе трека — ``hook.hook_defect`` 0.50 при 120–136 bpm; Штурман, разбор архива 22.12).
DEFAULT_HOOKS: Tuple[str, ...] = ("tetris", "axelf_3", "popcorn", "macarena", "nokiatun_2", "aroundth", "robot")

#: Слова просьбы и темы, которые не называют мелодию (#3399: «вечеринка по темам терминатора» искала
#: «по»/«темам» и находила мусор). Сверка — по основе слова (``engine.search.stem``): падежи не перечисляются.
#: Английские — только служебные: «Theme», «Music», «Dj» — названия записей архива.
SEARCH_STOPWORDS: Tuple[str, ...] = (
    "вечеринка", "тусовка", "дискотека", "сет", "тема", "по", "для", "любители", "любитель", "играем", "играть",
    "сыграй", "поиграй", "давай", "включи", "включай", "поставь", "запусти", "хочу", "хотим", "мне", "нам", "нас",
    "диджей", "диджейский", "музыка", "музыкальный", "трек", "мелодия", "песня", "песенка", "про", "на", "в", "во",
    "и", "с", "со", "у", "о", "об", "от", "из", "к", "ко", "за", "как", "стиль", "стиле", "жанр", "ну", "а", "это",
    "этот", "эта", "сегодня", "будет", "будем", "пожалуйста", "робби", "чтобы", "чтоб", "типа", "вайб",
    # обрамление темы-перечисления 06.10 («мегасет для игроков из RTTTL-мелодий разных игр — …, Dendy и другие,
    # чтобы не повторяться»): части из этих слов не ищутся и не попадают в «не найдено»
    "мегасет", "мега", "игра", "игры", "игр", "игрок", "игроки", "игроков", "разных", "разные", "другие", "другое",
    "прочие", "повторяться", "rtttl", "пати", "чиптюн",
    # стиль и формат сета, а не мелодия (живой сет 06.10 «ретро 8-бит: Mario, Tetris, …» искал «8» и играл
    # «1812 Overture»): жанр без композитора, «ретро», публика. Цифра+«бит» — :data:`SEARCH_STYLE_PATTERNS`
    "ретро", "retro", "chiptune", "классика", "классический", "классическая", "classic", "classical", "геймер",
    "геймеры", "gamer", "gamers",
    # оценка, а не название (07.10 «играй мелодии из топовых фильмов» искал «топовых»)
    "топ", "топовый", "топовые", "топовых", "лучшие", "лучших", "популярные", "популярных", "известные", "известных",
    "мелодии", "мелодий",
    "the", "of", "a", "an", "and", "in", "on", "for", "to", "with", "from", "at", "by", "de", "la", "le", "du", "des",
)
#: Жанр словами темы → метка каталога RTTTL (``tags`` записи): «классическая музыка» — отдельная часть темы, а не
#: стоп-слово (живой сет 06.10 «денди и классическая музыка» играл только игры). Ключ — начало слова темы.
#: «кино», «фильмов», «movie» → метка ``movie`` (190 записей архива: Batman, Titanic, Rocky, Terminator; 07.10
#: «вечеринка любителей кино, играй мелодии из топовых фильмов» искала фразы целиком и играла случайный пул).
GENRE_TAGS: Mapping[str, str] = {
    "классик": "classical", "классическ": "classical", "classic": "classical",
    "кино": "movie", "фильм": "movie", "кинофильм": "movie", "movie": "movie", "film": "movie",
}
#: Метка жанра каталога → жанры PDMX в колонке ``score_index.genres`` (через «-»: ``classical-soundtrack``): по ним
#: часть темы из одного жанра ищет партитуры (#3512; «музыка из фильмов» → ``soundtrack``, 1132+263 партитуры 07.10).
SCORE_GENRES: Mapping[str, Tuple[str, ...]] = {"classical": ("classical",), "movie": ("soundtrack",)}
#: Слова при жанре, не называющие мелодию («classical music», «классической музыки»; «Music» — ещё и название записи
#: архива, поэтому не стоп-слово поиска вообще). В теме из слов реплики остаются при слове жанра
#: (``engine.theme_grounding``: «денди и классической музыки»).
GENRE_FILLER: Tuple[str, ...] = ("music", "музыка", "музыки", "музыку", "музыкой", "музыке")
#: Записи, которые метка каталога относит к жанру зря (имя исполнителя содержит «Bach»/«Strauss» и т. п.).
GENRE_NOT: Mapping[str, Tuple[str, ...]] = {
    "classical": ("raindrop", "bachelor", "mudianto", "mundaint", "mundiant", "mundiant_2", "gravelpi", "gravelpi_2",
                  "travelti", "starspla"),
}
#: Записи жанра, у которых в каталоге нет метки («1812 Overture» — самая узнаваемая классика архива).
GENRE_EXTRA: Mapping[str, Tuple[str, ...]] = {"classical": ("1812over", "1812over_2")}
#: Стиль и формат сета словами с цифрой — вырезаются из запроса до разбора на слова (``engine.search.terms``):
#: «8-бит», «8 бит», «8-битный», «16-bit», «8bit». Цифра из них искала «8» в «1812 Overture» и «Sk8er Boi» (06.10).
#: Те же слова ВЫБИРАЮТ стиль (ADR-0153 S2): регекс → ключ :data:`STYLES` (``theme.match_style_text``); темой они
#: не становятся по-прежнему. Слова стиля без цифры — :data:`STYLE_WORDS`.
STYLE_PATTERNS: Mapping[str, str] = {
    r"\b\d+\s*-?\s*(?:бит|bit)\w*": "chiptune",
    # ADR-0153 S3: «драм-н-бейс», «драм энд бейс», «drum and bass» (STT пишет и словами врозь), «брейк бит».
    r"(?<!\w)(?:драм|drum)\s*-?\s*(?:(?:н|эн|энд|and|n|и)\s*-?\s*)?(?:бейс|бэйс|bass)\w*": "dnb",
    r"(?<!\w)(?:брейк|break)\s*-?\s*(?:бит|beat)\w*": "breaks",
    # ADR-0153 S4: «лоу-фай», «лоу фай», «lo-fi», «lo fi» (STT пишет и через дефис, и врозь).
    r"(?<!\w)(?:лоу|ло|lo)\s*-?\s*(?:фай|fi)(?!\w)": "lofi",
    # ADR-0153 S5: «рок», «рока/року/роком/роке», «рок-н-ролл», «рок энд ролл», «хард-рок», «rock», «rock'n'roll»,
    # «hard rock» — слово целиком: «роковой», «рокки», «рокот», «rocket», «rocky» — не стиль.
    r"(?<!\w)(?:(?:хард|hard)\s*-?\s*)?(?:рок(?:а|у|ом|е)?|rock)"
    r"(?:\s*-?\s*'?(?:н|эн|энд|and|n)'?\s*-?\s*(?:ролл|roll)\w*)?(?!\w)": "rock",
}
SEARCH_STYLE_PATTERNS: Tuple[str, ...] = tuple(STYLE_PATTERNS)


@dataclass(frozen=True)
class SynthTraits:
    """Свойства SynthDef: ``tail`` — held|fixed|short, ``register`` — роль, ``tail_note`` — текст."""

    tail: str
    register: str
    tail_note: str

    @property
    def long_release(self) -> bool:
        return self.tail != "short"


#: Синт с фильтром, чей срез растёт с высотой ноты и уходит за Найквист 8 кГц (выход 16 кГц): выше этой ноты фильтр
#: неустойчив. Значение — старшая нота (MIDI), при которой срез ещё ≤ 7.9 кГц. ``cs80lead`` (renardo_lib):
#: ``LPF.ar(osc, fenv·freq·12 + 100)`` — сам SynthDef пишет «keep ffreq below nyquist»; 7900/12 = 658 Гц ≈ MIDI 76, коридор
#: лида — до 84. Робот 07.10 (ADR-0153 S2, synthwave): оба трека с ``cs80lead`` — серии цифрового нуля до 6.6 с и доля
#: энергии выше 4.5 кГц до 0.9 (у клуба 0.007); 4 трека без него — чисто. Остальные синты палитры с фильтром от ``freq``
#: (замер по .scd на роботе, #3502): ``brass`` ``Resonz(freq·5)`` → 1580 Гц = MIDI 91; ``supersawlead`` ``baseFreq·4`` → 95;
#: ``strangerarp`` ``·3.5`` → 100; у остальных (``imperialbrass``/``strangerbrass``/``marchstrings``/``warmpad``/
#: ``strangerpulsepad``/``retrobass``, ``·2…3.2``) предел ≥ MIDI 106, у ``tb303`` срез ограничен ``clip(…, 7200)`` — вне
#: коридоров ролей. Одно место применения — ``arrange.mix.role_palette``: синт не берётся в роль, чей коридор
#: (``Style.registers``) выше предела; никакого ``if style``.
NYQUIST_MAX_MIDI: Mapping[str, int] = {"cs80lead": 76, "brass": 91, "supersawlead": 95, "strangerarp": 100,
                                       # #6884 Б3: резонаторы ``DynKlank`` до 11.87·freq → 665 Гц ≈ MIDI 88
                                       "steeldrum": 88}


@dataclass(frozen=True)
class LeadClarity:
    """Читаемость синта темой — замер ``scripts/music/loudness_nrt_v2.py --clarity`` (NRT 16 кГц, моно-сумма L+R,
    132 BPM, ``amp`` цели роли лида): ``attack_ms`` — от начала ноты до пик − 3 дБ; ``tail_ms`` — от конца ``sus``
    восьмой до пик − 30 дБ (1588 — не затух за окно 1.8 с); ``purity`` — доля энергии долгой ноты в ±15 ц от сетки
    ``k·f0/2`` (хорус и шумовой синт её размазывают); ``bright_share`` — доля энергии 1–4 кГц на теме «В пещере горного
    короля» (присутствие над пэдом и басом)."""

    attack_ms: float
    tail_ms: float
    purity: float
    bright_share: float


#: Замер 24.12 (rob_box_project#6884, образ голоса Lyrical amd64, аргументы ноты — как шлёт Renardo, см.
#: :data:`LAYER_MEASURED_DB`); против замеров 07.10 и 22.12 пороги перешёл один ``epiano``: было — атака 50 мс, хвост
#: 148 мс, доля 1–4 кГц 0.09, стало — 25 мс, без хвоста, 0.255; в семьи он не добавлен.
#: Почему тема у первых трёх стилей «какофония, сильное эхо, размазана» (отзыв Шифу 07.10 о «Горном короле»):
#: ``supersawlead``/``strangerarp``/``strangerbrass``/``imperialbrass`` — ``Env.adsr`` без ``gate``: огибающая не
#: отпускается, нота держится до ``sus·8`` ``startSound`` — восьмые ложатся друг на друга облаком (хвост ≥ 1.6 с);
#: у ``supersawlead`` ещё 5 голосов ±1.5 % (±26 ц, чистота 0.53). ``hoover`` — 18 пил ±3.5 % (±60 ц) с задержками
#: 0–10 мс (чистота 0.25: флэнжер-хорус). ``rave`` — ``Gendy1`` между ``freq`` и ``2·freq`` (высоты нет, 0.16).
#: ``kalimba`` — релиз 2.5–3.5 с; ``rhpiano`` — тусклый (0.031). Пэды на том же уровне — доля 1–4 кГц ≤ 0.123
#: (``saw`` арпеджио), ``sinepad`` 0.0, ``warmpad`` 0.023, ``strings`` 0.043.
#: Не прошли 24.12 ``organ``/``organ2``/``eoboe``/``soprano``/``flute``/``ecello``/``tubularbell``/``bell``/``creep``.
#: Не прошли 22.12, ещё с аргументами SynthDef: ``fmrhodes``/``harp``/``nylon``/``xylophone``/колокола (хвост
#: 230–1590 мс), ``moogpluck``/``mpluck``/``ssaw``/``rlead``/``chipsy``/``star`` (чистота < 0.8), ``sine``/``vinsine``
#: (тусклые), органы ``borgan``/``donorgan`` (хвост), ``rsaw``/``linesaw``/``soft``/``glass`` (атака); ``sosbell`` не
#: компилируется; ``tworgan`` читаем, но тише цели лида.
LEAD_CLARITY: Mapping[str, LeadClarity] = {
    "pluck": LeadClarity(0.0, 62.7, 0.995, 0.303), "blip": LeadClarity(0.0, 0.0, 0.974, 0.484),
    "arpy": LeadClarity(5.0, 0.0, 0.827, 0.636), "brass": LeadClarity(10.0, 0.0, 1.0, 0.706),
    "orient": LeadClarity(5.0, 2.7, 0.976, 0.674), "keys": LeadClarity(5.0, 107.7, 0.988, 0.218),
    "saw": LeadClarity(5.0, 12.7, 1.0, 0.298), "pulse": LeadClarity(5.0, 12.7, 1.0, 0.136),
    "square": LeadClarity(10.0, 7.7, 1.0, 0.123), "varsaw": LeadClarity(65.0, 0.0, 0.972, 0.354),
    "viola": LeadClarity(0.0, 0.0, 0.0, 0.491), "karp": LeadClarity(0.0, 222.7, 0.752, 0.041),
    "marimba": LeadClarity(35.0, 362.7, 0.654, 0.128), "sitar": LeadClarity(5.0, 142.7, 0.165, 0.511),
    "epiano": LeadClarity(25.0, 0.0, 0.996, 0.255), "rhpiano": LeadClarity(5.0, 32.7, 0.994, 0.031),
    "kalimba": LeadClarity(5.0, 1357.7, 0.935, 0.022), "hoover": LeadClarity(10.0, 12.7, 0.246, 0.217),
    "cs80lead": LeadClarity(100.0, 12.7, 0.252, 0.076), "rave": LeadClarity(10.0, 2.7, 0.156, 0.586),
    "supersawlead": LeadClarity(0.0, 1587.7, 0.526, 0.293), "strangerarp": LeadClarity(0.0, 1587.7, 0.724, 0.254),
    "strangerbrass": LeadClarity(0.0, 1587.7, 0.989, 0.362), "imperialbrass": LeadClarity(0.0, 1587.7, 0.989, 0.363),
    "steeldrum": LeadClarity(25.0, 0.0, 0.881, 0.34), "rhodes": LeadClarity(5.0, 0.0, 0.999, 0.663),
    "triwave": LeadClarity(5.0, 12.7, 1.0, 0.799), "spark": LeadClarity(5.0, 92.7, 0.975, 0.208),
    # 27.12 (rob_box_project#7152): гусли нарочно звенят после доли, баян вступает мягко; в семьях стилей их нет
    "balalaika": LeadClarity(0.0, 37.7, 0.856, 0.375), "gusli": LeadClarity(0.0, 217.7, 0.985, 0.442),
    "bayan": LeadClarity(65.0, 57.7, 0.883, 0.453),
}
#: Пороги читаемости темы (ADR-0153 §2.4). Атака — щелчок ноты, а не нарастание; хвост — не длиннее 16-й при 132 BPM
#: (114 мс): восьмые темы не перекрываются; чистота — без хоруса-размазни; яркость — доля 1–4 кГц выше самого
#: яркого пэда (0.123) на том же уровне: тема слышна над подкладкой («инструмент яркий», Шифу 07.10).
THEME_ATTACK_MAX_MS = 30.0
THEME_TAIL_MAX_MS = 120.0
THEME_PURITY_MIN = 0.8
THEME_BRIGHT_MIN = 0.13
#: Роли, которые играют тему/хук (``arrange.compose._lead``: лид — всегда хук или мотив).
THEME_ROLES: Tuple[str, ...] = ("lead",)


def theme_lead_ok(synth: str) -> bool:
    """Синт читаемо играет тему: замерен (:data:`LEAD_CLARITY`) и проходит все пороги. Без замера — нет."""
    c = LEAD_CLARITY.get(synth)
    return c is not None and (c.attack_ms <= THEME_ATTACK_MAX_MS and c.tail_ms <= THEME_TAIL_MAX_MS
                              and c.purity >= THEME_PURITY_MIN and c.bright_share >= THEME_BRIGHT_MIN)


#: Читаемые лиды темы — одно место правила (применяет ``arrange.mix.role_palette``).
THEME_LEAD_OK: frozenset = frozenset(s for s in LEAD_CLARITY if theme_lead_ok(s))

#: Свойства синтов (``core/synth_traits.SYNTH_TRAITS``; без поля ``source`` — оно в старом файле).
SYNTH_TRAITS: Mapping[str, SynthTraits] = {
    "imperialbrass": SynthTraits("held", "lead", "≈1.5 с"),
    "supersawlead": SynthTraits("held", "lead", ""),
    "strangerbrass": SynthTraits("held", "lead", ""),
    "strangerarp": SynthTraits("held", "lead", ""),
    "marchstrings": SynthTraits("held", "pad", ""),
    "warmpad": SynthTraits("fixed", "pad", "1.2 с"),
    "strangerpulsepad": SynthTraits("fixed", "pad", "1.6 с"),
    "retrobass": SynthTraits("short", "bass", ""),
    "brass": SynthTraits("short", "lead", ""),
    "organ": SynthTraits("short", "lead", ""),
    "tb303": SynthTraits("short", "bass", ""),
}

#: Палитра синтов роли: пул сида (``club_arranger.ROLE_SYNTHS``) + явные тембры темы
#: (``club_timbre.TIMBRE_EXTRAS``). Первый — эталонный. ADR-0152 PR-6: лиды ``rhpiano``, ``kalimba``, ``hoover``,
#: ``keys``, ``cs80lead`` и басы ``jbass``, ``wobblebass``, ``subbass`` — замер #3430 (громкость и полосы), прелоад
#: робота (``sclang_robot_2026-09-23.log``: «SynthDef in scsynth»), досылка ``CRITICAL_SYNTHS``.
SYNTH_PALETTE: Mapping[str, Tuple[str, ...]] = {
    "lead": ("pluck", "blip", "arpy", "karp", "marimba", "sitar", "epiano", "brass", "orient", "viola",
             "rhpiano", "kalimba", "hoover", "keys", "cs80lead",
             # ADR-0153 S1: лиды стиля ``rave`` (замер #3430, досылка ``CRITICAL_SYNTHS``).
             "rave", "supersawlead",
             # ADR-0153 S2: лиды synthwave/chiptune (замер #3430/#3422, досылка ``CRITICAL_SYNTHS``).
             "strangerarp", "saw", "pulse", "varsaw",
             # rob_box_project#6884 Б3: стил-пэн «яркой» семьи (замер громкости 05.10 — :data:`LAYER_MEASURED_DB`,
             # читаемость 22.12 — :data:`LEAD_CLARITY`; досылка ``CRITICAL_SYNTHS`` робота)
             "steeldrum",
             # #6884 Б3, второй заход (громкость и читаемость 22.12; досылка ``CRITICAL_SYNTHS`` робота)
             "rhodes", "triwave", "spark",
             # rob_box_project#7152: русские народные — только по просьбе «на балалайке» (:data:`INSTRUMENTS`), в семьях
             # стилей их нет. Синты робота, NRT-замер 27.12
             "balalaika", "gusli", "bayan"),
    "bass": ("bass", "retrobass", "dub", "jbass", "wobblebass", "subbass", "tb303",
             # ADR-0153 S2: 8-битный бас chiptune (``octave8``)
             "pulse",
             # #6884: пила через фильтр — бас synthwave (замер 24.12; досылка ``CRITICAL_SYNTHS`` робота)
             "wsawbass"),
    "pad": ("sinepad", "warmpad", "space", "ambi", "strangerpulsepad", "strings",
            # ADR-0153 S2: арпеджио и стэбы synthwave/chiptune (замер 07.10 в рамке пэда)
            "pulse", "square", "blip", "saw",
            # #3557: клавиши lo-fi (Rhodes) — замер 13.10 в рамке пэда (:data:`LAYER_MEASURED_DB`)
            "rhpiano"),
}

#: Рисунок хэтов/клэпа — это сэмпл-плееры ``play``; синт ударных один.
PLAY_SYNTH = "play"

#: Символ сэмпла ``play()`` ударной роли (Renardo: X — бочка, - — хэт, * — клэп, o — малый).
#: ``toms`` звучит только файлом пака (ADR-0153 S5); символ ``m`` (томы дефолтного пака) — для полноты таблицы.
DRUM_SYMBOLS: Mapping[str, str] = {"kick": "X", "hats": "-", "clap": "*", "perc": "o", "toms": "m"}

#: Слоты плееров деки (ADR-0149 §3.2): три ударных, три тональных и два сэмпловых — ``sample`` и ``fx`` (PR-3d;
#: ``c1/c2``, ``e1/e2`` санитайзер v1 не переставляет: он ловит только ``[dpsl]N``). На роботе 01.10 звучат и
#: ``d4..p6``, и ``a1..b3`` (PR-2); дека B — ``a1..b3``, потому что ``d4..p6`` санитайзер v1 ещё
#: переставляет в ``d1..p3`` (#1804), а v2 и v1 пока делят один Renardo.
DECK_SLOTS: Mapping[str, Tuple[str, ...]] = {
    "A": ("d1", "d2", "d3", "p1", "p2", "p3", "c1", "c2", "c3"),
    "B": ("a1", "a2", "a3", "b1", "b2", "b3", "e1", "e2", "e3"),
}

#: Акцент шага сетки 0..3 → множитель ``amplify`` (ADR-0149 §3.4: сильные доли громче).
ACCENT_AMPLIFY: Tuple[float, ...] = (0.4, 0.6, 0.8, 1.0)


# --- Каркасы ударных и каталог сэмплов DJ_Dave (ADR-0149 §3.4, §3.11, §8.1; PR-3d) -------------------

#: Каркас ударных поверх бочки и клэпа (бочку решает стиль, клэп — бэкбит 2/4): рисунки такта по 16 шагов.
#: ``X``/``x`` — удар с акцентом 3/2, ``g`` — гоуст (акцент 0; на нечётной 16-й его качает свинг сета),
#: ``.`` — пауза. ``perc`` — где бьёт слой одиночных сэмплов (``SampleInfo.role == "perc"``).
#: Ось разнообразия «каркас» (I17, A13): два трека подряд с одним каркасом не играют.
#: Стерео хэтов (PR-9) меняет сторону на каждом ударе: акценты делятся поровну между сторонами, либо ударов
#: нечётно (тогда сторона удара меняется через проход) — баланс L/R по энергии 0 (``test_diversity``).
_CLUB_KITS: Mapping[str, Mapping[str, str]] = {
    "offbeat": {"hats": "..X...xg..X...xg", "perc": "...x.......x..x."},
    "sixteenths": {"hats": "ggXgggxgggXgggx.", "perc": ".......x.......x"},
    "open": {"hats": "..X..gX...X..gX.", "perc": ".x.....x.x....x."},
    "shuffle": {"hats": "..X.g.xg..X.g.x.", "perc": "......x.......x."},
    "ride": {"hats": "x.Xgx.X.x.Xgx.X.", "perc": "...x..x....x...."},
}
#: psr DJ_Dave: список из её кода «Array» — ``s("psr:[2|5|6|7|8|9|10|11|12|16|24|25|28|29]")``.
DAVE_PSR: Tuple[str, ...] = tuple(f"dirt_psr_{n:02d}" for n in (2, 5, 6, 7, 8, 9, 10, 11, 12, 16, 24, 25, 28, 29))

#: Каталог DJ_Dave — данные (перенесены из ``rob_box_mcp_tools/data``).
#: Файлы кладёт на хост Ресурсный пак (ADR-0125/0126, запись ``dj-dave-samples``) в ``/opt/rob_box/samples/<пак>``,
#: в контейнерах это корень сэмплов Renardo ``/root/.config/renardo/samples``.
_SAMPLE_DATA = json.loads((Path(__file__).resolve().parent / "data" / "sample_dave.json").read_text(encoding="utf-8"))
SAMPLE_PACK_DIR = str(_SAMPLE_DATA["pack_dir"])

#: Интервалы аккордов материала партитуры от примы (``material.CHORD_QUALITIES``, ADR-0154 §3.1).
CHORD_INTERVALS: Mapping[str, Tuple[int, ...]] = {
    "maj": (0, 4, 7), "min": (0, 3, 7), "dim": (0, 3, 6), "aug": (0, 4, 8), "sus": (0, 5, 7),
    "dom7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "min7": (0, 3, 7, 10), "other": (0,)}
#: Качество аккорда — данные (аудит 07.10 Ф2, #3530): аккорд трека — ступень лада + ключ :data:`CHORD_INTERVALS`
#: (``model.Chord.quality``), пэд и бас играют его тоны (:func:`chord_pitch_classes`). Диатоническое качество ступени —
#: трезвучие этой таблицы, совпавшее с терцовой стопкой лада (:func:`diatonic_quality`), а не своя копия по ладам.
TRIAD_QUALITIES: Tuple[str, ...] = ("maj", "min", "dim", "aug")
#: Качество аккорда автора, которое трек сохраняет (перенос в тональность трека — та же ступень и то же качество: V в
#: миноре остаётся мажорной, II# — мажорной, аудит П4); ``other`` (один звук) — диатоническое трезвучие ступени.
AUTHOR_QUALITIES: frozenset = frozenset(CHORD_INTERVALS) - {"other"}
#: Качества ступени на путях без аккорда автора (Витерби, педаль, каденция) СВЕРХ диатонического: лад → ступень →
#: качества; слот берёт то, что лучше покрывает звучащую мелодию (``arrange.harmony.qualify``), ничья —
#: диатоническое. Минор и дорийский — гармонический V (мажорная доминанта с вводным тоном): вводный тон мелодии не
#: звучит над натуральной VII (аудит П4).
DEGREE_QUALITIES: Mapping[str, Mapping[int, Tuple[str, ...]]] = {"minor": {4: ("maj",)}, "dorian": {4: ("maj",)}}


def diatonic_quality(mode: str, degree: int) -> str:
    """Качество трезвучия ступени ``degree`` семиступенного лада ``mode`` (ключ :data:`TRIAD_QUALITIES`)."""
    scale = SCALES[mode]
    shape = tuple((scale[(degree + k) % 7] - scale[degree]) % 12 for k in (2, 4))
    return next(q for q in TRIAD_QUALITIES if CHORD_INTERVALS[q][1:] == shape)


#: Расширения аккорда над септимой (``Style.chord_size`` 5 — нона, ADR-0153 S6) — терции лада, кроме этих интервалов
#: от примы: малая нона (b9) в тесном расположении пэда — полутон с примой; у минорных и мажорных септаккордов её не
#: берут (V7b9 минора — тоже: доминанта звучит септаккордом).
TENSION_AVOID: Tuple[int, ...] = (1,)


def chord_pitch_classes(root: int, mode: str, degree: int, quality: Optional[str] = None,
                        size: int = 3) -> Tuple[int, ...]:
    """Тоны аккорда ступени ``degree`` лада ``mode`` от тоники ``root``: (прима, терция, квинта[, септима]).

    ``quality`` — ключ :data:`CHORD_INTERVALS` (``None`` или пусто — терции лада, как диатонический аккорд). Тонов ``size``
    (``Style.chord_size``): септаккорд качества — свои 4 тона, трезвучие при ``size`` 4 — с септимой лада; ``size`` 5 —
    плюс нона лада, если она не из :data:`TENSION_AVOID` (тогда тонов 4)."""
    scale = SCALES[mode]
    base = root + scale[degree % len(scale)]
    if not quality:
        tones = [(root + scale[(degree + 2 * k) % len(scale)]) % 12 for k in range(min(size, 4))]
    else:
        tones = [(base + i) % 12 for i in CHORD_INTERVALS[quality][:size]]
        if len(tones) < size:
            tones.append((root + scale[(degree + 6) % len(scale)]) % 12)
    for k in range(4, size):  # расширения над септимой (нона, ``size`` 5 — джаз): терции лада без :data:`TENSION_AVOID`
        tone = (root + scale[(degree + 2 * k) % len(scale)]) % 12
        if (tone - base) % 12 not in TENSION_AVOID:
            tones.append(tone)
    return tuple(tones)


#: Переходы ступеней корпуса партитур (ADR-0154 §3.4, Н5/Н6) — данные, выученные офлайн
#: (``scripts/music/research/score_markov_harmony.py --write-table``; провенанс — в файле): лад ("major"/"minor") →
#: ``start`` — P(первая ступень), ``next`` — P(ступень b | ступень a), 7×7, строки в сумме 1.
_TRANSITIONS_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "progression_transitions.json").read_text(encoding="utf-8"))
PROGRESSION_TRANSITIONS: Mapping[str, Mapping[str, tuple]] = {
    mode: {"start": tuple(t["start"]), "next": tuple(tuple(row) for row in t["next"])}
    for mode, t in _TRANSITIONS_DATA["tables"].items()}
PROGRESSION_TRANSITIONS_PROVENANCE: Mapping[str, object] = _TRANSITIONS_DATA["provenance"]


@dataclass(frozen=True)
class HookHarmony:
    """Гармония под звучащую мелодию секции (аудит 07.10 Ф1, #3529; ADR-0154 §3.3–3.4): одна гармонизация —
    Витерби (``arrange.harmony.viterbi``) по ``PROGRESSION_TRANSITIONS`` с эмиссией «доля мелодии в тонах аккорда».

    ``slot_bars`` — гармонический ритм (аккорд на такт: потолок лучшей триады на такт 0.76 против 0.67 на 2 такта,
    аудит). ``melody_weight`` — вес эмиссии против log P перехода (аудит ``weights`` на 108 RTTTL-треках: 1 → 0.67,
    2 → 0.70, 4 → 0.74, 8 → 0.77; 1 из Н6 подобран под восстановление аккордов автора, а не под покрытие мелодии).
    ``strong_weight`` — во столько раз весомее длительность ноты, взятой на сильной доле (1 и 3 доли такта).
    ``b9_weight`` — штраф за долю (по тем же весам) нот сильных долей на полутон выше тона аккорда (малая нона —
    самое резкое неаккордовое созвучие; аудит: 82 % треков). ``hold_p`` — P(аккорд держится следующий слот):
    таблица корпуса — переходы между РАЗНЫМИ аккордами (I→I 0.007), гармонический ритм у неё не выучен, поэтому
    удержание — отдельное число (подобрано на матрице аудита 1200 треков, не на корпусе). ``style_bonus`` — к
    log P перехода, который есть в петлях ``Style.progressions`` (лицо стиля как априорный бонус, а не шаблон поверх
    мелодии). Числа меняются здесь и только здесь."""

    slot_bars: int = 1
    melody_weight: float = 4.0
    strong_weight: float = 2.0
    b9_weight: float = 3.0
    hold_p: float = 0.25
    style_bonus: float = 0.5


HOOK_HARMONY = HookHarmony()
#: Гармония секций со своим правилом (вид секции → правило). Build и break своего правила больше нет (#6883 Г6): хук в
#: них звучит целыми фразами, и гармония — петля хука по фразам (``arrange.hook.phrases``); педаль build и брейк
#: слотами по 2 такта брали тонику на всю секцию (ревью аранжировщика 22.12: до 17 тактов одного аккорда подряд).
#: :data:`CHANGES` — смены темы (ADR-0153 S6, соло джаза): секция идёт по аккордам темы целиком (нет темы — петли хука)
#: с начала, её последние такты — каденция стиля (``Style.cadence``); мелодию секции строит солист по этим аккордам.
CHANGES = -1
SECTION_HARMONY: Mapping[str, int] = {"solo": CHANGES}
#: Уменьшённое трезвучие Витерби берёт только вводное (прима на ``DIM_ROOT`` полутонов от тоники — vii° мажора) и
#: только перед разрешением в ``DIM_RESOLUTION`` (vii° → I); ii° минора, vi° дорийского, v° фригийского — нет;
#: последним в незамкнутой цепочке — нет (аудит П6: 12 % треков держали ум. 2 такта). Аккорд автора — как у автора.
DIM_ROOT = 11
DIM_RESOLUTION = 0
#: Тоны баса корпуса партитур (ADR-0154 §3.4, Н7) — данные, выученные офлайн
#: (``scripts/music/research/score_bass_tones.py --write-table``; провенанс — в файле): лад ("major"/"minor") →
#: доли ноты баса против аккорда ``root``/``third``/``fifth``/``other`` (в сумме 1) и ``approach_per_bar`` — подходов
#: полутоном к первой доле на такт. Политика баса из материала — ``arrange.bass.material_tones``.
_BASS_TONES_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "bass_tones.json").read_text(encoding="utf-8"))
BASS_TONE_RELATIONS: Tuple[str, ...] = ("root", "third", "fifth", "other")
BASS_TONES: Mapping[str, Mapping[str, float]] = {
    mode: {k: float(t[k]) for k in (*BASS_TONE_RELATIONS, "approach_per_bar")}
    for mode, t in _BASS_TONES_DATA["tables"].items()}
BASS_TONES_PROVENANCE: Mapping[str, object] = _BASS_TONES_DATA["provenance"]
#: Роли сэмпла: ``perc`` — удар по сетке каркаса, ``loop`` — луп, растянутый на ``beats`` долей, ``fx`` —
#: одиночный акцент на границе секции (пик в начале файла), ``riser`` — нарастание (пик в конце: tn1hit2, пик на
#: 81 % длины, замер 02.10), ``vox``/``bass``/``synth`` — тональные стемы, ``kick`` — бочки (бочку решает стиль),
#: ``break`` — ударный брейк пака (амен), нарезаемый по сетке 16-х (``arrange.samples.breakbeat_chop``, ADR-0153 S3),
#: ``snare``/``hat`` — удары кита пака (ADR-0153 S4: малый и хэт lo-fi, :data:`PACK_DRUMS`), ``tom``/``ride``/``crash``
#: — томы, райд и крэш рок-кита Muldjord (ADR-0153 S5), ``shaker``/``pedal`` — шейкер lo-fi и педаль хэта джаза
#: (rob_box_project#6884: в какой партии они звучат — :data:`DRUM_PART_ROLE`), ``texture`` — шумовая подложка всю длину
#: трека (треск/шипение пластинки lo-fi, #3557: :data:`PACK_TEXTURES`).
SAMPLE_ROLES: Tuple[str, ...] = ("perc", "loop", "fx", "riser", "vox", "bass", "synth", "kick", "break", "snare",
                                 "hat", "tom", "ride", "crash", "shaker", "pedal", "texture")
#: Края огибающей запуска файла синтом ``loop``, с: (атака, спад) — ВНУТРИ ``sus`` (патч ``loop.scd``, #3432).
#: Как у сэмплов Strudel DJ_Dave: удар с первого отсчёта (атака 2 мс не съедает щелчок psr), кусок ``chop``
#: кончается к следующему (``legato(1)``: спад 5 мс до начала следующего куска, без наложения). Штатный синт
#: Renardo 0.9.13 — 50 мс атаки и 50 мс спада ПОСЛЕ ``sus``: удар psr на 16-й (109 мс при 138 BPM) нарастал до
#: середины шага и наползал на следующий, а файл короче ``sus`` + 50 мс начинался заново (``PlayBuf(loop: 1)``).
SAMPLE_EDGE_S: Tuple[float, float] = (0.002, 0.005)

#: Частота scsynth (``start_supercollider.sh``: ``-S 16000`` — ReSpeaker UAC1.0). Сгенерированный трек (ADR-0158 §2.4)
#: играет из wav этой частоты, декодированного из mp3 кэша один раз: спайк PR-2 на Vision Pi — буфер mp3 44.1 кГц
#: стерео 240 с = 85 МБ и 0.41 с загрузки, wav 16 кГц стерео — 31 МБ и 0.10 с (контейнер scsynth — 512 МБ).
SC_SERVER_RATE_HZ = 16000
#: Каналы wav сгенерированного трека: синт ``loop`` читает буфер ``PlayBuf.ar(2, …)`` — моно-буфер он не сыграет.
AUDIO_CHANNELS = 2
#: Края огибающей сгенерированного трека внутри ``sus``, с: (атака, спад) — без щелчка на старте и на конце файла.
AUDIO_EDGE_S: Tuple[float, float] = (0.02, 1.0)
#: То же у петли, чей конец ведёт в начало (битбокс под рэп, #5542): края только от щелчка, спада в секунду нет.
AUDIO_SEAM_S: Tuple[float, float] = (0.003, 0.003)
#: Темп деки сгенерированного трека без ``bpm_nominal``: 60 — доля равна секунде.
AUDIO_DEFAULT_BPM = 60


@dataclass(frozen=True)
class SampleInfo:
    """Сэмпл пака: ``seconds``/``channels`` — ffprobe скачанного файла (30.09), ``peak_db``/``mean_db`` — ffmpeg
    volumedetect файла на роботе (02.10), ``path`` — от корня сэмплов, ``bpm`` — темп оригинала, ``key`` — (тоника,
    лад), если известна. Тональный сэмпл без ``key`` в трек не идёт."""

    name: str
    group: str
    role: str
    seconds: float
    channels: int
    path: str
    peak_db: float
    mean_db: float
    bpm: Optional[int] = None
    key: Optional[Tuple[int, str]] = None
    tonal: bool = False

    @property
    def loop_arg(self) -> str:
        """Аргумент ``loop()``: путь от папки лупов пака 0 (``spack=`` в Renardo — no-op, #2841)."""
        return f"../../{self.path}"

    @property
    def beats(self) -> Optional[int]:
        """Длина в долях при темпе оригинала (для ``beat_stretch``)."""
        return round(self.seconds * self.bpm / 60.0) if self.bpm else None


_SAMPLE_GROUP_ROLE = {
    "algorave_vocal": "vox", "algorave_beat": "loop", "algorave_fx": "fx", "array_vox": "vox",
    "array_bass": "bass", "array_synth": "synth",
}
_SAMPLE_ROLE_BY_NAME = {
    **dict.fromkeys(("array_perc_shaker", "array_perc_break"), "loop"),
    **dict.fromkeys(("array_perc_kick", "dirt_hh_hh3kick1", "dirt_hh_hh3kick2", "dirt_tech_tn1kick1",
                     "dirt_tech_tn1kick2"), "kick"),
    **dict.fromkeys(("dirt_hh_hh3crash", "dirt_hh_hh3hit1", "dirt_hh_hh3hit2", "dirt_hh_hh3hit3", "dirt_hh_hh3rerc1",
                     "dirt_hh_hh3rerc2", "dirt_tech_tn1crash", "dirt_tech_tn1hit1", "dirt_tech_tn1hit3",
                     "algorave_fx"), "fx"),
    "dirt_tech_tn1hit2": "riser",
}
_SAMPLE_TONAL = frozenset({"array_perc_guit1", "array_perc_guit2"})
#: Темп оригинала: Array (Lil Data) — 140, whatuneed — 128, spilltab — 100 (эталонные треки v1 удалены в #3614).
_SAMPLE_BPM = {"algorave_wun_beat": 128, "algorave_wun_noise": 128, "algorave_wun_vox": 128,
               "algorave_spilltab": 100}
#: spilltab в оригинале звучит в A# minor (эталон «By Design», ``root=10``).
_SAMPLE_KEY = {"algorave_spilltab": (10, "minor")}


def _sample_info(name: str, meta: Mapping[str, object]) -> SampleInfo:
    group = str(meta["group"])
    role = _SAMPLE_ROLE_BY_NAME.get(name) or _SAMPLE_GROUP_ROLE.get(group, "perc")
    return SampleInfo(
        name, group, role, float(meta["seconds"]), int(meta["channels"]), f"{SAMPLE_PACK_DIR}/{meta['path']}",
        float(meta["peak_db"]), float(meta["mean_db"]),
        _SAMPLE_BPM.get(name, 140 if name.startswith("array_") else None), _SAMPLE_KEY.get(name),
        role in ("vox", "bass", "synth") or name in _SAMPLE_TONAL)


#: Брейки ресурсного пака Sonic Pi (CC0; ADR-0153 §8 В3, решение Шифу 07.10; каталог ``data/sample_sonicpi.json``,
#: #3496): длина брейка в долях ОРИГИНАЛА — темп файла = доли·60/секунды (амен — такт 4/4 при 136.9 BPM, полный амен —
#: 4 такта при 140.0, ``loop_breakbeat`` — такт при 126.0; длины — каталог, доли — описание пака Sonic Pi). Уровень —
#: ``rms_db``/``peak_db`` каталога (soundfile по скачанным файлам 07.10), на 16 кГц робота не слушано. Брейк без строки
#: здесь в каталог v2 не идёт (темп неизвестен — ``rate`` под сет не посчитать).
PACK_BREAK_BEATS: Mapping[str, int] = {
    "sonicpi_loop_amen": 4, "sonicpi_loop_amen_full": 16, "sonicpi_loop_breakbeat": 4}
_SONICPI_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "sample_sonicpi.json").read_text(encoding="utf-8"))


def _pack_break(name: str, meta: Mapping[str, object], pack_dir: str) -> SampleInfo:
    seconds = float(meta["seconds"])
    return SampleInfo(name, str(meta["group"]), "break", seconds, int(meta["channels"]), f"{pack_dir}/{meta['path']}",
                      float(meta["peak_db"]), float(meta["rms_db"]), round(PACK_BREAK_BEATS[name] * 60.0 / seconds))


_MULDJORD_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "sample_muldjord.json").read_text(encoding="utf-8"))
#: Удары китов паков, которые играет v2 (ADR-0153 S4, lo-fi: мягкие бочка/малый/хэт; щёток в свободных паках нет).
#: Отбор — по файлам на роботе 08.10 (``soundfile``, полный диапазон 44.1 кГц): бочки — доля < 200 Гц ≥ 0.97
#: (``bd_jazz`` 0.997, ``drum_bass_soft`` 0.986, ``KdrumL_19`` 0.978); малые — тихие, середина ≥ 0.8
#: (``drum_snare_soft`` 0.81, ``Snare_40/43`` 0.97); хэты — с долей ниже 8 кГц: у ``drum_cymbal_closed``/``hat_tap``
#: выше 8 кГц 0.75–0.78 (на 16 кГц робота почти не слышны), у ``HihatClosed_16/18`` 0.42–0.44, у ``cymbal_pedal`` 0.49.
#: Уровень — ``rms_db`` каталога (по всему файлу с хвостом); на 16 кГц робота не слушано.
PACK_DRUMS: Tuple[str, ...] = (
    "sonicpi_bd_jazz", "sonicpi_drum_bass_soft", "muldjord_kdruml_19",
    "sonicpi_drum_snare_soft", "muldjord_snare_40", "muldjord_snare_43",
    "muldjord_hihatclosed_16", "muldjord_hihatclosed_18", "sonicpi_drum_cymbal_pedal",
    # ADR-0153 S5 (рок-кит Muldjord). Файлы на роботе 08.10 (``soundfile``, 44.1 кГц, моно-сумма, доли энергии):
    # бочки ``KdrumL_20``/``KdrumR_20``/``KdrumR_21`` < 200 Гц 0.976/0.989/0.987; томы ``Tom1_08``…``Tom4_09`` < 200 Гц
    # 0.87/0.69/0.74/0.64 (середина 0.29–0.51); райд ``RideR_07`` 2–8 кГц 0.51, > 8 кГц 0.13 (на 16 кГц робота слышен,
    # в отличие от хэтов с > 8 кГц 0.42–0.44); крэши ``CrashL_08``/``CrashR_07`` 2–8 кГц 0.72, > 8 кГц 0.13–0.14.
    "muldjord_kdruml_20", "muldjord_kdrumr_20", "muldjord_kdrumr_21",
    "muldjord_tom1_08", "muldjord_tom2_08", "muldjord_tom3_08", "muldjord_tom4_09",
    "muldjord_rider_07", "muldjord_crashl_08", "muldjord_crashr_07",
    # ADR-0153 S6 (джаз): второй райд того же кита — райд звучит весь трек, один файл приедается.
    "muldjord_rider_09",
    # #3550: киты электронных стилей (бочки — :data:`KICK_SOUNDS`, малый и хэты — ``Style.drum_files``), у стиля свои
    # файлы. Опись Vision Pi 08.10 (``soundfile``, моно-сумма, доли энергии ниже 8 кГц — полоса 16 кГц робота): хэты
    # с потерей выше 8 кГц ≤ 0.55 (``hat_zan`` 0.21, ``hat_noiz`` 0.27, ``hat_bdu`` 0.34, ``hat_zild`` 0.44,
    # ``hat_sci`` 0.51, ``hat_zap`` 0.53, ``hat_psych`` 0.55, ``perc_snap`` 0.09; ``elec_tick``/``elec_twip`` — 8-битные
    # щелчки 1–2 кГц, потери нет); малые — середина 150–2000 Гц 0.28–0.97. На 16 кГц робота не слушано.
    "sonicpi_bd_808", "sonicpi_bd_pure", "sonicpi_bd_chip", "sonicpi_bd_zum", "sonicpi_drum_heavy_kick",
    "sonicpi_bd_fat", "sonicpi_bd_tek", "sonicpi_bd_sone",
    # rob_box_project#6884 Б2: ещё шесть бочек Sonic Pi в пулы электронных стилей (:data:`KICK_SOUNDS`, sha1 сверены
    # с Sound Pi 22.12).
    "sonicpi_bd_gas", "sonicpi_bd_boom", "sonicpi_bd_ada", "sonicpi_drum_bass_hard", "sonicpi_bd_zome",
    "sonicpi_bd_klub",
    "sonicpi_sn_dub", "sonicpi_elec_snare", "sonicpi_sn_generic", "sonicpi_elec_lo_snare", "sonicpi_elec_hi_snare",
    "sonicpi_elec_pop", "sonicpi_drum_snare_hard", "sonicpi_sn_dolf", "sonicpi_sn_zome", "sonicpi_elec_mid_snare",
    "sonicpi_hat_zan", "sonicpi_hat_bdu", "sonicpi_hat_zild", "sonicpi_hat_sci", "sonicpi_elec_tick",
    "sonicpi_elec_twip", "sonicpi_hat_noiz", "sonicpi_hat_zap", "sonicpi_hat_psych", "sonicpi_perc_snap",
)
#: Роль удара кита, когда каталог пака зовёт файл иначе (``perc``): удар кита не идёт в psr-слой клуба
#: (``arrange.samples.perc_pool`` берёт роль ``perc``).
_PACK_DRUM_ROLE: Mapping[str, str] = {"sonicpi_elec_tick": "hat", "sonicpi_elec_twip": "hat",
                                      "sonicpi_perc_snap": "hat", "sonicpi_elec_pop": "snare"}


def _pack_drum(name: str) -> SampleInfo:
    data = _SONICPI_DATA if name.startswith("sonicpi_") else _MULDJORD_DATA
    meta = data["samples"][name]
    return SampleInfo(name, str(meta["group"]), _PACK_DRUM_ROLE.get(name, str(meta["role"])), float(meta["seconds"]),
                      int(meta["channels"]), f"{data['pack_dir']}/{meta['path']}", float(meta["peak_db"]),
                      float(meta["rms_db"]))


#: Шумовые подложки (роль ``texture``, #3557: «у лофи нет винила/дождя», судья 2/10 по текстуре) — файлы пака, звучат
#: как есть (темпа у шума нет). ``vinyl_hiss`` Sonic Pi (CC0, ADR-0153 В3): 8.0 с, ``rms_db`` −31.1; спектр файла
#: (13.10): < 150 Гц 0.58, 150–2000 Гц 0.37, 2–4.4 кГц 0.04 — «треск» почти весь — гул и середина. Дождя и треска
#: в паках нет (опись ``data/sample_*.json`` 13.10).
PACK_TEXTURES: Tuple[str, ...] = ("sonicpi_vinyl_hiss",)


def _pack_texture(name: str) -> SampleInfo:
    meta = _SONICPI_DATA["samples"][name]
    seconds = float(meta["seconds"])
    return SampleInfo(name, str(meta["group"]), "texture", seconds, int(meta["channels"]),
                      f"{_SONICPI_DATA['pack_dir']}/{meta['path']}", float(meta["peak_db"]), float(meta["rms_db"]))


#: Удары паков Renardo робота (``0_foxdot_default``, ``1_pitchglitch_samples``; rob_box_project#6884): по 3–6 хэтов и
#: клэпов/малых на стиль вместо двух. Отбор и замер — ``data/sample_renardo_drums.json`` (``_comment``): каталог
#: Штурмана по всем 4954 файлам Sound Pi + доли полос на 44.1 кГц (хэт — доля 2–8 кГц ≥ 0.4: выше 8 кГц робот теряет;
#: клэп/малый — середина 200–8000 Гц ≥ 0.6, без постоянной составляющей); уровень — ``rms_db`` звучащей части.
#: 24.12 — ещё 14 туда, где выбор был из одного-двух файлов: lo-fi (хэт и три шейкера), джаз (четыре райда и две
#: педали хэта; педаль — доля 500–8000 Гц ≥ 0.4), рок (четыре малых). На 16 кГц робота не слушано.
_RENARDO_DRUMS_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "sample_renardo_drums.json").read_text(encoding="utf-8"))
RENARDO_DRUMS: Tuple[str, ...] = tuple(_RENARDO_DRUMS_DATA["samples"])


def _renardo_drum(name: str) -> SampleInfo:
    meta = _RENARDO_DRUMS_DATA["samples"][name]
    return SampleInfo(name, str(meta["group"]), str(meta["role"]), float(meta["seconds"]), int(meta["channels"]),
                      str(meta["path"]), float(meta["peak_db"]), float(meta["rms_db"]))


#: Брейк-лупы паков Renardo робота (``1_pitchglitch_samples``, rob_box_project#6884 Б2): по 2 на breaks, dnb и lofi
#: сверх брейков Sonic Pi. Длина в долях (``beats``) — по сетке онсетов и бэкбиту малого (``data/sample_pack_breaks.json``,
#: ``_comment``); темп оригинала — ``beats``·60/``seconds``, целым, как у :data:`PACK_BREAK_BEATS`. На роботе не слушано.
_PACK_LOOPS_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "sample_pack_breaks.json").read_text(encoding="utf-8"))
PACK_LOOP_BREAKS: Tuple[str, ...] = tuple(_PACK_LOOPS_DATA["samples"])


def _pack_loop_break(name: str) -> SampleInfo:
    meta = _PACK_LOOPS_DATA["samples"][name]
    seconds = float(meta["seconds"])
    return SampleInfo(name, str(meta["group"]), "break", seconds, int(meta["channels"]), str(meta["path"]),
                      float(meta["peak_db"]), float(meta["rms_db"]), round(int(meta["beats"]) * 60.0 / seconds))


#: Роль файла удара → партия трека, в которой он звучит (``Style.drum_files``): райд и шейкер ведут сетку вместо хэта,
#: малый и педаль хэта (джаз: 2 и 4) стоят на бэкбите вместо клэпа.
DRUM_PART_ROLE: Mapping[str, str] = {
    "hat": "hats", "ride": "hats", "shaker": "hats", "clap": "clap", "snare": "clap", "pedal": "clap"}


def _drums_of(style: str, role: str) -> Tuple[str, ...]:
    """Удары :data:`RENARDO_DRUMS`, отобранные для стиля ``style`` в партию ``role`` (``hats`` или ``clap``,
    :data:`DRUM_PART_ROLE`), в порядке файла."""
    return tuple(n for n, m in _RENARDO_DRUMS_DATA["samples"].items()
                 if m["style"] == style and DRUM_PART_ROLE[m["role"]] == role)


#: Каталог сэмплов v2: имя → :class:`SampleInfo` — DJ_Dave, брейки паков (роль ``break``), удары китов паков
#: (:data:`PACK_DRUMS`) и шумовые подложки (:data:`PACK_TEXTURES`).
SAMPLE_CATALOG: Mapping[str, SampleInfo] = {
    **{n: _sample_info(n, m) for n, m in _SAMPLE_DATA["samples"].items()},
    **{n: _pack_break(n, m, str(_SONICPI_DATA["pack_dir"])) for n, m in _SONICPI_DATA["samples"].items()
       if m["role"] == "break" and n in PACK_BREAK_BEATS},
    **{n: _pack_drum(n) for n in PACK_DRUMS},
    **{n: _renardo_drum(n) for n in RENARDO_DRUMS},
    **{n: _pack_loop_break(n) for n in PACK_LOOP_BREAKS},
    **{n: _pack_texture(n) for n in PACK_TEXTURES},
}
#: Группа каталога → описание (подсказки модели в v1).
SAMPLE_GROUPS: Mapping[str, str] = dict(_SAMPLE_DATA["groups"])


@functools.lru_cache(maxsize=None)
def scale_pitch_classes(root: int, mode: str) -> frozenset:
    """Множество pitch class лада от тоники ``root`` (0..11). Кешируется: валидатор зовёт его на каждую ноту трека."""
    return frozenset((root + step) % 12 for step in SCALES[mode])


def traits_of(synth: str) -> "SynthTraits | None":
    return SYNTH_TRAITS.get(synth.strip().lower()) if synth else None


def role_ceiling(role: str) -> float:
    return LEVEL_CEILINGS[role]


__all__ = [
    "ACCENT_AMPLIFY", "BPM_RANGE", "CHROMATIC", "DAVE_PSR", "DECK_SLOTS", "DRUM_PART_ROLE", "DRUM_SYMBOLS",
    "ENERGY_LEVELS",
    "ENERGY_TRIM_DB", "DEFAULT_HOOKS", "ENERGY_THIN_ROLES", "ENERGY_WAVE", "SET_MAX_TRACKS", "SET_TRACKS",
    "SET_TRACK_SECONDS", "THEMES",
    "ThemeRow", "HOOK_KEY_FIT_MIN", "HOOK_DEFECT_PLACES",
    "KICK_PATTERNS", "LEAD_MAX_MIDI", "LEVEL_CEILINGS", "MOOD_ENERGY", "PLAY_SYNTH", "ROLES",
    "CHANGES_HOOK_HARMONY", "PACK_BREAK_BEATS", "PACK_DRUMS", "PACK_LOOP_BREAKS", "PACK_TEXTURES", "PLAY_SAMPLE_DB", "RENARDO_DRUMS",
    "play_sample_offset_db",
    "APPROACH_MAX_BEATS", "ROOTS", "SAMPLE_CATALOG", "SAMPLE_EDGE_S", "SC_SERVER_RATE_HZ", "AUDIO_CHANNELS", "AUDIO_EDGE_S",
    "AUDIO_SEAM_S",
    "AUDIO_DEFAULT_BPM", "SAMPLE_GROUPS", "SAMPLE_PACK_DIR",
    "SAMPLE_ROLES", "SCALES",
    "GENRE_EXTRA", "GENRE_FILLER", "GENRE_NOT", "GENRE_TAGS", "SCORE_GENRES", "SEARCH_STOPWORDS",
    "SEARCH_STYLE_PATTERNS",
    "STYLE_PATTERNS",
    "SYNTH_PALETTE", "SYNTH_TRAITS", "SampleInfo", "SynthTraits", "TONAL_ROLES", "role_ceiling",
    "LONG_SUS_BEATS", "LONG_SUS_ROLES", "PULSE_GAP_FREE_KINDS", "PULSE_GAP_MAX_BEATS", "PULSE_ROLES",
    "scale_pitch_classes", "traits_of", "NYQUIST_MAX_MIDI",
    "LEAD_CLARITY", "LeadClarity", "THEME_ATTACK_MAX_MS", "THEME_BRIGHT_MIN", "THEME_LEAD_OK", "THEME_PURITY_MIN",
    "THEME_ROLES", "THEME_TAIL_MAX_MS", "theme_lead_ok",
]


# ── Микс (PR-3c, ADR-0149 §3.8, §3.10, §8.1): громкость слоёв, уровни ролей, сайдчейн, тембры, бочка ────────

#: Модель громкости слоя — перенос из ``core/club_loudness`` (старый модуль теперь импортирует отсюда).
#: dB RMS слоя, звучащего весь блок, при уровне замера: ``{слой: (уровень, {вариант: dB})}``. Ключ ударных —
#: рисунок, клэп один, тональных — синт. Это МОДЕЛЬ (офлайн-рендер), не замер на роботе: :data:`LOUDNESS_SOURCE`.
LOUDNESS_SOURCE = (
    "офлайн-рендер scsynth 3.14.1 NRT 16 кГц, renardo_lib 0.9.13, masterfilter gain=0.5 dyn=0, "
    "dj_dave_32 блоки 8-10, 124 BPM, среднее по 5 тоникам (29.09.2026; лид, бас, пэд — 24.12.2026); не замер на роботе"
)
LAYER_MEASURED_DB: Mapping[str, Tuple[float, Mapping[str, float]]] = {
    "kick": (0.6, {"by_design": -24.1, "four_on_floor": -24.6, "half_time": -27.6,
                   "breakbeat": -24.6, "outrun": -23.7}),
    "hats": (0.14, {"by_design": -68.4, "offbeat": -74.0, "eighths": -70.9, "shuffle": -70.0}),
    "clap": (0.24, {"clap": -55.7}),
    # 24.12 (rob_box_project#6884, ``loudness_nrt_v2.py --sweep``): лид, бас и пэд перемерены одним заходом — рамка
    # 29.09 с подменой синта, образ голоса Lyrical amd64, scsynth NRT 16 кГц, среднее по 5 тоникам. Басы — на высоте
    # нот, как их играет рендер (``oct`` + :data:`SYNTH_OCTAVE_DROP`, подъём ступени :data:`SYNTH_ROOT_LIFT`).
    # Аргументы ноты — те, что шлёт Renardo 0.9.13: в каждый ``/s_new`` он дописывает свои умолчания (``rate`` 1,
    # ``vib`` 0, ``mix`` 0.1, ``atk``/``decay``/``rel`` 0.01, ``kutoff`` 15000), а прежний харнесс их не слал, и синт
    # брал свои. Сдвиг против прежних строк у синтов из семей: ``ambi`` +5.5, ``keys`` +2.5, ``warmpad`` +1.4,
    # ``strangerpulsepad`` +1.2, ``triwave`` −2.3, ``pluck`` −1.3, у прочих меньше 1 дБ; вне семей — до ±27 дБ
    # (``bell``, ``tubularbell``). Пэд ``pads`` с этими аргументами молчит (−130) — строки нет.
    # Не дотягивают до цели роли на потолке ``amp``: лид ``tworgan`` (−61.87), бас ``square`` (−46 при −36), пэд
    # ``epiano`` (−41 при −36) — в семьи не идут.
    # Разброс по тоникам до 1.3 дБ, кроме ``sinepad`` (4.0), ``mhpad`` (3.6), ``marchstrings`` (2.7) и ``moogbass``
    # (8.3).
    "lead": (0.28, {"pluck": -54.68, "blip": -55.41, "arpy": -56.41, "karp": -67.68, "marimba": -69.31,
                    "strangerarp": -33.24, "strangerbrass": -35.96, "imperialbrass": -36.29, "supersawlead": -37.49,
                    "tubularbell": -66.56, "ecello": -45.27, "organ": -47.35, "rhpiano": -49.21, "brass": -50.76,
                    "epiano": -47.84, "kalimba": -52.05, "cs80lead": -63.68, "orient": -52.82, "hoover": -54.52,
                    "eoboe": -59.13, "pulse": -53.86, "fuzz": -55.61, "organ2": -56.45, "steeldrum": -57.72,
                    "soprano": -57.88, "keys": -56.33, "saw": -58.8, "creep": -62.82, "rave": -64.83, "varsaw": -66.1,
                    "bell": -40.95, "sitar": -69.19, "viola": -86.78, "flute": -69.53, "square": -72.53,
                    "rhodes": -54.62, "triwave": -49.16, "spark": -53.01,
                    # rob_box_project#7152, 27.12, та же рамка; разброс по тоникам до 0.2 дБ
                    "balalaika": -34.7, "gusli": -35.01, "bayan": -43.78}),
    "bass": (0.4, {"bass": -20.87, "retrobass": -42.09, "dub": -24.72, "jbass": -28.94, "wobblebass": -35.85,
                   "tb303": -37.03, "subbass": -41.51, "moogbass": -56.07, "square": -59.33, "pulse": -44.05,
                   "wsawbass": -46.4}),
    "pad": (0.11, {"sinepad": -74.56, "warmpad": -41.74, "space": -53.66, "marchstrings": -37.03, "mhpad": -38.9,
                   "strangerpulsepad": -41.78, "ambi": -50.99, "strings": -59.56, "pulse": -51.39, "square": -75.2,
                   "blip": -53.77, "saw": -56.17, "rhpiano": -56.25, "epiano": -58.51}),
}
#: Границы полос замера слоя, Гц: низ < 150, середина 150–2000, верх ≥ 2000 (как ``live_dj/compare.profile``).
LAYER_BANDS_HZ: Tuple[float, float] = (150.0, 2000.0)
#: Доли энергии слоя по полосам :data:`LAYER_BANDS_HZ` — тот же рендер, что :data:`LAYER_MEASURED_DB`
#: (``scripts/music/loudness_nrt_v2.py --sweep``, ADR-0152 §3.1): ``{роль: {синт: (низ, середина, верх)}}``.
#: Данные для модели микса (A9), выбор синтов от них пока не зависит.
#: ``kick`` — рисунок ``four_on_floor`` рамки 29.09 (бочка ``X`` без ``sample=``; на роботе она звучит иначе,
#: ``KICK_SOUNDS``). ``moogbass`` — разброс по тоникам 8.1 дБ, ``sinepad``/``mhpad``/``marchstrings`` — 3–4 дБ.
LAYER_BANDS: Mapping[str, Mapping[str, Tuple[float, float, float]]] = {
    "kick": {"four_on_floor": (0.952, 0.045, 0.003)},
    # 24.12, #6884: тот же замер, что :data:`LAYER_MEASURED_DB`; басы — на высоте нот
    "lead": {
        "pluck": (0.0, 0.983, 0.017), "blip": (0.001, 0.984, 0.015), "arpy": (0.007, 0.829, 0.164),
        "karp": (0.008, 0.984, 0.008), "marimba": (0.004, 0.976, 0.02), "strangerarp": (0.0, 0.99, 0.01),
        "strangerbrass": (0.0, 0.987, 0.013), "imperialbrass": (0.0, 0.99, 0.01), "supersawlead": (0.0, 0.984, 0.016),
        "tubularbell": (0.006, 0.992, 0.002), "ecello": (0.888, 0.111, 0.001), "organ": (0.0, 0.998, 0.002),
        "rhpiano": (0.0, 1.0, 0.0), "brass": (0.0, 0.999, 0.001), "epiano": (0.004, 0.994, 0.002),
        "kalimba": (0.001, 0.992, 0.007), "cs80lead": (0.001, 0.999, 0.0), "orient": (0.013, 0.924, 0.063),
        "hoover": (0.015, 0.962, 0.023), "eoboe": (0.003, 0.968, 0.029), "pulse": (0.0, 0.979, 0.021),
        "fuzz": (0.127, 0.854, 0.019), "organ2": (0.004, 0.971, 0.025), "steeldrum": (0.0, 0.998, 0.002),
        "soprano": (0.0, 0.973, 0.027), "keys": (0.0, 0.999, 0.001), "saw": (0.0, 0.967, 0.033),
        "creep": (0.004, 0.585, 0.411), "rave": (0.036, 0.815, 0.149), "varsaw": (0.0, 0.99, 0.01),
        "bell": (0.0, 0.985, 0.015), "sitar": (0.002, 0.87, 0.128), "viola": (0.059, 0.855, 0.086),
        "flute": (0.505, 0.449, 0.046), "square": (0.0, 0.983, 0.017), "rhodes": (0.0, 0.981, 0.019),
        "triwave": (0.0, 0.995, 0.005), "spark": (0.0, 0.977, 0.023), "balalaika": (0.018, 0.969, 0.013),
        "gusli": (0.028, 0.947, 0.025), "bayan": (0.0, 0.92, 0.08),
    },
    "bass": {
        "bass": (0.636, 0.364, 0.0), "retrobass": (0.613, 0.382, 0.005), "dub": (0.999, 0.001, 0.0),
        "jbass": (0.688, 0.312, 0.0), "wobblebass": (0.897, 0.102, 0.001), "tb303": (0.508, 0.485, 0.007),
        "subbass": (0.948, 0.052, 0.0), "moogbass": (0.99, 0.01, 0.0), "square": (0.573, 0.425, 0.002),
        "pulse": (0.58, 0.418, 0.002), "wsawbass": (0.604, 0.396, 0.0),
    },
    "pad": {
        "sinepad": (0.001, 0.999, 0.0), "warmpad": (0.071, 0.929, 0.0), "space": (0.0, 1.0, 0.0),
        "marchstrings": (0.092, 0.908, 0.0), "mhpad": (0.009, 0.991, 0.0), "strangerpulsepad": (0.053, 0.947, 0.0),
        "ambi": (0.057, 0.943, 0.0), "strings": (0.012, 0.984, 0.004), "pulse": (0.032, 0.94, 0.028),
        "square": (0.033, 0.945, 0.022), "blip": (0.03, 0.97, 0.0), "saw": (0.024, 0.937, 0.039),
        "rhpiano": (0.071, 0.921, 0.008), "epiano": (0.015, 0.983, 0.002),
    },
}
#: Наклон громкости по ``amp``: ``dB = 20·p·log10(amp)``; у ``dub``/``karp``/``sinepad`` ``amp`` входит дважды.
#: 05.10 (#3422): наклон по уровню и его половине, ``p`` ≥ 1.5 → 2.0 (замер 2.00–2.04).
AMP_EXPONENT: Mapping[str, float] = {"dub": 2.0, "karp": 2.0, "sinepad": 2.0, "sitar": 2.0, "viola": 2.0,
                                     "soprano": 2.0, "square": 2.0, "varsaw": 2.0, "rave": 2.0, "subbass": 2.0,
                                     "wsawbass": 2.0}
#: dB RMS слоя при ``amp`` 1.0 — пересчёт замера: ``dB − 20·p·log10(уровень)``.
LANE_DB_AT_UNIT: Mapping[str, Mapping[str, float]] = {
    lane: {opt: round(db - 20.0 * AMP_EXPONENT.get(opt, 1.0) * math.log10(level), 2) for opt, db in table.items()}
    for lane, (level, table) in LAYER_MEASURED_DB.items()
}
#: Потолок ``amp`` одного слоя (``club_arranger.MAX_LAYER_AMP`` импортирует отсюда).
MAX_LAYER_AMP = 0.85

#: dB RMS удара ``play(символ, sample=N)`` дефолтного пака в одной рамке (#6884): NRT scsynth 16 кГц образа
#: voice-assistant (renardo_lib робота), 124 BPM, 8 тактов; хэт ``-`` — оффбит 16-х ``..-.``, ``amp`` 0.14; клэп ``*`` —
#: доли 2 и 4, ``amp`` 0.24 (22.12.2026; сырьё — rob_box_project#6884, комментарий 7938999266). Сэмпл 0 хэта —
#: −73.58, та же рамка, что ``LAYER_MEASURED_DB['hats']['offbeat']`` (−74.0). Поправка уровня сэмпла — разница с
#: сэмплом 0 (:func:`play_sample_offset_db`). В таблице — только годные: хэт 1 — середина 0.74 (не звенит), 6 — почти
#: весь выше 8 кГц файла; клэп 2 — тот же звук, что 0, длиннее (0.92 с).
PLAY_SAMPLE_DB: Mapping[str, Mapping[int, float]] = {
    "-": {0: -73.58, 2: -61.56, 3: -67.04, 4: -62.66, 5: -62.13},
    "*": {0: -54.31, 1: -43.63, 3: -52.26, 4: -44.36, 5: -43.97},
}


def play_sample_offset_db(symbol: str, sample: int) -> float:
    """Поправка уровня ``play(символ, sample=N)`` против сэмпла 0 (:data:`PLAY_SAMPLE_DB`); символа или сэмпла нет в
    таблице — 0 (замер модели громкости — на сэмпле 0)."""
    table = PLAY_SAMPLE_DB.get(symbol, {})
    return table[sample] - table[0] if sample in table and 0 in table else 0.0


#: Вариант модели громкости ударной роли v2: рисунок, ближайший к сетке ``arrange.rhythm`` (хэты — оффбит).
DRUM_LOUDNESS_KEY: Mapping[str, str] = {"kick": "four_on_floor", "hats": "offbeat", "clap": "clap"}
#: Рамка замера ударов файлами (:data:`FILE_LOUDNESS_DB`): ударов на такт и шаг между ними в долях — рисунок роли из
#: :data:`DRUM_LOUDNESS_KEY` — при темпе :data:`LOUDNESS_FRAME_BPM`. ``toms`` (ADR-0153 S5) — рамка филла: 4 удара
#: 16-ми (томы звучат только в такте филла на стыке секций; в рамке роль звучит всю секцию — оценка сверху).
PACK_DRUM_FRAME: Mapping[str, Tuple[int, float]] = {"kick": (4, 1.0), "hats": (4, 1.0), "clap": (2, 2.0),
                                                    "toms": (4, 0.25)}
LOUDNESS_FRAME_BPM = 124.0
_FILE_LOUDNESS_DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "file_loudness.json").read_text(encoding="utf-8"))
#: Громкость файлов в шкале той же модели: роль → файл → dB RMS партии при ``amp`` 1.0 на входе мастера (бочки — по
#: именам :data:`KICK_SOUNDS`). ЗАМЕР (rob_box_project#3550; рамка и способ — в файле). До 0.7.241 уровень файла был
#: допущением «синт ``loop`` играет файл без усиления»; на деле он теряет 9 дБ на стерео и 15 дБ на моно, и во всех
#: стилях, кроме клуба, хэты звучали тише своей цели на 7–26 дБ (в середине 19), клэпы и малые — на 9–18 (16),
#: брейк-лупы — на 10–17 (16), а бочки одного стиля расходились между собой до 12 дБ. Бочек клуба и слоёв DJ_Dave в
#: таблице нет: клуб принят на слух при прежней шкале (``arrange.mix``).
FILE_LOUDNESS_DB: Mapping[str, Mapping[str, float]] = _FILE_LOUDNESS_DATA["db"]
#: Сдвиг замера в шкалу целей роли, дБ. Цели бочек всех стилей написаны в шкале бочки клуба, а её модель выше замера
#: на 7.0–10.3 дБ у всех четырёх бочек (в среднем 9.0): цель −33, принятая на слух, на деле −42. Без сдвига бочка
#: файлом при той же цели на 9 дБ громче клубной — и у стилей, и у доли низа (A9-модель сверена с записью в этой шкале).
FILE_SCALE_DB: Mapping[str, float] = {"kick": 9.0}
#: Доля энергии брейк-лупа ниже 150 Гц — тот же замер: луп с бочкой внутри держит низ дропа (A9-модель, ``arrange.mix``).
LOOP_LOW: Mapping[str, float] = _FILE_LOUDNESS_DATA["loop_low"]
#: Уровень роли v2, dB RMS в шкале модели (роль звучит всю секцию). Бочка и бас держат низ, пэд и лид ниже.
#: Подобрано по записям робота 02.10 (``compare.py``, цель A9 — низ 0.5–0.8, эталон 0.65/0.32/0.01): при пэде
#: −40 и лиде −44 середина перевешивала низ (0.43–0.68 против 0.32–0.56), при хэтах на потолке L−R уходил за
#: 1 дБ (статическая панорама хэтов). Недостижимый уровень (лид ``arpy`` на потолке −46.65) не прячется:
#: ``arrange.mix`` пишет в модель то, что синт может дать.
_CLUB_ROLE_LEVEL_DB: Mapping[str, float] = {
    # Приёмка 02.10 (A9) и отзыв эксперта 05.10 («с ударными слабовато»): лид −46 → −50 (он забивал середину в
    # дропах: без лида доля низа 0.18 → 0.33), клэп −46 → −43 и хэты −61 → −57 (ударные были на 10–25 дБ ниже бочки).
    # Перемер 05.10 (#3401, после #3394/#3396): низ в дропах 0.42, во втором дропе 0.37 (A9 ≥ 0.5). Лид уже не
    # виноват (2 % мощности дропа по этой модели) — середину держат psr-слой и луп на уровне баса. Доля бочки+баса
    # в мощности дропа по модели (с сайдчейном) 0.68 → 0.86, второго дропа 0.61 → 0.81; на роботе низ дропа был
    # 0.62 этой доли → ожидание 0.53 / 0.50. Ударные громче — и отзыв эксперта 05.10.
    "kick": -33.0, "bass": -32.0, "pad": -44.0, "lead": -50.0, "clap": -43.0, "hats": -57.0,
    # PR-3d: слой DJ_Dave — amp как в v1 club (``club_samples``: шейкер 0.15–0.21, psr 0.16–0.23; сеты 30.09–01.10,
    # которые Шифу принял на слух). Замер A/B 02.10 (тот же трек без слоёв, 1–8 кГц): при −47/−45 слои дают
    # +0.1…+0.8 дБ — не слышны; −37/−35 — те же amp, что у v1. FX-удар на границе секции на 2 дБ громче слоя.
    # Раунд 5: psr-пул на 16-х и брейк-луп нарезкой — тот же уровень, что слой раунда 4 (A/B +1.7…+2.6 дБ).
    # #3401: psr −37 → −39 и луп −37 → −40 — они делили середину дропов с басом на равных; −39/−40 всё ещё на 6+ дБ
    # выше неслышных −47/−45.
    "sample": -39.0, "loop": -40.0, "fx": -35.0,
}

#: Сайдчейн «S» (ADR-0149 §3.8): усиление 16-х после удара триггера при глубине 1 — атака мгновенная,
#: подъём за 3 шага, дальше 1.0. Глубина ``d`` даёт ``1 − d·(1 − форма)``. Триггер — рисунок бочки вида секции
#: («призрачная бочка»: тот же рисунок и в брейке, и в такте fill-а — огибающая не дёргается).
SIDECHAIN_SHAPE: Tuple[float, ...] = (0.3, 0.55, 0.8, 1.0)
#: psr-слой DJ_Dave — под той же огибающей, что пэд и бас (``postgain(sidechain)``, PR-3d). Луп нарезкой — тоже
#: (#3432): у Дэйва брейк-луп короткой вставкой, у нас он звучит весь второй дроп (и шумовой ``wun_noise``) —
#: без провала на ударе он заливает место бочки ровной текстурой.
_CLUB_DUCK_ROLES: Tuple[str, ...] = ("bass", "pad", "sample", "loop")
#: Мягкий насос (breaks/dnb, с ADR-0157 H7 — все стили с бочкой, у которых сайдчейна не было: chiptune, lofi, rock,
#: jazz): глубина дропа и остальных секций. Клубный 1.0 под «пёрышко» бочки джаза превратил бы его в EDM — глубина
#: мягкая, роли — басу и пэду (пэд comping/power_chords под сайдчейн не идёт: ``PadFigure.ducked``). На слух — В5/В6.
SOFT_DUCK_DROP = 0.5
SOFT_DUCK = 0.3
#: Роли под сайдчейном стилей без сэмпл-слоёв (ADR-0157 H7, по умолчанию — как у клуба без psr/лупа).
_SOFT_DUCK_ROLES: Tuple[str, ...] = ("bass", "pad")


@dataclass(frozen=True)
class Look:
    """«Вид» секции (приём DJ_Dave, интервью 02.10): одна ось энергии переключает и рисунок бочки, и сайдчейн."""

    kick: str  # рисунок бочки 16 шагов — он же триггер огибающей сайдчейна
    duck_depth: float  # 0..1


#: Энергия секции (0..10) → вид: (порог, вид), первый подходящий сверху. Дроп — прямая бочка и полный «насос»;
#: build — бочка на 1 и 3 и мягкий насос (подъём держат фильтр и ролл клэпа); интро/аутро (блэнд двух дек) —
#: ровная прямая бочка, под которую сводятся треки.
def _looks(drop_kick: str) -> Tuple[Tuple[int, Look], ...]:
    """Виды секций по энергии с рисунком бочки дропа ``drop_kick`` (ключ :data:`KICK_PATTERNS`): build и интро/аутро
    (блэнд двух дек — одна бочка на такт) от жанра окна не зависят."""
    return (
        (7, Look(KICK_PATTERNS[drop_kick], 1.0)),
        (5, Look("X.......X.......", 0.5)),
        (0, Look(KICK_PATTERNS["four_on_floor"], 0.6)),
    )


_CLUB_LOOKS: Tuple[Tuple[int, Look], ...] = _looks("four_on_floor")

#: LPF-свип на басе и нотах (DJ_Dave: «один слайдер на оба»; ADR-0149 §3.12): секция → (от, до) Гц, 0 — фильтр
#: снят. Build открывается к дропу, дроп открыт, брейк прикрыт, хвост уходящей деки закрывается 4000→300 за блэнд.
#: Потолок свипа ниже среза мастер-шины (``masterfilter`` LPF 0.55·Найквиста = 4400 Гц на 16 кГц): выше — не слышно,
#: а срез выше Найквиста у ``RLPF`` неустойчив. Шаг свипа — доля (``var``, не ``linvar``: скачок на границе секции
#: у ``linvar`` требует сегмента, и нота на нём получила бы промежуточный срез).
LPF_OPEN = 0.0
LPF_TOP_HZ = 4000.0
LPF_RANGE_HZ = (200.0, LPF_TOP_HZ)
_CLUB_SECTION_LPF: Mapping[str, Tuple[float, float]] = {
    "build": (400.0, LPF_TOP_HZ), "build2": (400.0, LPF_TOP_HZ), "break": (1200.0, 1200.0),
    "break2": (1200.0, 1200.0), "outro_tail": (LPF_TOP_HZ, 300.0),
}
#: Роли под свипом секции; в хвосте блэнда (``outro_tail``) — всё, что звучит, кроме бочки (§3.12).
_CLUB_LPF_ROLES: Tuple[str, ...] = ("bass", "pad", "lead")
_CLUB_LPF_TAIL_SECTIONS: Tuple[str, ...] = ("outro_tail",)
#: HPF входа деки в блэнде (ADR-0149 §3.12, ADR-0157 H7): трек с ``Transition.filter_in`` начинает с прикрытым низом,
#: срез опускается по экспоненте от ``HPF_IN_HZ[0]`` до ``HPF_IN_HZ[1]`` за ``Transition.bass_swap_bar`` тактов и
#: снимается (``HPF_OPEN``) к свопу баса — бочка и бас входящего входят без фильтра. Шаг — доля (``var``, как свип LPF).
#: Бочка без фильтра.
HPF_IN_HZ: Tuple[float, float] = (600.0, 60.0)
HPF_OPEN = 0.0

# ── Мастер-шина (``custom_synthdefs/masterfilter.scd``, node 999): ADR-0149 §3.10, ADR-0147 §3.2, §3.5; PR-7 ───────
#: Ручки мастер-шины, которые выставляет движок v2, и их значения по умолчанию — ровно дефолты SynthDef
#: (сверяет ``test_master.py``): каждый старт трека и стоп выставляют их заново, поэтому трек вне сета не наследует
#: ``trim`` и профиль выравнивателя от DJ-трека (правило сброса ADR-0147 §3.2).
#: ``lvlTarget``/``cmpRatio``/``makeup`` — профиль динамики стиля (``Style.master``, #3549: джазу компрессор 4:1 и
#: makeup 9 дБ срезали crest до 13 дБ против 17.8 у эталона).
MASTER_DEFAULTS: Mapping[str, float] = {"trim": 0.0, "lvlRatio": 3.0, "lvlUp": 3.0, "lvlTarget": -12.0,
                                        "cmpRatio": 4.0, "makeup": 9.0}
#: DJ-профиль выравнивателя (ADR-0147 §3.5): из 10 дБ брейк/дроп остаётся ~6.7 вместо ~3.5, тихое не тянется
#: за секунду. Включается только по замеру ``dyn 0/1`` (решение Шифу В3) — :data:`SET_LEVELER`.
DJ_LEVELER: Mapping[str, float] = {"lvlRatio": 1.5, "lvlUp": 8.0}
#: Профиль выравнивателя сета: ВЫКЛЮЧЕН по замеру PR-7 (робот 02.10, один сет «киберпанк» seed 71, 6 мин, с trim):
#: DJ-профиль A6 не поднял (5.9 → 5.9 дБ), дроп−брейк +0.5…1.7 дБ, а crest по минутам 17.4–19.1 — выше A10 (12–18).
#: Включить — ``SET_LEVELER = DJ_LEVELER`` по слуху Шифу (В3, #3154).
SET_LEVELER: Mapping[str, float] = {}
#: ``trimLag`` при старте трека встык, с; в блэнде громкость переезжает за длину блэнда.
TRIM_LAG_S = 0.5
#: Приглушение музыки под речь робота (ADR-0150 О8 (а), В16, PR-7d #3701): ручки ``duck*`` мастер-шины — ровно дефолты
#: SynthDef (сверяет ``test_speech_duck.py``). −9 дБ, атака 80 мс, отпуск 400 мс — стартовые, утверждаются на слух
#: Шифу по замеру A24; ROS-параметры ``music_duck_*`` ``mcp_server`` их перекрывают. Ручку ``duck`` 0/1 держит
#: только ``engine.speech_duck.SpeechDuck``: в :data:`MASTER_DEFAULTS` её нет — старт трека не снимает приглушение.
SPEECH_DUCK: Mapping[str, float] = {"duckDb": -9.0, "duckAttack": 0.08, "duckRelease": 0.4}
#: Приглушение музыки под голос ЧЕЛОВЕКА (#4155, просьба Шифу 28.10: «когда кто-то говорит, музыку сразу чуть тише»):
#: те же ручки ``duck*`` той же мастер-шины и тот же писатель (``SpeechDuck``), но мельче речи робота: ``чуть тише`` —
#: −5 дБ (≈ ×0.56 по амплитуде) против −9. Атака 50 мс — спуск по подъёму ``/audio/vad`` (VAD и так опаздывает к началу
#: слова), отпуск 500 мс — дольше, чем у речи: подъём музыки между словами одной фразы качался бы. Стартовые числа,
#: утверждаются на слух Шифу; ROS-параметры ``music_voice_duck_*`` ``mcp_server`` их перекрывают. Речь робота глубже и
#: перекрывает голос: звучат оба — действует :data:`SPEECH_DUCK`, ``duck 0`` — когда кончились оба источника.
VOICE_DUCK: Mapping[str, float] = {"duckDb": -5.0, "duckAttack": 0.05, "duckRelease": 0.5}
#: Удержание после спада ``/audio/vad``, с: пауза между словами и дребезг VAD (на сплошной речи 54–75 фронтов за 20 с,
#: ADR-0137) не отпускают музыку; новый подъём внутри удержания ручку не трогает. Меньше ``speech_continuation``
#: ``audio_node`` (1.5 с, конец фразы для STT): музыка возвращается не позже, чем фраза уйдёт в распознавание.
VOICE_DUCK_HOLD_S = 1.2
#: Предел одного всплеска VAD, с: потерянный спад (``audio_node`` перезапустился, сообщение не дошло) не оставляет
#: музыку приглушённой навсегда. Совпадает с ``speech_max_duration`` ``audio_node`` (дольше 15 с речь режется на куски).
VOICE_DUCK_MAX_S = 15.0
#: Дуга громкости трека: секция → (смещение ``trim`` относительно ``trim`` трека, дБ; подъём на всю секцию?).
#: Приёмка 02.10: брейк без бочки и баса был лишь на 1.8 дБ тише дропа — выравниватель мастер-шины (``lvlRatio 3``)
#: поднимал его, и трек звучал ровной полкой (отзыв эксперта 05.10: «нет восхождения, кульминации»). ``trim`` стоит
#: ПОСЛЕ динамики, выравниватель его не съедает. Смещения ≤ 0: громче ``trim`` трека не бывает (лимитер позади).
#: Build поднимается всю секцию к дропу, второй дроп — пик трека; интро и хвост равны: в блэнде двух дек (мастер
#: общий) громкость не прыгает. Брейк −5, не глубже: в шумной мастерской тихое пропадает (#3154, решение В3).
SECTION_TRIM_DB: Mapping[str, Tuple[float, bool]] = {
    "intro": (-4.0, False), "intro_low": (-4.0, False), "build": (-1.5, True), "build2": (-1.5, True), "drop": (-1.0, False),
    "break": (-5.0, False), "break2": (-5.0, False), "drop2": (0.0, False), "outro": (-3.0, False), "outro_tail": (-4.0, False),
}
#: Секция песенной формы стиля → секция клуба с тем же местом в треке (ADR-0153 S5, рок: куплет/припев/бридж). Одна
#: таблица: развитие хука (``arrange.hook.DEVELOPMENT``), тема целиком (:data:`THEME_SECTION`), дуга громкости
#: (:data:`SECTION_TRIM_DB`), A9 по дропам и fill перед дропом читают ВИД секции (:func:`section_kind`), а имя секции —
#: только то, что задаёт сам стиль (``layer_sections``, ``section_lpf``, ``Style.backbeat_kinds`` — по виду).
#: Куплет — подъём к припеву (``build``: начало хука), припев — дроп (хук, тема целиком в первом), бридж — брейк.
SECTION_KINDS: Mapping[str, str] = {"verse": "build", "verse2": "build2", "chorus": "drop", "chorus2": "drop2",
                                    "chorus3": "drop2", "bridge": "break",
                                    # ADR-0153 S6, джаз: голова — дроп (тема целиком), вторая голова — хук в терциях
                                    # (две «дудки» на out-head), соло — свой вид (:data:`SECTION_HARMONY` ``CHANGES``)
                                    "head": "drop", "head2": "drop2", "solo2": "solo",
                                    # #3557, лофи: петли по 8 тактов после темы — хук-ответ (вид ``drop2``), в каждой
                                    # меняется один элемент состава (форма ``Style.forms``)
                                    "groove2": "drop2", "groove3": "drop2", "groove4": "drop2"}


#: Метка прохода живой формы (rob_box_project#6949 Ж2, ``arrange.live.live_form``): ``drop~2`` — секция ``drop`` во
#: втором проходе середины формы. Вид секции и всё, что стиль задаёт по имени (слои, LPF), — от имени без метки
#: (:func:`section_base`); имена секций формы при этом разные (гармония секций — по имени).
PASS_MARK = "~"
#: Потолок живой формы, тактов: 256 — ~7.8 мин при 132 BPM (одна тема живого сета — 5–8 мин, #6949 Ж2).
LIVE_MAX_BARS = 256


def section_base(name: str) -> str:
    """Имя секции без метки прохода живой формы (:data:`PASS_MARK`): ``drop~2`` → ``drop``."""
    return name.split(PASS_MARK, 1)[0]


def section_kind(name: str) -> str:
    """Вид секции ``name`` (:data:`SECTION_KINDS`); секция клуба — сама себе вид; проход живой формы — вид своей
    секции (:func:`section_base`)."""
    base = section_base(name)
    return SECTION_KINDS.get(base, base)


#: Тембры по теме (ADR-0149 §4.7 ``timbre_family``): роль → синты семьи; выбор внутри — по сиду трека со штрафом за
#: недавнее (пэд, ADR-0152 §3.2). Только синты с замером громкости и полос (:data:`LANE_DB_AT_UNIT`,
#: :data:`LAYER_BANDS`) из палитры роли. Пэд с собственным хвостом (``warmpad`` 1.2 с, ``strangerpulsepad`` 1.6 с,
#: :data:`SYNTH_TRAITS`) звучит только рисунком, который это допускает (``PadFigure.long_tails`` — ``held``): под
#: сайдчейном 16-х хвост размазал бы огибающую. ``space`` вернулся (В9 ADR-0152): громче модели на 4–6 дБ он был в
#: рисунке 16-х — тот же сдвиг, что у ``sinepad`` (+6.3, #3430); долю низа дропа держит A9-модель трека
#: (``arrange.mix.a9_trim``), а не исключение из палитры. ≥ 2 пэда на семью, у каждого рисунка ≥ 1.
#: ``mhpad``/``marchstrings`` замерены (#3430), но не в досылке ``CRITICAL_SYNTHS`` — в пул не идут.
#: ADR-0152 PR-6 (§3.3): 4 лида и 2–3 баса на семью. Лид — читаемый темой (:data:`THEME_LEAD_OK`, 07.10: ``hoover``,
#: ``epiano``, ``kalimba``, ``rhpiano`` сняты — хорус/эхо/тусклый), с долей низа < 0.05, достающий цель роли на потолке
#: ``amp`` (самый тихий — ``keys``: −49.2 при цели −50). Бас — достающий цель клуба (−32) на потолке ``amp``:
#: ``retrobass`` (−35.5) и ``wsawbass`` (−33.3) не достают — они в synthwave; ``tb303`` (PR-9) — только в ``hard`` и
#: только рисунком ``acid16`` (:data:`BASS_FIGURE_SYNTHS`); ``moogbass`` — разброс замера по тоникам 8 дБ.
#: Доля низа баса — на роботе (:func:`bass_low_on_robot`, порог :data:`BASS_MIN_LOW`): ``dub`` на образе 06.10 звучит
#: серединой (#3457) — из семей снят, в ``warm`` его место занял ``jbass`` (три баса на семью темы вне ``THEMES``).
_CLUB_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    "dark": {"lead": ("blip", "pluck", "keys", "saw"), "bass": ("subbass", "jbass"),
             "pad": ("sinepad", "space", "strangerpulsepad")},
    "hard": {"lead": ("arpy", "blip", "brass", "pluck"), "bass": ("jbass", "wobblebass", "tb303"),
             "pad": ("sinepad", "strings", "strangerpulsepad")},
    # #6884 Б3: ``steeldrum`` — стил-пэн (читаемость — :data:`LEAD_CLARITY` 22.12), лицо «яркой» семьи (дети, зима)
    # вместо ``keys`` (он остаётся в ``dark`` и ``warm``): в семье 3–4 лида
    "bright": {"lead": ("pluck", "blip", "orient", "steeldrum"), "bass": ("bass", "jbass"),
               "pad": ("strings", "ambi", "sinepad")},
    "warm": {"lead": ("pluck", "arpy", "keys", "brass"), "bass": ("bass", "jbass", "subbass"),
             "pad": ("sinepad", "ambi", "warmpad")},
}
#: Строка ``THEMES`` → семья тембров стиля; тема не из таблицы — ``Style.default_timbre``.
THEME_TIMBRE: Mapping[str, str] = {"space": "dark", "cyber": "hard", "kids": "bright", "slavic": "warm",
                                   "winter": "bright"}


def family_of(style: "Style", row: Optional[str]) -> str:
    """Семья тембров темы из таблицы (:data:`THEME_TIMBRE`); строки нет — ``Style.default_timbre``. Темы вне таблицы
    получают семью по сиду со штрафом за прошлые сеты (``set_plan.pick_timbre``, #3460) — это лишь запасное значение."""
    return THEME_TIMBRE.get(row or "", style.default_timbre)


@dataclass(frozen=True)
class PadFigure:
    """Рисунок пэда (ADR-0152 §3.2): генератор — ``arrange.compose.PAD_GENERATORS[ключ]``.

    ``ducked`` — пэд под сайдчейном (``Style.duck_roles``); ``long_tails`` — допускает синты с собственным хвостом;
    ``level_offset_db`` — прибавка к цели роли, при которой пэд звучит так же громко, как ``pumped16`` на цели:
    модель громкости 29.09 снята на пэде, держащем аккорд 8 долей, а ``pumped16`` на роботе громче модели на 6.3 дБ
    (харнесс ``loudness_nrt_v2.py --track 7``, #3430). Той же прибавкой A9-модель (``arrange.mix``) возвращает
    рисунок в шкалу ``pumped16``, где пэд на роботе громче модели на :data:`PAD_ROBOT_DB`.
    """

    ducked: bool
    long_tails: bool
    level_offset_db: float


#: Рисунки пэда: ``pumped16`` — аккорд на каждой 16-й под сайдчейном (как до PR-5); ``held`` — аккорд держится до
#: смены (2 такта), без насоса — качают бас и psr; ``stabs`` — аккорд на «и» каждой доли до следующего «и» под
#: сайдчейном. Прибавки — по записи робота 06.10 (серии ser6/ser7/ser9, #3449: 133 дропа, совместная подгонка
#: низа дропа моделью :func:`arrange.mix.low_share` с :data:`PAD_ROBOT_DB` при сыгранных уровнях). ``held`` теперь
#: отделён от синта на 11 дропах ``ambi``/``sinepad`` (а не на 3): +3.1 (бутстрап по трекам 1.3…5.0), ``stabs`` +1.2
#: (0.1…1.8; прежние +2.1 вне интервала).
PAD_FIGURES: Mapping[str, PadFigure] = {
    "pumped16": PadFigure(ducked=True, long_tails=False, level_offset_db=0.0),
    "held": PadFigure(ducked=False, long_tails=True, level_offset_db=3.1),
    "stabs": PadFigure(ducked=True, long_tails=False, level_offset_db=1.2),
    # ADR-0153 S2: арпеджио (``arrange.pad.arp``) — один тон аккорда на каждой 16-й, без насоса (synthwave/chiptune).
    # Прибавка — ОЦЕНКА, не замер: звучит один голос из трёх аккорда модели громкости (10·lg 3 = +4.8 дБ). На роботе
    # не мерено; A9-модель трека считает пэд с худшим сдвигом (:data:`PAD_ROBOT_DB_UNMEASURED`), пока нет записи.
    "arp": PadFigure(ducked=False, long_tails=False, level_offset_db=4.8),
    # #6884 Б4: ломаный аккорд восьмыми (``arrange.pad.arp8``) — тот же один голос без пауз, что у ``arp``, прибавка
    # та же ОЦЕНКА (+4.8 дБ), на роботе не мерено.
    "arp8": PadFigure(ducked=False, long_tails=False, level_offset_db=4.8),
    # ADR-0153 S4: comping (``arrange.pad.comping``) — 2–3 коротких аккорда на такт мимо сильных долей, без насоса.
    # Прибавка — ОЦЕНКА, не замер: аккорд звучит ≈ 0.3 такта (ритмы ``Style.comp_rhythms``: 4–7 шестнадцатых из 16),
    # 10·lg(16/5) ≈ +5 дБ до громкости ``pumped16``, звучащего весь такт. На роботе не мерено.
    "comping": PadFigure(ducked=False, long_tails=False, level_offset_db=5.0),
    # ADR-0153 S5: пауэр-аккорды рока (``arrange.pad.power_chords``) — прима, квинта, октава восьмыми/по ритмам
    # ``Style.power_rhythms``, без насоса. Прибавка — ОЦЕНКА, не замер: звучат 2 голоса из 3 (−1.8 дБ к трезвучию
    # рамки) примерно половину такта (палм-мьют 16-ми на восьмых): 10·lg(16/8) − 1.8 ≈ +1.2 дБ. На роботе не мерено.
    "power_chords": PadFigure(ducked=False, long_tails=False, level_offset_db=1.2),
}
#: На сколько дБ пэд рисунка ``pumped16`` на роботе громче своего ``level_db`` (модель громкости — NRT аккорда на
#: 8 долей, :data:`LAYER_MEASURED_DB`): подгонка низа 133 дропов серий ser6/ser7/ser9 06.10 (#3449; было — 46
#: дропов ser6, #3441). Модель − запись: среднее +0.001, σ 0.095 доли (по сериям +0.015/−0.019/+0.007, по окнам
#: club −0.004, breaks −0.014, deep +0.051). Бутстрап по трекам: ``ambi`` 7.6…9.2, ``sinepad`` 7.3…9.5, ``warmpad``
#: 7.6…11.4. Остаток σ ≈ 0.09 — не пэд: бас-синт (``subbass`` на роботе богаче низом модели, ``dub`` беднее) и окно
#: deep (``sinepad``/``pumped16`` при 121 bpm — модель выше записи на 0.15, 3 трека); в таблицу не внесены — мало
#: треков, решение не меняют при ``a9_model_low`` 0.6.
#: 24.12 (rob_box_project#6884): таблица громкости занижала ``ambi`` на 5.5 дБ и ``warmpad`` на 1.4 (замер слал ноте не
#: те аргументы, что Renardo). Таблица исправлена, сдвиги уменьшены на ту же разницу (были 14.2 и 11.1, ``sinepad``
#: 8.3) — модель тех дропов не изменилась, а синты сошлись: 8.5…9.7 вместо 8.3…14.2.
PAD_ROBOT_DB: Mapping[str, float] = {"sinepad": 8.5, "warmpad": 9.7, "ambi": 8.7}
#: Пэд палитры без замера на роботе (``space``, ``strangerpulsepad``, ``strings``) — с запасом: A9-модель скорее
#: приглушит пэд, чем пропустит дроп без низа. 14.2 — худший сдвиг прежней таблицы (``ambi``); 24.12 (#6884) оставлен:
#: запись клуба 21.12 (``strings`` рисунком ``held``, бас ``tb303``) дала низ дропа 0.61 при модели 0.65–0.68 с 14.2
#: и 0.68–0.72 с 9.7.
PAD_ROBOT_DB_UNMEASURED = 14.2
#: Бас на роботе против NRT (#3457, приёмка 06.10, образ 2e0c03537): сдвиг дБ и доля низа < 150 Гц там, где запись
#: расходится с :data:`LAYER_MEASURED_DB`/:data:`LAYER_BANDS`; остальные басы — как NRT. ``dub`` (SynthDef: ``freq/4``,
#: энергия в 12–32 Гц) в 10 из 12 дропов приёмки дал суб 12–32 Гц −45…−53 дБ против −26…−40 у тех же нот в ser6/7/9,
#: текст программы ``dub`` в образах PR-8 и PR-10 одинаков — причина на стороне робота, не найдена. По 22 дропам
#: приёмки ``dub`` ведёт себя как слой середины: лучшая подгонка — доля низа 0.0 при +3 дБ (остаток модели по ``dub``
#: +0.010±0.121; «бас молчит» даёт +0.265 — отвергнуто).
#: ``jbass`` −6.5 (10 дропов той же приёмки) снят 24.12 (#6884): это бас двумя октавами ниже нот и с полосами той
#: высоты (0.994). На высоте нот NRT сыгранных рисунков ставит ``jbass`` на −0.9…+0.3 дБ от ``level_db``
#: (``riff`` +2.4) — как ``bass`` и ``subbass``.
BASS_ROBOT_DB: Mapping[str, float] = {"dub": 3.0}
BASS_ROBOT_LOW: Mapping[str, float] = {"dub": 0.0}
#: Бас семьи тембров держит низ дропа: доля низа на роботе (:func:`bass_low_on_robot`) не ниже этой (критерий палитры
#: ADR-0152 PR-6, #3430). 0.6 — на высоте нот (#6884; было 0.9 при ``bass``/``jbass`` на две октавы ниже нот): бас с
#: такой долей и чистой бочкой держит низ дропа 0.54–0.61 на записи робота 21.12 (клуб, ``jbass`` 0.69, ``tb303`` 0.51).
#: Исключения рисунка — ``tb303`` (0.51) и ``pulse`` (0.58), :data:`BASS_FIGURE_SYNTHS`.
BASS_MIN_LOW = 0.6


def bass_low_on_robot(synth: str) -> float:
    """Доля низа < 150 Гц баса ``synth`` на роботе: замер записи (:data:`BASS_ROBOT_LOW`), иначе NRT (``LAYER_BANDS``)."""
    return BASS_ROBOT_LOW.get(synth, LAYER_BANDS["bass"][synth][0])


#: A9-модель трека (ADR-0152 §4 п.2): доля низа каждого дропа в шкале робота (пэд — с :data:`PAD_ROBOT_DB`) —
#: ниже порога ``Style.a9_model_low`` пэд тише ступенями ``A9_STEP_DB`` до ``A9_PAD_FLOOR_DB`` от своей цели, затем
#: бас громче до ``A9_BASS_BOOST_DB`` (бас под сайдчейном на роботе тише модели на 6.7 дБ, #3430). Не дотянули —
#: трек играет, ``Mix.a9_model`` честно ниже порога. Ступень, поднимающая долю меньше ``A9_MIN_GAIN``, не
#: применяется: у баса с низом 0.6 на потолке ``amp`` (``retrobass`` при цели клуба −32) доля не растёт ни от пэда −12,
#: ни от баса — глушить пэд зря нельзя.
A9_MIN_GAIN = 0.005
A9_STEP_DB = 2.0
A9_PAD_FLOOR_DB = -12.0
A9_BASS_BOOST_DB = 4.0


@dataclass(frozen=True)
class BassFigure:
    """Рисунок баса (ADR-0152 §3.3): генератор — ``arrange.compose.BASS_GENERATORS[ключ]``.

    ``steps`` — шаги 16-х такта; ни один не на доле (там прямая бочка, ADR-0149 §3.4), нота кончается к следующему
    шагу рисунка или к доле. ``fifth_last`` — последняя нота такта — квинта аккорда, остальные — тоника.
    """

    steps: Tuple[int, ...]
    fifth_last: bool
    #: Акцент каждой ноты такта (``PitchEvent.accent``); пусто — первая нота 3, остальные 2.
    accents: Tuple[int, ...] = ()
    #: Номера нот такта, которые звучат октавой выше (если вышли бы в регистр баса; иначе — тоникой).
    lift: Tuple[int, ...] = ()
    #: Срез фильтра каждой ноты, Гц, на цикл ``2 × len(steps)`` нот (чётный такт, нечётный); пусто — без среза на ноту
    #: (общий свип секции ``Style.section_lpf``). Рисунок со своим срезом свип секции на басе заменяет.
    lpf: Tuple[float, ...] = ()
    #: Длина каждой ноты такта в 16-х (#3550); пусто — до следующего шага рисунка или до доли (``bass.note_beats``).
    #: Только у рисунка под бочку half-time (``reese``, dnb): бочка на шагах 0 и 10, а не на каждой доле, — нота
    #: тянется до следующей бочки, не до доли; правило «нота кончается к доле» (ADR-0149 §3.4) — для прямой бочки.
    lengths: Tuple[int, ...] = ()


def _acid_lpf(accents: Tuple[int, ...], low: float, high: float, accent_gain: float) -> Tuple[float, ...]:
    """Срез ``acid16``: треугольная волна по нотам двух тактов от ``low`` до ``high`` Гц, нота с акцентом 3 —
    на ``accent_gain`` шире; срез открывается к середине цикла и закрывается к его концу."""
    n = 2 * len(accents)
    out = []
    for i in range(n):
        wave = 1.0 - abs(2.0 * i / (n - 1) - 1.0)
        hz = (low + (high - low) * wave) * (accent_gain if accents[i % len(accents)] == 3 else 1.0)
        out.append(float(round(min(hz, LPF_TOP_HZ) / 10.0) * 10))
    return tuple(out)


_ACID_STEPS = (1, 2, 3, 5, 6, 7, 9, 10, 11, 13, 14, 15)  # 16-е мимо долей: на долях бочка (ADR-0149 §3.4)
_ACID_ACCENTS = (3, 2, 2) * 4
#: Рисунки баса: ``offbeat`` — «и» каждой доли, полдоли, тоника ×3 + квинта (как до PR-6); ``rolling8`` — восемь нот
#: такта тоникой без октавы, «и» и «а» каждой доли по 16-й: сама восьмая доли занята бочкой, поэтому ролл сдвинут
#: на «и». Звучащее время у обоих — полдоли на долю: модель громкости роли (бас звучит всю секцию) у них одна.
BASS_FIGURES: Mapping[str, BassFigure] = {
    "offbeat": BassFigure(steps=(2, 6, 10, 14), fifth_last=True),
    "rolling8": BassFigure(steps=(2, 3, 6, 7, 10, 11, 14, 15), fifth_last=False),
    # PR-8: бас ломаной бочки (``breakbeat``: шаги 0, 2, 10, 13) — ни одна нота не на шаге этой бочки и не на доле.
    "broken": BassFigure(steps=(1, 6, 9, 14), fifth_last=True),
    # PR-9: кислотная 16-я линия ``tb303`` — тоника на каждой 16-й мимо долей, акцент на первой 16-й каждой доли,
    # последняя 16-я доли — октавой выше, срез на каждую ноту волной в два такта (``lpf=[...]``).
    "acid16": BassFigure(steps=_ACID_STEPS, fifth_last=False, accents=_ACID_ACCENTS, lift=(2, 5, 8, 11),
                         lpf=_acid_lpf(_ACID_ACCENTS, 500.0, 2400.0, 1.5)),
    # ADR-0153 S2: 8-битный бас ``pulse`` — шаги ``rolling8``, каждая вторая нота октавой выше (тоника–октава).
    "octave8": BassFigure(steps=(2, 3, 6, 7, 10, 11, 14, 15), fifth_last=False, lift=(1, 3, 5, 7)),
    # #3550: тянущийся бас dnb под бочку half-time (шаги 0 и 10): нота с шага 2 до бочки на 10 (2 доли) и с 11 до
    # бочки следующего такта (1¼ доли) — гул под брейком, а не короткие удары ``broken`` (у breaks и dnb был один
    # рисунок — офлайн-S7 20.12 сливал эти стили сильнее всех пар).
    "reese": BassFigure(steps=(2, 11), fifth_last=True, lengths=(8, 5)),
    # #6884 (ревью аранжировщика Б3): второй рисунок breaks — фанковые синкопы с октавными «попами» (ноты на «а» 1-й,
    # «и» 2-й, «е» 3-й, «и» и «а» 4-й доли; 3-я и 5-я — октавой выше): мимо ломаной бочки (0, 2, 10, 13) и бочки
    # пика (0, 8), ни одной ноты на доле. Звучит 2 доли на такт — как ``broken`` (2½), а не вдвое меньше.
    "pops": BassFigure(steps=(3, 6, 9, 14, 15), fifth_last=False, accents=(3, 2, 3, 2, 3), lift=(2, 4)),
    # #6884 Б4: оффбит октавами (итало/synthwave) — шаги ``offbeat``, «и» 2-й и 4-й доли октавой выше (тоника–октава),
    # без квинты. Звучащее время то же, что у ``offbeat`` (полдоли на долю): модель громкости роли одна.
    "octoff": BassFigure(steps=(2, 6, 10, 14), fifth_last=False, lift=(1, 3)),
}
#: Рисунок баса ↔ синт (ADR-0152 PR-9, одна таблица): рисунок из таблицы звучит только перечисленными синтами, а
#: синт из таблицы — только рисунками, которые его называют (``arrange.mix.bass_pair_ok``). ``tb303`` держит низ на
#: 0.51 (:data:`LAYER_BANDS`) — соло-линия ``acid16`` с огибающей на ноту, а не ровный бас ``offbeat``/``rolling8``.
#: ``pulse`` (ADR-0153 S2, chiptune) — только октавами ``octave8``: низ 0.58, на потолке ``amp`` на 5.5 дБ тише цели
#: роли — звук жанра поверх бочки, а не опора дропа (``square`` ещё на 8.7 дБ тише — не взят).
BASS_FIGURE_SYNTHS: Mapping[str, Tuple[str, ...]] = {"acid16": ("tb303",), "octave8": ("pulse",)}
#: Басовые линии (ADR-0153 S4) — генераторы без рисунка шагов :data:`BASS_FIGURES`: ``walking`` — четверти на долях
#: (тон аккорда, тоны аккорда, подход к следующему такту на 4-й доле), бочка стиля их не исключает.
#: ``riff`` (ADR-0153 S5, рок) — восьмые по риффу стиля (``Style.bass_riffs``) на тонах аккорда такта; с бочкой рока
#: совпадает по замыслу (бас и бочка рока играют вместе). ``twofeel`` (rob_box_project#6884, джаз) — «на две»: тон такта
#: и квинта половинными, каждый второй такт — подход к следующему на 4-й доле.
BASS_LINES: Tuple[str, ...] = ("walking", "riff", "twofeel")


@dataclass(frozen=True)
class KickSound:
    """Сэмпл бочки ``play(symbol, sample=N)`` и его замер на роботе (запись ``jack_rec``, бочка одна, 4/4 @130)."""

    symbol: str
    sample: int
    file: str  # имя в ``0_foxdot_default/x/upper`` (сортировка Renardo ``_getFileInDir``)
    #: Энергия удара против ``X:0`` по файлу — поправка к модели ``four_on_floor``; только у бочек клуба, у прочих 0.0
    #: (уровень — замер :data:`FILE_LOUDNESS_DB`).
    loudness_offset_db: float
    low: float  # доля энергии записи < 250 Гц
    sub: float  # доля энергии записи < 120 Гц
    #: ``False`` — записи с робота нет: ``low`` — доля < 200 Гц ФАЙЛА (опись сэмплов 05.10, ``scan.json``), ``sub``
    #: неизвестна (``nan``).
    measured: bool = True
    #: Бочка — файл пака (ключ :data:`SAMPLE_CATALOG`, ADR-0153 S4): играет ``loop(файл)``, а не ``play(символ)``;
    #: ``symbol``/``sample`` не используются.
    pack: str = ""


#: Бочки, замеренные 02.10.2026 (Vision Pi, ``jack_rec``). ``X`` без ``sample=`` на роботе звучит щелчком:
#: < 250 Гц 0.3 %, > 2 кГц 98 % записи, хотя файл ``000_Kick_HSS2_NoN.wav`` на 99 % ниже 250 Гц (причина не
#: найдена, находка #3312). ``X:12`` — 94.5 % записи ниже 250 Гц, 5.5 % середины (атака), без гула 808.
#: PR-4 (ADR-0152 §3.4, #3435): ещё три из ``x/upper`` — замер 06.10 ``scripts/music/kicks_probe.sh`` (Vision Pi,
#: ``jack_rec`` 8 с, одна бочка 4/4 @130; ``X:12`` воспроизвёл 02.10: 0.941/0.853 против 0.945/0.862). Отбор по
#: описи сэмплов (длина 0.15–0.6 с, низ файла ≥ 0.85, центроид < 100 Гц) и по замеру: доли < 250/< 120 Гц ≥ 0.8/0.6,
#: > 2 кГц ≈ 0 (щелчка нет), пик в лимитере −7.0 дБ у всех (``deep`` −7.8). ``loudness_offset_db`` = 0.98 + RMS записи
#: кандидата − RMS ``X:12`` (−23.5 дБ): ``deep`` +0.4, ``techno`` −0.5, ``garage`` −1.9. Лицензии пака
#: ``0_foxdot_default`` Renardo в основном CC0 — файл за файлом не проверялись.
KICK_SOUNDS: Mapping[str, KickSound] = {
    "house": KickSound("X", 12, "012_Kick_House_GhostFader.wav", 0.98, 0.945, 0.862),
    "deep": KickSound("X", 3, "003_Kick_AK_GhostFader.wav", 1.38, 0.999, 0.938),
    "techno": KickSound("X", 30, "030_Kick_KHS_TechnoV1.wav", 0.48, 0.985, 0.803),
    "garage": KickSound("X", 18, "018_Kick_Garage_GhostFader.wav", -0.92, 0.943, 0.806),
    # ADR-0153 S1, стиль ``rave``: жёсткие бочки из ``a/upper`` (символ ``A``) и ``w/upper`` (``W``) пака
    # ``0_foxdot_default``. Отбор по описи 05.10 (``scan.json``, файл, не запись): длина 0.4–0.5 с, доля < 200 Гц
    # ≥ 0.8, > 4 кГц ≈ 0, центроид < 120 Гц; номер файла — индекс в отсортированной папке (как у ``X``), разный у
    # всех бочек таблицы.
    "hardtechno": KickSound("A", 17, "017_Kick_DistHardcord_Jochnhardtechno.wav", 0.0, 0.989, math.nan, False),
    "hardstyle": KickSound("A", 14, "014_Kick_DistHardstyle_Harddancewarrior.wav", 0.0, 0.962, math.nan, False),
    "hardcore": KickSound("A", 15, "015_Kick_DistHardcore_NoN.wav", 0.0, 0.819, math.nan, False),
    "acid": KickSound("W", 1, "001_Kick_KickAcid_Blackie666.wav", 0.0, 0.996, math.nan, False),
    # ADR-0153 S4, стиль ``lofi``: мягкие бочки паков (:data:`PACK_DRUMS`) — ``low`` = доля < 200 Гц файла (08.10).
    "jazz": KickSound("", 0, "bd_jazz.flac", 0.0, 0.997, math.nan, False, pack="sonicpi_bd_jazz"),
    "soft": KickSound("", 0, "drum_bass_soft.flac", 0.0, 0.986, math.nan, False, pack="sonicpi_drum_bass_soft"),
    "acoustic": KickSound("", 0, "19-KdrumL-KdrumL.flac", 0.0, 0.978, math.nan, False, pack="muldjord_kdruml_19"),
    # ADR-0153 S5, стиль ``rock``: бочки рок-кита Muldjord, ``low`` = доля < 200 Гц файла (робот 08.10).
    "rock_l": KickSound("", 0, "20-KdrumL-KdrumL.flac", 0.0, 0.976, math.nan, False, pack="muldjord_kdruml_20"),
    "rock_r": KickSound("", 0, "20-KdrumR-KdrumR.flac", 0.0, 0.989, math.nan, False, pack="muldjord_kdrumr_20"),
    "rock_r2": KickSound("", 0, "21-KdrumR-KdrumR.flac", 0.0, 0.987, math.nan, False, pack="muldjord_kdrumr_21"),
    # #3550 (S7 08.10: шесть электронных стилей неотличимы — synthwave брал клубные ``deep``/``house``, breaks и dnb —
    # клубные ``techno``/``garage``): у каждого электронного стиля свои бочки пака Sonic Pi, пулы не пересекаются.
    # ``low`` — доля < 200 Гц ФАЙЛА (Vision Pi 08.10, ``soundfile``). Записи робота 08.10 (4/4 @130, ``amp`` 1) — после
    # мастера: он сжимает разницу бочек втрое, поэтому уровень берётся не из них, а из :data:`FILE_LOUDNESS_DB`.
    # synthwave — драм-машина 80-х (808, чистый саб); chiptune — короткие «щелчки» 0.10–0.13 с без хвоста; breaks —
    # плотные «акустические» удары брейка; dnb — короткий тугой удар под амен.
    "tr808": KickSound("", 0, "bd_808.flac", 0.0, 0.999, math.nan, False, pack="sonicpi_bd_808"),
    "pure": KickSound("", 0, "bd_pure.flac", 0.0, 1.000, math.nan, False, pack="sonicpi_bd_pure"),
    "chip": KickSound("", 0, "bd_chip.flac", 0.0, 0.990, math.nan, False, pack="sonicpi_bd_chip"),
    "zum": KickSound("", 0, "bd_zum.flac", 0.0, 0.942, math.nan, False, pack="sonicpi_bd_zum"),
    "heavy": KickSound("", 0, "drum_heavy_kick.flac", 0.0, 0.990, math.nan, False,
                       pack="sonicpi_drum_heavy_kick"),
    "fat": KickSound("", 0, "bd_fat.flac", 0.0, 0.949, math.nan, False, pack="sonicpi_bd_fat"),
    "tek": KickSound("", 0, "bd_tek.flac", 0.0, 0.976, math.nan, False, pack="sonicpi_bd_tek"),
    "sone": KickSound("", 0, "bd_sone.flac", 0.0, 0.997, math.nan, False, pack="sonicpi_bd_sone"),
    # rob_box_project#6884 Б2 (ревью: «по 2 бочки на стиль»): ещё шесть бочек Sonic Pi, пулы стилей по-прежнему не
    # пересекаются — synthwave +``gas`` (чистый саб 0.45 с), +``boom`` (808-«бум», хвост режет sus ноты);
    # chiptune +``ada`` (щелчок 0.10 с); breaks +``bass_hard``, +``zome`` (плотные удары); dnb +``klub`` (тугой
    # короткий). ``low`` — доля < 200 Гц файла (каталог Б1).
    "gas": KickSound("", 0, "bd_gas.flac", 0.0, 1.000, math.nan, False, pack="sonicpi_bd_gas"),
    "boom": KickSound("", 0, "bd_boom.flac", 0.0, 1.000, math.nan, False, pack="sonicpi_bd_boom"),
    "ada": KickSound("", 0, "bd_ada.flac", 0.0, 0.999, math.nan, False, pack="sonicpi_bd_ada"),
    "bass_hard": KickSound("", 0, "drum_bass_hard.flac", 0.0, 1.000, math.nan, False,
                           pack="sonicpi_drum_bass_hard"),
    "zome": KickSound("", 0, "bd_zome.flac", 0.0, 0.992, math.nan, False, pack="sonicpi_bd_zome"),
    "klub": KickSound("", 0, "bd_klub.flac", 0.0, 1.000, math.nan, False, pack="sonicpi_bd_klub"),
}


def kick_of(symbol: str, sample: int, pack: str = "") -> Optional[str]:
    """Имя бочки :data:`KICK_SOUNDS` по символу ``play()`` и номеру файла, а бочки-файла пака — по ``pack`` (ключ
    каталога); нет такой — ``None``."""
    if pack:
        return next((name for name, k in KICK_SOUNDS.items() if k.pack == pack), None)
    return next((name for name, k in KICK_SOUNDS.items()
                 if not k.pack and (k.symbol, k.sample) == (symbol, sample)), None)

#: Панорама (перенос таблиц ``core/club_stereo``): вынос хэтов/клэпа от центра (0.4: заметно, но не «в одну
#: колонку»), полуширина и период (доли) треугольного качания пэда v1 (``club_stereo.pad_pan``; в v2 пэд — два голоса).
PAN_HATS = 0.4
#: psr-пул DJ_Dave — два голоса на полных L/R, как ``jux`` Strudel (#3424): при выносе 0.4 корреляция голосов с
#: Хаасом ≈ cos(0.4·π/2) = 0.81, при 1.0 — ≈ 0 (Хаас 15 мс декоррелирует удары); слой на 6 дБ ниже бочки — ширина
#: возвращается без басов и бочки в стороне.
PAN_PSR = 1.0
PAN_PAD_WIDTH = 0.6
PAD_PAN_BEATS = 32

# ── Стерео v2 (PR-9, ADR-0149 §3.9): ширина от декоррелированного материала, низ в центре ──────────────────────────
#: Почему не панорама: панорама моносигнала даёт корреляцию L/R 1.00 (замер PR-8: LR 1.00, Side/Mid −31 дБ против
#: 0.04 и −0.4 дБ у эталона). Пэд — два голоса как ``Player.spread()`` Renardo (``pan=(-w, w)``, ``pshift=(0, d)``),
#: второй ещё и позже на Хаас — пересборка образа не нужна. Стерео-реверба НЕТ: эффект ``room2`` Renardo (FreeVerb2)
#: на роботе глушит ВЕСЬ выход, пока звучит хоть одна нота с ним (замер 02.10: −180 dBFS, ``late``/``/fail`` 0;
#: с ``revatk=0.01`` то же) — собственный ``rbx_verb2.scd`` требует пересборки (ADR-0149 §3.9, остаток PR-9).
#: Выход робота — ReSpeaker 16 кГц: выше 8 кГц не слышно, поэтому ширина делается в середине (пэд), а не «воздухом».
#: Бочка и бас в таблицу не входят (центр, I11).
PAD_SPREAD = 1.0  # полуширина двух голосов пэда (как spread() Renardo; 0.9 дал Side/Mid −8.6 дБ под бочкой)
PAD_DETUNE = 0.125  # 1/8 полутона (ADR-0149 §3.6; spread() Renardo — то же)
PAD_HAAS_MS = 15.0  # Хаас 12–20 мс (§3.9)
HAAS_MAX_MS = 30.0  # больше — уже слышимое эхо, а не ширина
#: Роль → поля ``model.Stereo``. Клэп/перкуссия начинают с другой стороны, чем хэты (сумма двух слоёв не перекошена).
_CLUB_STEREO: Mapping[str, Mapping[str, float]] = {
    "hats": {"pan": PAN_HATS, "first": 1},
    "clap": {"pan": PAN_HATS, "first": -1},
    "perc": {"pan": PAN_HATS, "first": -1},
    "pad": {"pan": PAD_SPREAD, "detune": PAD_DETUNE, "haas_ms": PAD_HAAS_MS},
    # psr-пул DJ_Dave (PR-3d): два голоса L/R с Хаасом (аналог ``jux``). Смена стороны по ударам под сайдчейном
    # перекосила бы баланс: огибающая громче на нечётных 16-х, а они всегда на одной стороне.
    "sample": {"pan": PAN_PSR, "haas_ms": PAD_HAAS_MS},
}  # лида нет: на оси (§3.9)
#: Ширина синта поверх ширины роли стиля (#3458): моно-середина ``hard`` держала корреляцию L/R дропов приёмки 06.10
#: на 0.74–0.93 (8 дропов ``киберпанк``): корреляция середины 150–2000 Гц 0.62–0.80 против 0.15 у прочих (там середину
#: держат два голоса пэда и psr), а LR дропа ≈ доля низа × 1 + доля середины × LR середины. Лиды ``blip``/``cs80lead``/
#: ``hoover`` — два голоса как пэд. ``tb303`` (половина энергии в середине) — два голоса на полных L/R с расстройкой БЕЗ
#: Хааса: за 16-ю (≈ 0.11 с) расстройка 1/8 тона сдвигает фазу на 80 Гц на ≈ 0.04 оборота (низ в обоих каналах один —
#: центр, как I11, без гребёнки задержки), а на 1 кГц — на ≈ 0.8 оборота (середина расходится). Остальные басы и бочка
#: — в центре (``model.validate``).
SYNTH_STEREO: Mapping[str, Mapping[str, float]] = {
    **{lead: {"pan": PAD_SPREAD, "detune": PAD_DETUNE, "haas_ms": PAD_HAAS_MS} for lead in ("blip", "cs80lead", "hoover")},
    "tb303": {"pan": PAD_SPREAD, "detune": PAD_DETUNE},
}

__all__ += [
    "AMP_EXPONENT", "DJ_LEVELER", "DRUM_LOUDNESS_KEY", "KICK_SOUNDS", "kick_of",
    "HAAS_MAX_MS", "KickSound", "LANE_DB_AT_UNIT", "LAYER_MEASURED_DB", "LOUDNESS_SOURCE", "LPF_OPEN",
    "HPF_IN_HZ", "HPF_OPEN",
    "LPF_RANGE_HZ", "LPF_TOP_HZ", "Look", "MASTER_DEFAULTS", "MAX_LAYER_AMP", "SET_LEVELER", "SPEECH_DUCK", "TRIM_LAG_S",
    "VOICE_DUCK", "VOICE_DUCK_HOLD_S", "VOICE_DUCK_MAX_S",
    "PAD_DETUNE", "PAD_HAAS_MS", "PAD_PAN_BEATS", "PAD_SPREAD", "PAN_HATS", "PAN_PAD_WIDTH", "SYNTH_STEREO",
    "SECTION_TRIM_DB", "SIDECHAIN_SHAPE", "THEME_TIMBRE", "family_of", "PAD_FIGURES", "PadFigure", "PAD_ROBOT_DB",
    "PAD_ROBOT_DB_UNMEASURED", "BASS_ROBOT_DB", "BASS_ROBOT_LOW", "BASS_MIN_LOW", "bass_low_on_robot",
    "A9_MIN_GAIN", "A9_STEP_DB",
    "A9_PAD_FLOOR_DB", "A9_BASS_BOOST_DB", "PAN_PSR", "BASS_FIGURES", "BASS_FIGURE_SYNTHS", "BassFigure", "FormSpec",
    "BASS_LINES", "FILE_LOUDNESS_DB", "FILE_SCALE_DB", "LOOP_LOW", "PACK_DRUM_FRAME", "LOUDNESS_FRAME_BPM",
]


# ── Стили аранжировщика (ADR-0153 §2.1, S0): стиль — запись таблицы, генераторы ``arrange`` — функции от неё ──────

#: Форма клубного трека (ADR-0149 §3.3, PR-3a): (имя, такты, энергия 0..10, роли). Имена секций — ключи развития
#: хука ``arrange.hook.DEVELOPMENT``. Интро и аутро поделены под блэнд (``model.blend_bars``, ``Style.blend``):
#: входящий трек начинает хэтами и пэдом под хвостом уходящего, бочка и бас входят ровно на такте свопа — там, где
#: их снимает уходящий. Энергия секции — ось вида (``Style.looks``, PR-7): интро/аутро (блэнд) — ровная прямая
#: бочка, build 4..7, дроп ≥ 7 — полный «насос».
_CLUB_BLEND = (8, 4)  # (phrase_bars, bass_swap_bar) блэнда двух дек (ADR-0149 §3.12, PR-8)
_CLUB_DRUMS = frozenset({"kick", "hats"})
_CLUB_FULL = _CLUB_DRUMS | {"clap", "bass", "pad", "lead"}
FormSpec = Tuple[Tuple[str, int, int, frozenset], ...]
#: Хвост всех форм клуба (блэнд ``Style.blend``): outro с ударными и басом, затем хэты и пэд — входящий трек
#: начинает хэтами и пэдом под ним. В хвосте нет лида; ``outro`` длиннее 4 тактов (``long64``) блэнда не касается.
_CLUB_TAIL: FormSpec = (
    ("outro", 8 - (_CLUB_BLEND[0] - _CLUB_BLEND[1]), 2, _CLUB_DRUMS | {"bass", "pad"}),
    ("outro_tail", _CLUB_BLEND[0] - _CLUB_BLEND[1], 1, frozenset({"hats", "pad"})),
)
_CLUB_INTRO: FormSpec = (
    ("intro", _CLUB_BLEND[1], 2, frozenset({"hats", "pad"})),
    ("intro_low", _CLUB_BLEND[0] - _CLUB_BLEND[1], 2, _CLUB_DRUMS | {"bass", "pad"}),
)
# Состав растёт по форме: build без баса — низ возвращается ударом в дроп; брейк-луп (``Style.layer_sections``)
# вступает только во втором дропе — он плотнее первого. До этой правки build и оба дропа играли одним составом
# и на записи не различались (робот 05.10: build −23.9 дБ, дроп −24.5, drop2 −26.0; слух Шифу и отзыв
# эксперта: «нет восхождения, кульминации»).
_CLUB_BUILD: FormSpec = (("build", 8, 5, _CLUB_FULL - {"bass"}),)
_CLUB_DROP: FormSpec = (("drop", 8, 8, _CLUB_FULL),)
_CLUB_BREAK: FormSpec = (("break", 8, 4, frozenset({"hats", "pad", "lead"})),)
_CLUB_DROP2: FormSpec = (("drop2", 8, 9, _CLUB_FULL),)
#: Формы клубного трека (ADR-0152 §3.5, PR-7): имя → секции ``(имя, такты, энергия 0..10, роли)``. Имена секций —
#: ключи развития хука ``arrange.hook.DEVELOPMENT``, дуги ``SECTION_TRIM_DB``, LPF ``section_lpf`` и слоёв
#: ``layer_sections``. Блэнд — свойство пары форм: у каждой интро 4+4 и хвост outro/outro_tail 4+4 (``model.blend_bars``,
#: проверено на всех парах ``test_forms``). Энергия секции — ось вида (``Style.looks``): интро/аутро (блэнд) — ровная
#: прямая бочка, build 4..7, дроп ≥ 7 — полный «насос».
#:  * ``club48`` — база: build, drop, break, drop2 (48 тактов);
#:  * ``short32`` — «проходной» трек без брейка и второго дропа (32);
#:  * ``long64`` — пик сета: два подъёма и длинный брейк под ``held`` (64, outro 8);
#:  * ``dropfirst48`` — дроп сразу после интро (такт 8, ~14 с при 138 BPM, а не такт 16), build — перед вторым
#:    дропом (#3427): тему человек ждёт сразу. Это форма первого трека сета (``Style.opening_form``).
_CLUB_FORMS: Mapping[str, FormSpec] = {
    "club48": (*_CLUB_INTRO, *_CLUB_BUILD, *_CLUB_DROP, *_CLUB_BREAK, *_CLUB_DROP2, *_CLUB_TAIL),
    "short32": (*_CLUB_INTRO, *_CLUB_BUILD, *_CLUB_DROP, *_CLUB_TAIL),
    "long64": (*_CLUB_INTRO, *_CLUB_BUILD, *_CLUB_DROP, *_CLUB_BREAK,
               ("build2", 8, 6, _CLUB_FULL - {"bass"}), *_CLUB_DROP2,
               ("break2", 4, 4, frozenset({"hats", "pad", "lead"})),
               ("outro", 8, 2, _CLUB_DRUMS | {"bass", "pad"}), _CLUB_TAIL[1]),
    "dropfirst48": (*_CLUB_INTRO, *_CLUB_DROP, *_CLUB_BREAK, *_CLUB_BUILD, *_CLUB_DROP2, *_CLUB_TAIL),
}
_CLUB_OPENING_FORM = "dropfirst48"
#: Тема целиком (ADR-0154 PR-7; запрос Шифу 07.10 «хотел бы услышать всю тему горного короля»): в этой секции формы
#: хук уступает теме — мелодии фраза за фразой (тематическая секция материала партитуры или вся RTTTL-мелодия), а не
#: 4–8 тактам хука; секция растягивается на длину темы, остаток секции — хук. Гармония и бас — на всю длину темы.
THEME_SECTION = "drop"
#: Потолок темы в тактах клуба: тема длиннее режется по концу фразы.
THEME_MAX_BARS = 32
#: Главный мотив материала по RTTTL-эталону того же произведения (отзыв Шифу 07.10 «это не совсем горный король»):
#: контур первых ``THEME_REF_NOTES`` нот эталона ищется в голосах материала (``hook.for_theme``); годность — доля
#: эталона в выравнивании нот с пропусками (``arrange/theme_align``, #3573) — не меньше ``THEME_REF_MATCH_MIN``:
#: хук и тема оттуда, меньше — материал не узнаётся, трек на RTTTL-хуке. Цифры Грига ниже — по прежнему точному
#: окну. Григ
#: (pdmx QmT5K8df…, QmRTWPHs…, Qme7zppV…) — 1.00, QmYe6duX… — 0.91; QmXXdTmX… — 0.64 (тема во внутреннем голосе,
#: его в материале нет).
THEME_REF_NOTES = 12
THEME_REF_MATCH_MIN = 0.8
#: Тот же порог для ОДИНОЧНОЙ пьесы (``request_music``, ADR-0157 §8 В1, предложение до прогона на фронте): партитура,
#: если годность не меньше, иначе RTTTL того же произведения. Прогон 09.10: лучшая из 8 партитур «Токкаты» — 0.73 при
#: 0.8, все 8 отвергнуты. В сете остаётся :data:`THEME_REF_MATCH_MIN`.
#: #3573: порог НЕ пересчитан — чистого разделения на размеченном наборе (15 партитур «Токкаты», 4 эталона робота,
#: ``test_theme_align.py``) нет. Новая годность: 6 строго размеченных BWV 565 — 0.83…1.00, чужие 0.62…0.83 (фуга
#: BWV 564 ``jNAdByZX`` — 0.83, как у BWV 565). При 0.7 проходят все BWV 565 и 6 из 8 чужих, при 0.8 — все BWV 565 и
#: одна чужая; прежнее точное окно: 0.64 у пяти BWV 565 (отвергнуты), до 0.73 у чужих.
CLASSIC_REF_MATCH_MIN = 0.7
#: Ось ``HistoryKey.kit`` (= ``music_history.kit``) песен одиночного заказа: по ней classic-путь читает, что он уже
#: играл (ADR-0157 §2.3, ADR-0146 для одиночных пьес).
CLASSIC_HISTORY_KIT = "classic_v2"
#: Тональность в названии пьесы («Токката ре минор») — слот, не слова поиска: «минор» → «minor» находил «Minority»
#: (прогон 09.10 #17). Ноты, знаки и лады по-русски → тоника (полутоны от C) / сдвиг / лад.
KEY_NOTE_WORDS: Mapping[str, int] = {"до": 0, "ре": 2, "ми": 4, "фа": 5, "соль": 7, "ля": 9, "си": 11}
KEY_SIGN_WORDS: Mapping[str, int] = {"диез": 1, "бемоль": -1}
KEY_MODE_STEMS: Mapping[str, str] = {"мажор": "major", "минор": "minor"}
#: Лад в названии партитуры/записи («Toccata and Fugue in D Minor», «d-moll»): слово названия → лад слота.
KEY_TITLE_MODES: Mapping[str, str] = {"minor": "minor", "moll": "minor", "major": "major", "dur": "major"}

# ── Выбор произведения среди кандидатов (ADR-0157 §2.2, §3.3, PR-3) ──
#: Веса признаков детерминированного ``choice.DeterministicChooser``: ``score = Σ вес·признак``; ``recent`` — штраф
#: за недавнее исполнение (1.0 — последнее, убывает к :data:`HOOK_FRESH_SETS`-му).
#: #3577 (прогон 12.10: «сыграй Баха» ×3 по рейтингу → Little Prelude BWV 924, хоралы, концерт на 760 долей):
#: ``known`` — узнаваемое произведение (у партитуры есть RTTTL-хук того же произведения или её много смотрели в PDMX,
#: :func:`works.known_work`), вес выше ``rating`` — рейтинг PDMX у малоизвестного и у шлягера один (4.7–4.9);
#: ``long`` — штраф длинной формы одиночной пьесы (:func:`works.long_form`): 760–1024 долей — восемь минут ожидания
#: конца и ``players_aligned=False`` на старте.
CHOOSER_WEIGHTS: Mapping[str, float] = {"title_match": 3.0, "composer_match": 2.0, "fit": 1.0, "recent": -2.0,
                                        "rating": 0.5, "known": 2.0, "long": -1.5}
#: Шкала узнаваемости по просмотрам PDMX (``score_index.n_views``): не больше нижней границы — 0, не меньше верхней —
#: 1, между — по логарифму. Индекс робота 12.10 (138 627 партитур): медиана 5 просмотров, 90-й перцентиль 292, 99-й —
#: 5 316; у Баха топ — Prelude BWV 846 (511 тыс.), Toccata BWV 565 (226 тыс.), Goldberg (165 тыс.).
KNOWN_VIEWS_FLOOR = 1_000
KNOWN_VIEWS_FULL = 100_000
#: Длина одиночной пьесы в долях (четвертях), с которой начинается штраф ``long``: признак растёт от 0 до 1 на отрезке
#: ``[PIECE_LONG_BEATS, 2·PIECE_LONG_BEATS]`` (384 доли ≈ 3–4 мин при 100–120 BPM; прогон 12.10 — 760 и 1024 доли).
PIECE_LONG_BEATS = 384
#: Окно счётчика «сколько раз уже играли» (#3564, решение Шифу 12.10: на второй «сыграй Баха» Jev должен знать, сколько
#: раз его уже запускали): сутки — «сессия» человека у робота; дольше — давнее, не повтор. Счётчик — подпись для модели
#: (``choice.Plays``); штраф в очках остаётся функцией признака ``recent`` (последние :data:`HOOK_FRESH_SETS`).
PLAY_COUNT_WINDOW_SEC = 24 * 3600
#: Сколько последних записей истории читать под счётчик (за окно одиночных пьес столько не бывает).
PLAY_HISTORY_LIMIT = 50
#: Разрыв первого и второго кандидата, с которого ответ однозначен: модельный провайдер не зовётся (§3.3).
CHOOSER_CLEAR_GAP = 1.0
#: Дедлайн модельного выбора внутри бюджета быстрого старта 2.5 с (#3491); истёк — детерминированный ответ.
#: 900 мс (#3564, решение Шифу 13.10): живые замеры Jev 430–560 мс, а на заказах с длинным списком кандидатов
#: («сыграй Баха») ответ 506–512 мс стабильно отваливался по прежнему 500 мс. Нет ответа за 900 — фолбэк.
CHOOSER_DEADLINE_MS = 900
#: Дедлайн LLM-ступени цепочки (#3564, решение Шифу 13.10): DeepSeek отвечает 0.93–1.29 с, 900 мс его резали бы всегда;
#: 2 с - потолок ступени. Цепочка Jev (900) → LLM (2000) в худшем случае ждёт 2.9 с, затем кубик кода.
CHOOSER_LLM_DEADLINE_MS = 2000
#: Сколько заказ одиночной пьесы ждёт LLM-разбора фразы в слоты (#3609, ADR-0157 §2.1): только когда в названии
#: остались слова, которых каталог не знает; не уложилась — код-разбор, опоздавший ответ ложится в кэш разборов.
#: Тот же провайдер, что у LLM-ступени выбора (DeepSeek, 0.93–1.29 с на выбор, #3564).
REQUEST_SLOTS_WAIT_MS = 1500
#: Дедлайн самого вызова LLM-разбора в фоне: после :data:`REQUEST_SLOTS_WAIT_MS` ответ идёт только в кэш.
REQUEST_SLOTS_CALL_MS = 8000
#: Код не понял, что названо (#4016: непонятых слов больше понятых, по звучанию в архиве не нашлось, LLM не
#: подтвердила): фраза кода со словами, как услышаны, — вместо поиска по одним понятым словам («раннинг ап дэд хилл» →
#: «хилл» → «King Of The Hill»). ``{heard}`` — слова названия из заказа.
REQUEST_SLOTS_DOUBT_TEXT = "Не уверен, что это за песня — «{heard}»?"
#: Совпадение названия кандидата со словами заказа: все слова (и тональность, если названа) / слова без тональности
#: или не все / нет.
TITLE_EXACT, TITLE_PARTIAL = 1.0, 0.5
#: Партитур-кандидатов произведения на заказ: перебор с проверкой годности ≈ 80 мс на партитуру (прогон 09.10:
#: 8 шт. за 0.66 с), бюджет старта 2.5 с.
WORK_SCORE_CANDIDATES = 8
#: Температура «кубика» кода — последней ступени цепочки выбора пьесы Jev → LLM → код (решение Шифу 13.10, #3564):
#: вероятность кандидата ∝ ``exp(score / T)``. T = 1 очко: каждое очко кода — множитель e, поэтому недавний повтор
#: (штраф до −2) выпадает в ≈7 раз реже равного свежего, кандидат без совпадения названия (−3) — в ≈20 раз реже, а
#: соседи в пределах ``CHOOSER_CLEAR_GAP`` (разрыв < 1) — сопоставимо часто: «сыграй Баха» не залипает на одной пьесе.
#: Однозначный ответ (разрыв ≥ ``CHOOSER_CLEAR_GAP``) кубик не трогает — его отдаёт код сразу.
CHOOSER_DICE_TEMPERATURE = 1.0
#: Длина формы клуба — кратна периоду рисунков ударных (16 тактов) и не длиннее потолка: тема растит трек
#: 48 → 64 → 80 тактов, а не бесконечно (``model.BARS_TOTAL``).
FORM_BARS_STEP = 16
TRACK_MAX_BARS = 80
#: Энергия трека 1..5 (``ENERGY_WAVE``) → формы, из которых выбирает план (со штрафом за недавние): проходные —
#: на спаде и в начале, ``long64`` — только у пика; ``dropfirst48`` — со середины волны.
_CLUB_ENERGY_FORMS: Mapping[int, Tuple[str, ...]] = {
    1: ("short32", "club48"), 2: ("short32", "club48"), 3: ("short32", "club48", "dropfirst48"),
    4: ("short32", "club48", "dropfirst48", "long64"), 5: ("long64", "club48", "dropfirst48"),
}
#: Секции слоёв DJ_Dave (``arrange.samples``, PR-3d): psr-слой — build, дропы и break; брейк-луп — только второй
#: дроп (им он плотнее первого); FX — первая доля дропов (в блэнде PR-8 intro/outro звучат на двух деках).
_CLUB_LAYER_SECTIONS: Mapping[str, Tuple[str, ...]] = {"sample": ("build", "build2", "drop", "break", "break2", "drop2"),
                                                       "loop": ("drop2",), "fx": ("drop", "drop2")}
#: Прогрессии club по ступеням лада, аккорд на 2 такта (8-тактовая петля).
#: Приёмка 02.10 (A13): при четырёх прогрессиях одна занимала 5 треков из 10 — пул расширен до восьми.
_CLUB_PROGRESSIONS: Tuple[Tuple[int, ...], ...] = (
    (0, 5, 2, 6), (0, 3, 5, 4), (0, 5, 3, 4), (0, 6, 5, 6),
    (0, 2, 6, 5), (0, 3, 6, 2), (0, 4, 5, 3), (0, 6, 3, 5),
)


@dataclass(frozen=True)
class GenreWindow:
    """Жанровое окно клуба (ADR-0152 §3.5, PR-8): данные, которыми сет подменяет поля :class:`Style`
    (:func:`genre_style`).

    Окно выбирает план на СЕТ (``SetPlan.genre``, один темп и один грув на сет, ADR-0149 I7), внутри сета оно не
    меняется. Это ось «жанр клуба» и не стиль (ADR-0153: ``Style`` — набор таблиц; окна — подвыбор внутри стиля).
    ``pad_figures`` — пул с повторами: повтор = вес выбора (``weighted_pick`` берёт каждую запись пула отдельно).
    """

    bpm: Tuple[int, int]
    kick_pool: Tuple[str, ...]
    looks: Tuple[Tuple[int, Look], ...]
    bass_figures: Tuple[str, ...]  # ни один шаг рисунка баса не совпадает с шагом рисунка бочки дропа окна
    pad_figures: Tuple[str, ...]
    # Подстиль со своей нормой низа (ADR-0153 S5: classic rock 0.37, grunge 0.66 по эталонам 07.10): уровни ролей и
    # порог A9-модели окна; ``None`` — поля стиля.
    role_level_db: Optional[Mapping[str, float]] = None
    a9_model_low: Optional[float] = None


#: Окна клуба. ``club`` — сегодняшние таблицы (``_CLUB_*``); ``deep`` — мягкие бочки, пэд ``held``/``pumped16``
#: чаще. Пулы бочек — подмножества :data:`KICK_SOUNDS`; темпы окон — решение координатора (deep 120–126: 128 уже окно
#: ``club``). Окна ``breaks`` (ADR-0152 PR-8: ломаная бочка в дропе) у клуба больше нет (#3550): с ADR-0153 S3 ломаный
#: бит — отдельный стиль ``breaks``, а окно клуба повторяло его тем же пулом бочек и рисунком баса — на приёмке S7
#: 08.10 «клубный» сет взял это окно, и его трек 1 совпал с треком 1 стиля ``breaks`` (две реализации одного жанра).
_CLUB_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    # rob_box_project#6884 Б4: у окна ``club`` ещё октавный оффбит ``octoff`` (диско-хаус) и ломаный аккорд ``arp8``
    # (прогрессив-хаус) — эфф. число рисунков баса и пэда клуба было 2.4 и 2.9; ``deep`` — без них, мягкий.
    "club": GenreWindow((128, 138), ("house", "deep", "techno", "garage"), _CLUB_LOOKS,
                        ("offbeat", "rolling8", "acid16", "octoff"),
                        ("pumped16", "held", "stabs", "arp8")),
    "deep": GenreWindow((120, 126), ("deep", "house"), _CLUB_LOOKS, ("offbeat", "rolling8"),
                       ("held", "held", "pumped16")),
}


@dataclass(frozen=True)
class Style:
    """Стиль аранжировщика v2 (ADR-0153 §2.1): все стилевые константы, сгруппированные по читателю.

    Фигуры — ключи реестров генераторов ``arrange.compose`` (``*_GENERATORS``): генератор выбирается по ключу из
    таблицы, а не ветвлением по стилю. Пулы стиля (тембры, каркасы, прогрессии) — то, из чего выбирает разнообразие.
    """

    # Время: окно темпа сета, свинг гоуст-16-х (доля восьмой; величину на сет выбирает план), лады плана.
    bpm: Tuple[int, int]
    swing: Tuple[float, float]
    modes: Tuple[str, ...]
    # Ритм-секция: пул бочек стиля (ключи :data:`KICK_SOUNDS`, первая — «лицо» стиля), вид секции по энергии,
    # каркасы хэтов/перкуссии.
    kick_pool: Tuple[str, ...]
    looks: Tuple[Tuple[int, Look], ...]
    kits: Mapping[str, Mapping[str, str]]
    # Роли и тембры: коридоры регистров, семьи тембров {семья → {роль → синты}} и семья темы не из таблицы.
    registers: Mapping[str, Tuple[int, int]]
    timbres: Mapping[str, Mapping[str, Tuple[str, ...]]]
    default_timbre: str
    # Фигуры: ключи генераторов ролей. Пэд и бас — пулы :data:`PAD_FIGURES`/:data:`BASS_FIGURES` (выбор по сиду
    # трека с историей, ADR-0152 PR-5/PR-6); лид — первый ключ.
    bass_figures: Tuple[str, ...]
    pad_figures: Tuple[str, ...]
    lead_figures: Tuple[str, ...]
    # Гармония: звуков в аккорде (терциями лада), прогрессии по ступеням.
    chord_size: int
    progressions: Tuple[Tuple[int, ...], ...]
    # Форма: шаблоны форм (ADR-0152 §3.5), ключ формы первого трека сета (тема раньше, #3427), формы по энергии
    # трека, блэнд (phrase_bars, bass_swap_bar), секции слоёв сэмплов.
    forms: Mapping[str, FormSpec]
    opening_form: str
    energy_forms: Mapping[int, Tuple[str, ...]]
    blend: Tuple[int, int]
    layer_sections: Mapping[str, Tuple[str, ...]]
    # Жанровые окна внутри стиля (первое — окно по умолчанию, поля выше совпадают с ним): ``genre_style``.
    genre_windows: Mapping[str, GenreWindow]
    # Микс: уровни ролей, роли под сайдчейном, LPF-свип секций, стерео ролей.
    role_level_db: Mapping[str, float]
    duck_roles: Tuple[str, ...]
    section_lpf: Mapping[str, Tuple[float, float]]
    lpf_roles: Tuple[str, ...]
    lpf_tail_sections: Tuple[str, ...]
    stereo: Mapping[str, Mapping[str, float]]
    # A9-модель трека (ADR-0152 §4): нижняя граница доли низа каждого дропа на роботе (``arrange.mix``).
    a9_model_low: float
    # Дуга энергии (ADR-0147 §3.4, #3459): кульминация (энергия 5) обязана прозвучать не позже этого трека сета
    # (с 1); при ~70 с на трек это 4-й трек ≈ 5–6 мин. Валидатор ризонера отвергает дугу LLM без пика в этом окне.
    peak_by_track: int = 4
    # Порядок тонов арпеджио (``arrange.pad.arp``, ADR-0153 S2): индексы голосов аккорда снизу вверх по 16-м, по кругу.
    arp_order: Tuple[int, ...] = (0, 1, 2, 1)
    # Луп-слой (ADR-0153 S3): роли :data:`SAMPLE_CATALOG`, из которых берётся файл лупа, и ключ генератора нарезки
    # (``arrange.compose.LOOP_GENERATORS``): ``chop`` — файл по порядку восьмыми (DJ_Dave), ``breakbeat_chop`` — брейк,
    # переставленный по сиду кусками по сетке 16-х.
    loop_roles: Tuple[str, ...] = ("loop",)
    loop_figure: str = "chop"
    # Файлы лупа стиля (#3550): пусто — любой файл ролей ``loop_roles``; иначе только эти. Брейки пака — три файла
    # на breaks и dnb разом (амен, полный амен, ``loop_breakbeat``): общий брейк делал два стиля одним звуком.
    loop_names: Tuple[str, ...] = ()
    # Гармоническая доминанта (#3550, ревью аранжировщика 22.12, Г4): в миноре V перед i — мажорная, с вводным тоном
    # (``arrange.harmony.harmonic_dominants``). Без неё каденция v–i натурального минора без тяготения; lo-fi держит v.
    harmonic_dominant: bool = True
    # Числа гармонии под мелодию стиля (#6883, ревью аранжировщика Г1): удержание аккорда и бонус петель стиля;
    # ``None`` — общие :data:`HOOK_HARMONY`. Джаз и lo-fi под хук держали один аккорд на весь трек (Тетрис: 96–98 %
    # тактов на тонике, соло 16 тактов на Am9).
    hook_harmony: Optional[HookHarmony] = None
    # Минимум разных ступеней петли хука из ≥ 4 слотов (#6883, ревью Г2; ``harmony.melody_progression``): кандидаты —
    # пути Витерби и петли ``progressions`` с поворотами, одна оценка. 1 — без правила (как до #6883).
    min_loop_chords: int = 1
    # Свинг (ADR-0153 S4): шаги такта, которые опаздывают на ``SetPlan.swing`` доли восьмой (``arrange.rhythm.swing``):
    # у клуба — нечётные 16-е (гоуст-хэты каркасов), у lo-fi — оффбит-восьмые 2/6/10/14 (ratio долгой и короткой
    # восьмой = (1 + swing)/(1 − swing)). Хэты качаются всегда, роли ``swing_roles`` — тоже (ноты — ``offset_ms``).
    swing_steps: Tuple[int, ...] = tuple(range(1, 16, 2))
    # Роли, которых нет в треке энергии (``ENERGY_THIN_ROLES`` клуба: клэп снят на 1–2); у lo-fi малый 2/4 — сам бит.
    thin_roles: Mapping[int, Tuple[str, ...]] = field(default_factory=lambda: dict(ENERGY_THIN_ROLES))
    swing_roles: Tuple[str, ...] = ()
    # Бас: потолок хроматического подхода, доли (валидатор ``model``): walking подходит целой четвертью.
    approach_max_beats: float = APPROACH_MAX_BEATS
    # Удары файлами паков (ADR-0153 S4): роль → пул ключей :data:`SAMPLE_CATALOG` (бочка — :data:`KICK_SOUNDS`
    # с ``pack`` через ``kick_pool``); роли нет — ``play()`` дефолтного пака Renardo.
    drum_files: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    # Удары ``play()`` дефолтного пака (роли без ``drum_files``, #6884): роль → номера сэмплов символа по сиду трека;
    # уровень — с поправкой :data:`PLAY_SAMPLE_DB`. Роли нет — сэмпл 0, как до #6884.
    play_samples: Mapping[str, Tuple[int, ...]] = field(default_factory=dict)
    # Ритмы comping (``arrange.pad.comping``): на такт по кругу — удары ``(шаг 16-х, длина в 16-х)``.
    comp_rhythms: Tuple[Tuple[Tuple[int, int], ...], ...] = ()
    # Ударные (ADR-0153 S5). Бэкбит малого — в секциях этих видов (:func:`section_kind`; клуб — только дропы). Ролл
    # малого перед дропом — тактов (клуб 2: восьмые, затем 16-е; 0 — ролла нет). Fill на КАЖДОМ стыке секций (рок —
    # филл томами), а не только перед дропом и в конце. Такт fill-а у малого: ``roll`` — ролл 16-ми второй половины
    # (клуб), ``cut`` — малый молчит с последней доли (там томы). Филлы томами — рисунки последнего такта секции
    # (``X``/``x`` — акцент 3/2), выбор по сиду трека; пусто — роли ``toms`` нет.
    backbeat_kinds: Tuple[str, ...] = ("drop", "drop2")
    roll_bars: int = 2
    fill_joints: bool = False
    clap_fill: str = "roll"
    tom_fills: Tuple[str, ...] = ()
    # Роли каталога сэмплов, из которых берётся FX-удар секций (``layer_sections["fx"]``): у рока — крэш пака.
    fx_roles: Tuple[str, ...] = ("fx",)
    # Пауэр-аккорды (``arrange.pad.power_chords``): ритмы на такт по кругу — ``(шаг 16-х, длина в 16-х)``.
    power_rhythms: Tuple[Tuple[Tuple[int, int], ...], ...] = ()
    # Другие наборы ритмов пауэр-аккордов (#6884): трек берёт ``power_rhythms`` или один из них по сиду (своя ось ГСЧ).
    power_rhythm_sets: Tuple[Tuple[Tuple[Tuple[int, int], ...], ...], ...] = ()
    # Рифф баса (``arrange.bass.riff``): такты по кругу, восьмые такта — ``R`` тон такта, ``F`` квинта аккорда, ``O``
    # октава тона такта, ``.`` — нота тянется (длина до следующей).
    bass_riffs: Tuple[str, ...] = ()
    # Другие наборы риффов (#6884): трек берёт ``bass_riffs`` или один из них по сиду (своя ось ГСЧ).
    bass_riff_sets: Tuple[Tuple[str, ...], ...] = ()
    # Джаз (ADR-0153 S6). Каденция — аккорды последних тактов секции со сменами темы (:data:`SECTION_HARMONY`
    # ``CHANGES``): ``(ступень, качество)`` — ключ :data:`CHORD_INTERVALS`, пусто — диатоническое трезвучие ступени.
    cadence: Tuple[Tuple[int, str], ...] = ()
    # Лид секции по её виду (:func:`section_kind`) → ключ ``arrange.compose.SOLO_GENERATORS``; вида нет — развитие хука.
    section_leads: Mapping[str, str] = field(default_factory=dict)
    # Фразы соло (``arrange.lead.solo``) по 2 такта: ноты ``(шаг 16-х от начала фразы 0..31, длина в 16-х)``, хвост —
    # пауза (солист дышит). Доля слабых нот перед нотой на доле, которые подходят к ней полутоном (хроматика), а не
    # ступенью лада.
    solo_phrases: Tuple[Tuple[Tuple[int, int], ...], ...] = ()
    solo_chromatic: float = 0.0
    # Голосоведение баса против лида (``arrange.bass.against_lead``, #3549): интервалы «лид − бас» по модулю октавы,
    # которых бас избегает на нотах, звучащих вместе с нотой лида (1 — малая нона/секунда, 11 — та же пара полутоном
    # сверху), и интервалы, на которые бас и лид не идут параллельно в одну сторону (0 — октавы, 7 — квинты). Пусто —
    # бас как его сыграл генератор (клуб побайтно тот же).
    bass_lead_clash: Tuple[int, ...] = ()
    bass_lead_parallels: Tuple[int, ...] = ()
    # Ручки мастер-шины стиля поверх :data:`SET_LEVELER` (``arrange.mix.set_master``; ключи — :data:`MASTER_DEFAULTS`,
    # каждый старт трека выставляет все ручки заново, поэтому следующий трек другого стиля их не наследует).
    master: Mapping[str, float] = field(default_factory=dict)
    # Лофи (#3557). FX-слой — удар каждые ``fx_bars`` тактов секций ``layer_sections["fx"]`` (клуб — первая доля
    # 8-тактовой секции; lofi — шипение пластинки каждый такт). «Живые руки» ударов (:class:`Humanize`); None — ровно
    # по сетке. Дыхание лида: такты секции по кругу (``x`` — лид звучит, ``.`` — молчит), тема целиком в своей секции —
    # без пауз; пусто — лид без пауз (хук по кругу).
    fx_bars: int = 8
    humanize: Optional["Humanize"] = None
    lead_mask: str = ""
    # Годность синтеза (ADR-0158 §3.2): «у нас норм играет» — 1.0; ниже :data:`SYNTH_FIT_MIN` синтез-кандидата пути
    # нет (``source.source_candidates``). Правит Шифу.
    synth_fit: float = 1.0


@dataclass(frozen=True)
class Humanize:
    """«Живые руки» ударов (#3557, лофи: «хэт — механическая петля»): удары роли из ``roles`` опаздывают на её
    лэйд-бэк (``roles[роль]``, мс: малый «ленится» за долю) плюс 0..``late_ms`` мс сверх свинга и с долей ``soften``
    теряют ступень акцента (кроме акцента 3 — опоры доли). Случайность — по сиду трека на цикл ``cycle_bars`` тактов
    (период рисунка в программе — цикл, а не вся форма). Только опоздание: ``delay`` Renardo вперёд не сдвигает."""

    late_ms: int
    soften: float
    cycle_bars: int
    roles: Mapping[str, int]


# ── Стиль ``rave`` (ADR-0153 S1: rave/acid/hardcore): клубная механика, свои окна темпа, бочки и тембры ─────────
#: Окна рейва 140–159 (ADR-0153 §3: 140–160): ``rave`` — жёсткая прямая бочка и стэбы, ``acid`` — линия ``tb303``
#: чаще, ``hardcore`` — 150–159, перегруженная бочка (#3550: 160 — уже окно ``jungle`` стиля ``dnb``; окна темпа —
#: одна таблица: ``Style.bpm`` любого стиля = его первое окно, проверяет ``test_style_distinct``). Виды секций (рисунок
#: бочки, насос) — клубные: механика та же. Бас в окне ``acid`` — ``acid16`` весом 2 (повтор в пуле = вес выбора).
_RAVE_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    "rave": GenreWindow((140, 150), ("hardtechno", "hardstyle", "acid"), _CLUB_LOOKS,
                        ("offbeat", "rolling8", "acid16"), ("stabs", "stabs", "pumped16", "held")),
    "acid": GenreWindow((140, 148), ("acid", "hardtechno"), _CLUB_LOOKS,
                        ("acid16", "acid16", "offbeat"), ("stabs", "pumped16", "held")),
    "hardcore": GenreWindow((150, 159), ("hardcore", "hardstyle"), _CLUB_LOOKS,
                            ("offbeat", "rolling8"), ("stabs", "stabs", "pumped16")),
}
#: Тембры рейва: те же семьи тем (``THEME_TIMBRE``), что у клуба. Лиды — читаемые темой (:data:`THEME_LEAD_OK`, замер
#: 07.10): ``saw``/``brass``/``arpy``/``blip``/``orient``/``pluck``; ``hoover``/``rave``/``supersawlead`` (хорус,
#: шумовой ``Gendy1``, неотпускаемая огибающая — «какофония, сильное эхо», Шифу 07.10) теме не годятся, а других
#: партий лида в треке нет (лид — всегда хук или мотив). ``tb303`` с ``acid16`` — в каждой семье
#: (лицо стиля), низ держат басы с долей низа ≥ 0.6 (``subbass``/``jbass``/``wobblebass``) рисунками
#: ``offbeat``/``rolling8``. Пэды (#3550) — не клубные мягкие (``sinepad``/``ambi``/``space`` звучали «клубом с другим
#: синтом», S7 08.10), а пилы и квадраты стэбами (``saw``/``pulse``/``strings`` — замеренные в роли пэда, без хвоста):
#: рейв ярче и жёстче клуба серединой. ``blip`` (два голоса вширь, :data:`SYNTH_STEREO`) снят — рейв узкий.
_RAVE_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    # #6884 Б3: ``spark`` — затухающая пила (стэб-лид рейва)
    "dark": {"lead": ("saw", "brass", "arpy", "spark"), "bass": ("subbass", "jbass", "tb303"), "pad": ("saw", "strings")},
    "hard": {"lead": ("saw", "brass", "arpy", "spark"), "bass": ("wobblebass", "jbass", "tb303"), "pad": ("saw", "pulse")},
    "bright": {"lead": ("saw", "arpy", "orient"), "bass": ("jbass", "subbass", "tb303"), "pad": ("pulse", "strings")},
    "warm": {"lead": ("saw", "brass", "pluck"), "bass": ("jbass", "subbass", "tb303"), "pad": ("strings", "saw")},
}
#: Каркасы рейва (#3550) — свои, плотнее клубных: хэт на каждой 16-й с акцентом на «и» (``drive``) или парами 16-х
#: на «и» (``stomp``); #6884 Б4 — хэт на «и» с подхватом второй и четвёртой (``offbeat``) и «галоп» 16-х (``gallop``).
#: Ровные: рейв не качается (S2 ADR-0153: свинг-ratio ≤ 1.2). psr-слоя DJ_Dave нет — это лицо клуба.
_NO_PERC = "................"
_RAVE_KITS: Mapping[str, Mapping[str, str]] = {
    "drive": {"hats": "xxXxxxXxxxXxxxXx", "perc": _NO_PERC},
    "stomp": {"hats": "..Xx..Xx..Xx..Xx", "perc": _NO_PERC},
    "offbeat": {"hats": "..X...Xx..X...Xx", "perc": _NO_PERC},
    "gallop": {"hats": "x.XxX.XxX.XxX.Xx", "perc": _NO_PERC},
}
#: Звук рейва (#3550): хэты и малый — свои файлы пака (яркие ``hat_zan``/``hat_bdu`` громче клубных, малый ``sn_dub``/
#: ``elec_snare``), узкая сцена (хэты почти в центре, пэд без Хааса — жёсткий моно-удар), свип секций открыт выше
#: клубного (build от 1.6 кГц, брейк 2.4 кГц — у клуба 400 Гц и 1.2 кГц), стэб-пэд громче.
_RAVE_DRUM_FILES: Mapping[str, Tuple[str, ...]] = {
    "clap": ("sonicpi_sn_dub", "sonicpi_elec_snare") + _drums_of("rave", "clap"),
    "hats": ("sonicpi_hat_zan", "sonicpi_hat_bdu") + _drums_of("rave", "hats")}
_RAVE_STEREO: Mapping[str, Mapping[str, float]] = {"hats": {"pan": 0.15, "first": 1},
                                                   "pad": {"pan": 0.25, "detune": PAD_DETUNE}}
_RAVE_SECTION_LPF: Mapping[str, Tuple[float, float]] = {
    "build": (1600.0, LPF_TOP_HZ), "build2": (1600.0, LPF_TOP_HZ), "break": (2400.0, 2400.0),
    "break2": (2400.0, 2400.0), "outro_tail": (LPF_TOP_HZ, 300.0),
}
#: Бочка −32 → −29, клэп −40 → −50, хэты −52 → −60 (24.12, вместе с замером :data:`FILE_LOUDNESS_DB`): бочка — на
#: прежней громкости, а клэп и хэты до замера звучали на −53 и −69: при верной громкости прежние цели ставили их
#: вровень со стэбами, и рейв звучал клубом (модель жанров слышала рейв в 11 треках из 24, с этими — в 15).
_RAVE_ROLE_LEVEL_DB: Mapping[str, float] = {**_CLUB_ROLE_LEVEL_DB, "kick": -29.0, "bass": -33.0, "pad": -42.0,
                                            "clap": -50.0, "hats": -60.0}
#: Слои сэмплов электроники кроме клуба (#3550): только FX-удар на дропах — psr-слой DJ_Dave и его брейк-луп звучат
#: лишь в клубе (его лицо).
_FX_ONLY: Mapping[str, Tuple[str, ...]] = {"fx": ("drop", "drop2")}

# ── Стили ``synthwave`` и ``chiptune`` (ADR-0153 S2): клубная форма и микс, свои окна, бочки, пэды и тембры ───────
#: Synthwave/outrun 100–120 (§3): мягкий насос (0.3 в дропе вместо 1.0 у клуба — «без насоса или мягкий»), окно
#: ``synthwave`` — бочка ``outrun`` (``X...X...X...X..X``) в дропе, бас только оффбит (шаг 15 бочки занят — ``rolling8``
#: на нём звучал бы с бочкой); окно ``retrowave`` — прямая бочка, бас оффбит/ролл. Пэд держит аккорд (``held``,
#: ``warmpad``/``strangerpulsepad`` созданы под этот звук) или арпеджио (``arp``). Бочки — мягкие клубные, замеренные.
_SYNTHWAVE_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["outrun"], 0.3)),
    (5, Look("X.......X.......", 0.2)),
    (0, Look(KICK_PATTERNS["four_on_floor"], 0.2)),
)
_RETROWAVE_LOOKS: Tuple[Tuple[int, Look], ...] = ((7, Look(KICK_PATTERNS["four_on_floor"], 0.3)), *_SYNTHWAVE_LOOKS[1:])
#: Бочки (#3550) — драм-машина 80-х пака (``tr808``/``pure``), не клубные ``deep``/``house``.
_SYNTHWAVE_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    "synthwave": GenreWindow((100, 120), ("tr808", "pure", "gas", "boom"), _SYNTHWAVE_LOOKS, ("offbeat", "octoff"),
                             ("held", "held", "arp", "arp8")),
    "retrowave": GenreWindow((108, 120), ("pure", "tr808", "boom", "gas"), _RETROWAVE_LOOKS,
                             ("offbeat", "rolling8", "octoff"),
                             ("held", "arp", "arp")),
}
#: Тембры synthwave — семьи тем как у клуба. Лиды — читаемые темой (:data:`THEME_LEAD_OK`): ``saw``, ``brass``,
#: ``keys``, ``arpy``; ``strangerarp``/``supersawlead`` сняты 07.10 — огибающая без ``gate`` держит ноту до ``sus·8``
#: (хвост ≥ 1.6 с, тема «размазана», :data:`LEAD_CLARITY`). ``cs80lead`` (звук жанра) НЕ
#: взят: на роботе 07.10 оба трека с ним дали секунды цифрового нуля и шум выше среза мастера (:data:`NYQUIST_MAX_MIDI`).
#: Басы — с долей низа ≥ 0.6 (``BASS_MIN_LOW``). #6884 (24.12): пилы жанра — ``wsawbass`` (пила через фильтр) в
#: «жёсткой» и «яркой», ``retrobass`` в «тёмной» и «тёплой» (на потолке ``amp`` −35.5 при цели −35); ``moogbass``
#: (разброс замера 8 дБ) в семьи не идёт. Пэды: держащие (``warmpad``/``strangerpulsepad`` — с хвостом, только
#: ``held``) и короткие для ``arp``.
#: #3550: пэды — держащие «аналоговые» (``warmpad``/``strangerpulsepad``) и короткие для ``arp`` (``strings``/``pulse``),
#: без клубных ``sinepad``/``space``; лиды — медь и клавиши (``arpy`` — у рейва и клуба).
_SYNTHWAVE_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    "dark": {"lead": ("saw", "keys", "brass"), "bass": ("subbass", "jbass", "retrobass"),
             "pad": ("strangerpulsepad", "warmpad", "strings")},
    # #6884 Б3: ``triwave`` (пила с треугольником) в «жёсткой», ``rhodes`` (электропиано 80-х) в «яркой» и «тёплой»
    "hard": {"lead": ("saw", "brass", "triwave"), "bass": ("jbass", "subbass", "wsawbass"),
             "pad": ("strangerpulsepad", "pulse")},
    "bright": {"lead": ("brass", "keys", "rhodes"), "bass": ("bass", "jbass", "wsawbass"),
               "pad": ("warmpad", "strings", "pulse")},
    "warm": {"lead": ("keys", "saw", "brass", "rhodes"), "bass": ("bass", "jbass", "subbass", "retrobass"),
             "pad": ("warmpad", "strangerpulsepad", "strings")},
}
#: Каркасы synthwave (#3550) — редкие: хэт только на «и» доли (``glide``) и подхват последней 16-й (``lift``); #6884 Б4 —
#: восьмые с подхватом (``drive``, 9 ударов) и «и» с гоустом после первой и третьей (``ghost``). psr-слоя нет.
#: Онсетов вдвое меньше клуба — медленный «проезд», а не клубный драйв. Удары каждого каркаса делят акценты между
#: сторонами поровну (стерео хэтов меняет сторону на каждом ударе).
_SYNTHWAVE_KITS: Mapping[str, Mapping[str, str]] = {
    "glide": {"hats": "..X...X...X...X.", "perc": _NO_PERC},
    "lift": {"hats": "..X...X...X..xX.", "perc": _NO_PERC},
    "drive": {"hats": "x.X.x.X.x.X.x.Xx", "perc": _NO_PERC},
    "ghost": {"hats": "..X.g.X...X.g.X.", "perc": _NO_PERC},
}
#: Звук synthwave (#3550): большой малый 80-х на 2 и 4 в build и дропах (``sn_generic``/``elec_lo_snare``, громче
#: клубного клэпа), тихие хэты, самая широкая сцена электроники (пэд на полные L/R с Хаасом 25 мс и расстройкой,
#: хэты — на полные L/R со сменой стороны на каждом ударе, малый — вынос 0.3: робот 08.10 без разведения ударов дал
#: LR 0.80 против 0.51 со psr-слоем), тёплый пэд под постоянным срезом 1.8 кГц (в build открывается от 600 Гц), пэд громче клуба.
_SYNTHWAVE_DRUM_FILES: Mapping[str, Tuple[str, ...]] = {
    "clap": ("sonicpi_sn_generic", "sonicpi_elec_lo_snare") + _drums_of("synthwave", "clap"),
    "hats": ("sonicpi_hat_zild", "sonicpi_hat_sci") + _drums_of("synthwave", "hats")}
_SYNTHWAVE_STEREO: Mapping[str, Mapping[str, float]] = {
    "hats": {"pan": 1.0, "first": 1}, "clap": {"pan": 0.3, "first": -1},
    "pad": {"pan": 1.0, "detune": 0.2, "haas_ms": 25.0}}
_SYNTHWAVE_SECTION_LPF: Mapping[str, Tuple[float, float]] = {
    **{name: (1800.0, 1800.0) for name in ("intro", "intro_low", "drop", "break", "break2", "drop2", "outro")},
    "build": (600.0, 1800.0), "build2": (600.0, 1800.0), "outro_tail": (1800.0, 300.0),
}
_SYNTHWAVE_FIELDS = dict(
    swing=(0.0, 0.03), modes=("minor", "dorian"), looks=_SYNTHWAVE_LOOKS, kits=_SYNTHWAVE_KITS,
    registers=_CLUB_REGISTERS, timbres=_SYNTHWAVE_TIMBRES, default_timbre="warm", lead_figures=("motif",),
    chord_size=3, progressions=_CLUB_PROGRESSIONS, forms=_CLUB_FORMS, opening_form=_CLUB_OPENING_FORM,
    energy_forms=_CLUB_ENERGY_FORMS, blend=_CLUB_BLEND, layer_sections=_FX_ONLY,
    genre_windows=_SYNTHWAVE_GENRE_WINDOWS,
    # клэп −38 → −41, хэты −54 → −60 (24.12): прежние цели на деле звучали на −52/−72 (:data:`FILE_LOUDNESS_DB`)
    role_level_db={**_CLUB_ROLE_LEVEL_DB, "kick": -36.0, "bass": -35.0, "pad": -38.0, "clap": -41.0, "hats": -60.0},
    duck_roles=_CLUB_DUCK_ROLES, section_lpf=_SYNTHWAVE_SECTION_LPF, lpf_roles=("pad",),
    lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS, stereo=_SYNTHWAVE_STEREO,
    # A9: норма низа synthwave 0.4–0.7 (§3); робот 08.10 выше модели на ≈ 0.08 (0.56 при 0.48) — порог 0.35: широкий пэд громче клуба по
    # замыслу (робот 08.10 без разведения ударов и с пэдом −40: LR 0.80 — уже S7 0.51)
    a9_model_low=0.35, arp_order=(0, 1, 2, 1), backbeat_kinds=("build", "build2", "drop", "drop2"),
    drum_files=_SYNTHWAVE_DRUM_FILES,
)
#: Chiptune/8-bit 120–160 (§3): мягкий насос (ADR-0157 H7), хэты 16-ми, арпеджио вместо пэда (``arp`` — вдвое чаще
#: стэбов), лиды ``pulse``/``blip``/``saw``/``orient`` (``varsaw`` — атака 65 мс, теме не годится, :data:`LEAD_CLARITY`;
#: ``square`` как лид на потолке ``amp`` не достаёт цели роли −50
#: на 3 дБ — он в арпеджио). Бас: оффбит/ролл на басах с низом и ``octave8`` — ``pulse`` октавами (8-битный бас,
#: :data:`BASS_FIGURE_SYNTHS`). Бочки — клубные замеренные (свои «шумовые» ударные — отдельный SynthDef/пак, не здесь).
_CHIP_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["four_on_floor"], SOFT_DUCK_DROP)),
    (5, Look("X.......X.......", SOFT_DUCK)),
    (0, Look(KICK_PATTERNS["four_on_floor"], SOFT_DUCK)),
)
#: #3550: бочки — короткие «щелчки» пака (``chip``/``zum``, 0.10–0.13 с), не клубные ``techno``/``garage``; бас —
#: 8-битный ``octave8`` вдвое чаще оффбита (суб-баса у жанра нет по природе).
_CHIPTUNE_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    "chiptune": GenreWindow((120, 160), ("chip", "zum", "ada"), _CHIP_LOOKS, ("octave8", "octave8", "offbeat"),
                            ("arp", "arp", "stabs")),
}
#: Тембры chiptune (#3550): только «приставочные» волны — лид ``pulse``/``orient`` (``blip`` — два голоса вширь,
#: :data:`SYNTH_STEREO`, а 8-бит моно; ``saw`` — у рейва), пэд-арпеджио ``square``/``pulse``, бас ``pulse`` октавами
#: (рисунок ``octave8`` вдвое чаще) или ``bass``/``jbass`` оффбитом (``subbass`` — суб клуба).
_CHIPTUNE_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    # #6884 Б3: ``triwave`` — треугольник октавой выше, как канал треугольника приставки
    family: {"lead": ("pulse", "orient", "triwave"), "bass": ("pulse", "bass", "jbass"), "pad": ("square", "pulse")}
    for family in ("dark", "hard", "bright", "warm")
}
#: Каркасы chiptune (#3550): хэт-щелчок на каждой 16-й — с акцентом на доле (``chip16``) или через 16-ю (``chiptick``):
#: самый плотный рисунок электроники; #6884 Б4 — восьмые с дробью на «и» второй и четвёртой (``chip8``) и 16-е с дробью в конце такта
#: (``chiproll``). psr-слоя DJ_Dave нет.
_CHIPTUNE_KITS: Mapping[str, Mapping[str, str]] = {
    "chip16": {"hats": "XxxxXxxxXxxxXxxx", "perc": _NO_PERC},
    "chiptick": {"hats": "XxXxXxXxXxXxXxXx", "perc": _NO_PERC},
    "chip8": {"hats": "X.x.Xxx.X.x.Xxx.", "perc": _NO_PERC},
    "chiproll": {"hats": "XxxxXxxxXxxxXxXx", "perc": _NO_PERC},
}
#: Звук chiptune (#3550): ударные — 8-битные щелчки пака (``elec_tick``/``elec_twip`` хэты, ``elec_hi_snare``/``elec_pop``
#: малый), моно (стерео ролей нет: приставка — один канал), без свипа секций (волны открыты), лид громче клуба.
_CHIPTUNE_DRUM_FILES: Mapping[str, Tuple[str, ...]] = {
    "clap": ("sonicpi_elec_hi_snare", "sonicpi_elec_pop") + _drums_of("chiptune", "clap"),
    "hats": ("sonicpi_elec_tick", "sonicpi_elec_twip") + _drums_of("chiptune", "hats")}
_CHIPTUNE_FIELDS = dict(
    swing=(0.0, 0.0), modes=("major", "minor"), looks=_CHIP_LOOKS, kits=_CHIPTUNE_KITS,
    registers=_CLUB_REGISTERS, timbres=_CHIPTUNE_TIMBRES, default_timbre="bright", lead_figures=("motif",),
    chord_size=3, progressions=_CLUB_PROGRESSIONS, forms=_CLUB_FORMS, opening_form=_CLUB_OPENING_FORM,
    energy_forms=_CLUB_ENERGY_FORMS, blend=_CLUB_BLEND, layer_sections=_FX_ONLY,
    genre_windows=_CHIPTUNE_GENRE_WINDOWS,
    # клэп −44 → −50, хэты −50 → −58 (24.12): прежние цели на деле звучали на −58/−69 (:data:`FILE_LOUDNESS_DB`)
    role_level_db={**_CLUB_ROLE_LEVEL_DB, "kick": -36.0, "bass": -36.0, "pad": -42.0, "lead": -46.0, "clap": -50.0,
                   "hats": -58.0},
    duck_roles=_SOFT_DUCK_ROLES, section_lpf={"outro_tail": (LPF_TOP_HZ, 300.0)}, lpf_roles=_CLUB_LPF_ROLES,
    lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS, stereo={},
    # A9: норма низа chiptune 0.3–0.5 (§3: суб-баса нет по природе) — нижняя граница без запаса: низ держит бочка
    a9_model_low=0.3, arp_order=(0, 1, 2), drum_files=_CHIPTUNE_DRUM_FILES,
)

# ── Стили ``breaks`` и ``dnb`` (ADR-0153 S3): брейк пака нарезкой по сиду, ломаная бочка, бас мимо неё ───────────
#: Breaks 128–140, dnb 160–176 (§3). Ударные держит брейк пака (роль ``break``, :data:`PACK_BREAK_BEATS`), нарезанный
#: по сетке 16-х (``breakbeat_chop``), бочка подпирает его рисунком окна: breaks — ``breakbeat``, dnb — «two-step»
#: ``half_time`` (бочка 1 и «и» третьей доли, клэп 2/4 — при 170 BPM это малый в half-time). Насос мягкий (0.5 в
#: дропе): брейк под сайдчейн не идёт (он сам ударные), качаются бас и пэд. Интро/аутро — рисунок дропа тише насосом,
#: build — бочка на 1 и 3.
_BREAKS_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["breakbeat"], SOFT_DUCK_DROP)),
    (5, Look("X.......X.......", SOFT_DUCK)),
    (0, Look(KICK_PATTERNS["breakbeat"], SOFT_DUCK)),
)
_DNB_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["half_time"], SOFT_DUCK_DROP)),
    (5, Look("X.......X.......", SOFT_DUCK)),
    (0, Look(KICK_PATTERNS["half_time"], SOFT_DUCK)),
)
#: Окна. Бас — ``broken`` (шаги 1, 6, 9, 14: мимо ``breakbeat`` 0/2/10/13, ``half_time`` 0/10 и долей); пэд держит
#: аккорд (``held``) или стэбы — без ``pumped16`` (16-е аккорда × 2 голоса — самый дорогой по событиям рисунок, а dnb
#: и так на 30 % быстрее клуба, ADR-0153 §3.5 / В8). Бочки — клубные замеренные (``KICK_SOUNDS``), низ брейка — свой.
#: Бочки (#3550) — свои пака: breaks — плотные ``heavy``/``fat``, dnb — тугие ``tek``/``sone`` (клубные ``techno``/
#: ``garage``/``house``/``deep`` делали трек 1 breaks и клуба одинаковым по бочке).
_BREAKS_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    # #6884: у breaks два рисунка баса — ``broken`` и фанковый ``pops`` (было: один на весь стиль)
    "breakbeat": GenreWindow((128, 136), ("heavy", "fat", "bass_hard", "zome"), _BREAKS_LOOKS, ("broken", "pops"),
                             ("held", "stabs", "stabs")),
    "bigbeat": GenreWindow((132, 140), ("fat", "heavy", "zome", "bass_hard"), _BREAKS_LOOKS, ("pops", "broken"),
                           ("stabs", "held")),
}
_DNB_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    # #3550: бас dnb — тянущийся ``reese`` под бочку half-time; ломаный ``broken`` — у breaks (в джангле — вторым)
    "dnb": GenreWindow((170, 176), ("tek", "sone", "klub"), _DNB_LOOKS, ("reese",), ("held", "held", "stabs", "arp8")),
    "jungle": GenreWindow((160, 170), ("sone", "tek", "klub"), _DNB_LOOKS, ("reese", "broken"), ("held", "stabs")),
}
#: Тембры breaks/dnb — семьи тем как у клуба. Бас — замеренные с низом ≥ 0.6 (``BASS_MIN_LOW``): ``wobblebass``
#: (ближайший к reese синт палитры; синта ``reese`` в Renardo нет — только файлы ``j``, замер #3430: низ 0.9),
#: ``subbass``, ``jbass``. Лид редкий и простой (``motif``), пэды — клубные семьи.
#: #3550: тембры breaks и dnb больше не клубные семьи. breaks — фанковые щипковые лиды (``pluck``/``keys``/``orient``),
#: пэд-стэбы ``space``/``sinepad`` (``ambi`` играл на 5.5 дБ громче цели — ошибка таблицы громкости до 24.12 —
#: и раздувал середину: робот 08.10 дал низ breaks 0.29 при модели 0.57), бас ``wobblebass``/``jbass`` серединой;
#: dnb — сабовый бас (``subbass``/``wobblebass``-reese), «жидкий» тёмный пэд (``space``/``strings``/``warmpad``),
#: редкий лид ``pluck``/``keys``.
#: #3550 (22.12): бас breaks — ``jbass``/``bass`` (короткий удар серединой), ``wobblebass``-reese остаётся только у dnb:
#: в паре breaks–dnb один бас звучал в 4 треках из 6 офлайн-рендера 20.12.
_BREAKBEAT_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    "dark": {"lead": ("pluck", "keys"), "bass": ("jbass", "bass"), "pad": ("space", "sinepad")},
    "hard": {"lead": ("pluck", "orient", "spark"), "bass": ("jbass", "bass"), "pad": ("sinepad", "space")},
    "bright": {"lead": ("pluck", "orient", "keys", "steeldrum"), "bass": ("bass", "jbass"), "pad": ("sinepad", "space")},
    "warm": {"lead": ("pluck", "keys"), "bass": ("bass", "jbass"), "pad": ("space", "sinepad")},
}
_DNB_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    "dark": {"lead": ("pluck", "keys"), "bass": ("subbass", "wobblebass"), "pad": ("space", "warmpad")},
    "hard": {"lead": ("pluck", "keys"), "bass": ("wobblebass", "subbass"), "pad": ("strings", "space")},
    "bright": {"lead": ("keys", "pluck"), "bass": ("subbass", "wobblebass"), "pad": ("strings", "warmpad")},
    "warm": {"lead": ("keys", "pluck"), "bass": ("subbass", "wobblebass"), "pad": ("warmpad", "space")},
}
#: Минор, два аккорда на 8 тактов (§3: аккорд на 2 такта × 4 — ступень держится 4 такта).
_DNB_PROGRESSIONS: Tuple[Tuple[int, ...], ...] = ((0, 0, 5, 5), (0, 0, 3, 3), (0, 0, 6, 6), (0, 0, 4, 4), (0, 0, 2, 2))
#: Брейк звучит в build и дропах (без него — интро/аутро блэнда и брейкдаун: две деки брейков в блэнде дали бы
#: удвоенные удары); psr-слоя DJ_Dave нет — его место занимает брейк.
_BREAKBEAT_LAYER_SECTIONS: Mapping[str, Tuple[str, ...]] = {"loop": ("build", "build2", "drop", "drop2"),
                                                            "fx": ("drop", "drop2")}
#: Уровни — клубные, брейк — ударная опора: −36 (у клуба брейк-луп второго дропа −40 «текстурой»).
_BREAKBEAT_ROLE_LEVEL_DB: Mapping[str, float] = {**_CLUB_ROLE_LEVEL_DB, "loop": -36.0}
_BREAKBEAT_FIELDS = dict(
    modes=("minor", "dorian"), registers=_CLUB_REGISTERS, default_timbre="dark", lead_figures=("motif",),
    chord_size=3, forms=_CLUB_FORMS, opening_form=_CLUB_OPENING_FORM,
    energy_forms=_CLUB_ENERGY_FORMS, blend=_CLUB_BLEND, layer_sections=_BREAKBEAT_LAYER_SECTIONS,
    duck_roles=_SOFT_DUCK_ROLES, lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS,
    loop_roles=("break",), loop_figure="breakbeat_chop",
)
#: Звук breaks (#3550): брейк впереди (луп −36 в build и дропах, у клуба брейк-луп −40 «текстурой» и только во втором
#: дропе), свой кит (``heavy``/``fat``,
#: малый ``drum_snare_hard``/``sn_dolf`` и на build, хэты ``hat_noiz``/``hat_zap``), фанковые каркасы с 16-ми на «а»,
#: сцена шире клуба хэтами, середина (бас ``wobblebass``/``jbass``, лид громче клубного).
#: Свип (#3550): не клубный слайдер. У клуба build 400→4000 и брейк 1200 на басе, пэде и лиде; у breaks брейк
#: пака держит верх, а тональные роли прикрыты (build 800→2200, брейк 700, дроп 2200) — иначе трек 1 breaks и клуба
#: на одной теме делят одну кривую среза (пробник 19.11: ``mix.lpf`` bass/pad/lead совпал побайтно).
#: Каркасы breaks: фанк-16-е (``funk``, ``skip``); #6884 Б4 — райд восьмыми с подхватом (``ride``) и восьмые с
#: гоустом перед третьей долей (``open``). Акценты каждого делятся между сторонами поровну.
_BREAKS_KITS: Mapping[str, Mapping[str, str]] = {
    "funk": {"hats": "x.Xxx.X.x.Xxx.Xx", "perc": _NO_PERC},
    "skip": {"hats": "x.X..xX.x.X..xXx", "perc": _NO_PERC},
    "ride": {"hats": "X.x.X.x.X.x.X.xx", "perc": _NO_PERC},
    "open": {"hats": "x.X.x.Xgx.X.x.X.", "perc": _NO_PERC},
}
_BREAKS_SECTION_LPF: Mapping[str, Tuple[float, float]] = {
    **{name: (2200.0, 2200.0) for name in ("intro", "intro_low", "drop", "drop2", "outro")},
    "build": (800.0, 2200.0), "build2": (800.0, 2200.0), "break": (700.0, 700.0), "break2": (700.0, 700.0),
    "outro_tail": (2200.0, 300.0),
}
_BREAKS_FIELDS = dict(
    _BREAKBEAT_FIELDS, kits=_BREAKS_KITS, timbres=_BREAKBEAT_TIMBRES,
    # уровни — как у breaks до #3550 (робот 08.10: громче малый/лид/хэты → низ 0.29, середина 0.70); 24.12, вместе с
    # замером :data:`FILE_LOUDNESS_DB`: пэд −44 → −50 — брейк впереди, а не под аккордом, хэты −57 → −60 — уступают ему
    role_level_db={**_BREAKBEAT_ROLE_LEVEL_DB, "pad": -50.0, "hats": -60.0},
    section_lpf=_BREAKS_SECTION_LPF, lpf_roles=_CLUB_LPF_ROLES,
    # свинг шаффла, не гоуст-16-х клуба: качаются оффбит-восьмые (2/6/10/14), как у джаза, но величина — окно стиля
    swing_steps=(2, 6, 10, 14),
    stereo={"hats": {"pan": 0.6, "first": 1}, "clap": {"pan": 0.2, "first": -1},
            "pad": {"pan": 0.6, "detune": PAD_DETUNE, "haas_ms": PAD_HAAS_MS}},
    drum_files={"clap": ("sonicpi_drum_snare_hard", "sonicpi_sn_dolf") + _drums_of("breaks", "clap"),
                "hats": ("sonicpi_hat_noiz", "sonicpi_hat_zap") + _drums_of("breaks", "hats")},
    backbeat_kinds=("build", "build2", "drop", "drop2"),
    # #3550: брейк breaks — ``loop_breakbeat`` (оригинал 126 BPM: в окне 128–140 почти без ускорения), амены — dnb;
    # #6884 Б2: и брейки пака Renardo ``break_1`` (114) и ``jungle_1`` (120) — ускорение 1.1–1.2
    loop_names=("sonicpi_loop_breakbeat", "pg_loop_break_1", "pg_loop_jungle_1"),
    # A9: норма низа breaks 0.6–0.85 (§3, гипотеза до эталона В1) — нижняя граница, как до #3550. 0.54 — та же граница
    # после поправки полос (#6884): ``bass``/``jbass`` на высоте нот дают модели на 0.06 меньше низа при том же звуке
    a9_model_low=0.54,
)
#: Звук dnb (#3550): глубокий суб (бас −30, громче всех электронных), тёмный «жидкий» пэд под постоянным срезом 1.5 кГц
#: на полные L/R с Хаасом над моно-низом, свой кит (``tek``/``sone``, малый ``sn_zome``/``elec_mid_snare`` на 2 и 4
#: half-time, хэты ``hat_psych``/``perc_snap``), редкий тихий лид, брейк тише, чем у breaks.
_DNB_KITS: Mapping[str, Mapping[str, str]] = {
    "roller": {"hats": "x.x.x.x.x.x.x.x.", "perc": _NO_PERC},
    "tick": {"hats": "..x...x...x.x.x.", "perc": _NO_PERC},
    # #6884 Б4: восьмые с гоустами перед малым (``shuffle``) и райд с акцентом на долях и дублем перед малым (``ride``)
    "shuffle": {"hats": "x.xgx.x.x.xgx.x.", "perc": _NO_PERC},
    "ride": {"hats": "X.x.X.xxX.x.X.x.", "perc": _NO_PERC},
}
_DNB_SECTION_LPF: Mapping[str, Tuple[float, float]] = {
    **{name: (1500.0, 1500.0) for name in ("intro", "intro_low", "drop", "drop2", "outro")},
    "build": (400.0, 1500.0), "build2": (400.0, 1500.0), "break": (800.0, 800.0), "break2": (800.0, 800.0),
    "outro_tail": (1500.0, 300.0),
}
_DNB_FIELDS = dict(
    _BREAKBEAT_FIELDS, kits=_DNB_KITS, timbres=_DNB_TIMBRES,
    # клэп −40 → −43, хэты −58 → −61, брейк −37 → −40 (24.12): прежние цели на деле звучали на −47/−77/−47
    # (:data:`FILE_LOUDNESS_DB`), а при верной громкости брейк забирал низ у суба
    role_level_db={**_BREAKBEAT_ROLE_LEVEL_DB, "bass": -30.0, "kick": -34.0, "pad": -46.0, "lead": -52.0,
                   "clap": -43.0, "hats": -61.0, "loop": -40.0},
    section_lpf=_DNB_SECTION_LPF, lpf_roles=("pad",),
    stereo={"hats": {"pan": 0.6, "first": 1}, "pad": {"pan": 1.0, "detune": 0.15, "haas_ms": 20.0}},
    drum_files={"clap": ("sonicpi_sn_zome", "sonicpi_elec_mid_snare") + _drums_of("dnb", "clap"),
                "hats": ("sonicpi_hat_psych", "sonicpi_perc_snap") + _drums_of("dnb", "hats")},
    # #3550: брейк dnb и джангла — амен (оригинал 137–140 BPM, разогнанный до 160–176, — звук жанра); #6884 Б2: и
    # лупы пака Renardo в своём темпе — ``dnb_2`` (164) и «жидкий» ``Full_Drumloop_01`` (174)
    loop_names=("sonicpi_loop_amen", "sonicpi_loop_amen_full", "pg_loop_dnb_2", "pg_drumloop_liquid_174"),
    # A9: норма низа dnb 0.6–0.85 (§3) — суб громче, порог модели 0.65
    a9_model_low=0.65,
)

# ── Стиль ``lofi`` (ADR-0153 S4, #3557): брейк-луп пака, Rhodes держит септаккорды, винил, петли по 4 такта ──────
#: Эталон (``style_reference_profiles.md`` 07.10; lo-fi hip-hop записи нет, ближайший — dark jazz/trip-hop): темп
#: 87–89 во всех 40 окнах, низ < 150 Гц 0.75 [0.63..0.84], LR 0.90, σ по минутам 1.1 дБ. Темп lo-fi 72–92.
#: #3557 (13.10, Шифу: «то, что генерит наш аранжировщик, — шляпа для лофи», слушающий судья 2/10): ровная петля
#: хэта восьмыми, короткие comping-стэбы ``ambi`` под LPF 2.4 кГц, подвижный walking-бас, мелодия без пауз, ни
#: винила, ни плёнки, клубная форма intro/build/drop. Теперь (итерация 3): грув — замедленный брейк-луп пака (роль
#: ``loop``) и бочка на 1, свинг 16-х нот 0.59–0.64 (MPC-свинг); Rhodes (``rhpiano``) держит аккорд такта (``held``)
#: септаккордом (``chord_size`` 4: нона в тесном окне под лидом даёт кластер с полутоном); бас — прима/квинта нотами
#: 1–2 доли (``riff``) в читаемом регистре; лид дышит (``lead_mask``); шипение пластинки каждый такт (роль ``fx``,
#: :data:`PACK_TEXTURES`); петли по 4 такта, в каждой меняется один элемент состава. Нет: дождя
#: (в паках нет), LPF/сатурации мастера (ручек у ``masterfilter`` нет — :data:`MASTER_DEFAULTS`), wow/flutter плёнки
#: (расстройка двух голосов пэда — ближайшее).
_LOFI_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["boombap"], SOFT_DUCK_DROP)),
    (5, Look(KICK_PATTERNS["lazy"], SOFT_DUCK)),
    (0, Look(KICK_PATTERNS["lazy"], SOFT_DUCK)),
)
#: Пэд — ``held`` (клавиши держат аккорд такта) и, с #6884, ``comping`` (клавиши ленивыми ударами
#: :data:`_LOFI_COMP_RHYTHMS`; было: один рисунок пэда на весь стиль); бас — только ``riff`` (прима/квинта длинными
#: нотами, набор риффов — по сиду трека); разнообразие — каркасы хэтов, риффы баса, бочки, окна, рисунок клавиш.
_LOFI_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    "lofi": GenreWindow((82, 92), ("jazz", "soft", "acoustic"), _LOFI_LOOKS, ("riff",),
                        ("held", "held", "comping", "arp8")),
    "chillhop": GenreWindow((72, 82), ("soft", "acoustic", "jazz"), _LOFI_LOOKS, ("riff",), ("held", "comping", "arp8")),
}
#: Comping клавиш lo-fi (#6884): ленивые удары мимо сильных долей 1 и 3 — «и» 1 и «а» 3 с протяжкой, запоздалые «а» 1
#: и «и» 3, «и» 2 длинно с упреждением «и» 4, три удара («и» 1, «а» 2, 4-я доля). Длиннее джазовых (4–6 шестнадцатых
#: против 2–3): клавиши lo-fi тянут, а не стучат.
_LOFI_COMP_RHYTHMS: Tuple[Tuple[Tuple[int, int], ...], ...] = (
    ((2, 5), (11, 4)), ((3, 4), (10, 5)), ((6, 6), (14, 2)), ((2, 3), (7, 3), (12, 4)),
)
#: Хэты — только в окнах блэнда (интро и хвост), тихие восьмые: грув петель держит брейк-луп пака (роль ``loop``).
#: Итерации 1–2 (судья 13.10): хэт-петля пака по сетке 16-х — «механическая ровная хэт-петля» при любом каркасе.
_LOFI_KITS: Mapping[str, Mapping[str, str]] = {
    "eighths": {"hats": "x.x.x.x.x.x.x.x.", "perc": "................"},
    "eighths_skip": {"hats": "x.x.x.x.x.x.x...", "perc": "................"},
}
#: Тембры: лид — читаемый темой (:data:`THEME_LEAD_OK`, без Хааса — ``delay`` занят свингом нот): ``keys`` (клавиши),
#: ``pluck``; пэд — Rhodes ``rhpiano`` (замер 13.10 в рамке пэда; ``epiano`` на потолке ``amp`` тише цели на 5 дБ);
#: бас — ``bass``/``jbass`` с гармониками (``subbass``-синус в итерации 1 на колонках робота не читался: судья «бас
#: пропадает», ноты 35–49). Семьи тем одинаковы: лицо стиля — клавиши и мягкий низ.
_LOFI_FAMILY: Mapping[str, Tuple[str, ...]] = {
    # #6884 Б3: и ``rhodes`` (электропиано mda, читаемость и громкость — 22.12)
    "lead": ("keys", "pluck", "rhodes"), "bass": ("bass", "jbass"), "pad": ("rhpiano",)}
_LOFI_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    family: _LOFI_FAMILY for family in ("dark", "hard", "bright", "warm")}
#: Септаккорды ii–V–I и соседи по ступеням — априорный бонус Витерби под мелодию (аккорд на такт, ``HOOK_HARMONY``).
_LOFI_PROGRESSIONS: Tuple[Tuple[int, ...], ...] = (
    (1, 4, 0, 5), (0, 5, 1, 4), (1, 4, 0, 0), (3, 6, 2, 5), (0, 3, 1, 4), (5, 1, 4, 0),
)
#: Рифф баса по тактам по кругу — прима/квинта нотами в 1–2 доли: 1.5 + 1.5 + 1 (прима, прима, квинта), две половинные
#: примы, снова 1.5 + 1.5 + 1, прима–квинта половинными.
_LOFI_BASS_RIFFS: Tuple[str, ...] = ("R..R..F.", "R...R...", "R..R..F.", "R...F...")
#: Ещё наборы риффов lo-fi (rob_box_project#6884: был один рифф на весь стиль); ноты те же — прима и квинта по 1–2 доли,
#: иначе расставленные: упреждение «и» 3-й доли, ответ второй половиной такта, три ноты по доле с протяжкой.
_LOFI_BASS_RIFF_SETS: Tuple[Tuple[str, ...], ...] = (
    ("R..R.F..", "R...F...", "R..R.F..", "R...R.F."),
    ("R...R.F.", "R...R...", "R...F.R.", "R...F..."),
    ("R.R..F..", "R.R..R..", "R.R..F..", "R...F..."),
)
#: Ударные петель — бочка (опора на 1) и брейк-луп пака (роль ``loop``, ``layer_sections``): «настоящий lo-fi — семпл
#: брейка» (итерация 3, #3557). Малого нет: он в брейке (``thin_roles`` снимает клэп, который форма клуба ставит перед
#: дропом).
_LOFI_GROOVE = frozenset({"kick", "bass", "pad", "lead"})
#: Форма — петли без подъёма и дропа, в каждой 4-тактовой петле меняется один элемент: интро 4+4 и хвост 4+4 — блэнд
#: двух дек (хэты, клавиши, шипение); тема (вид ``drop``, :data:`THEME_SECTION`) сразу после интро; дальше по 4 такта
#: (виды ``drop2``/``break``): брейк уходит (``groove2``), всё вместе (``groove3``), бочка уходит и клавиши под фильтром
#: (``break``), ещё и мелодия молчит (``break2``), всё вместе (``groove4``), брейк уходит, мелодия отвечает
#: (``groove5``). Без брейка: ``groove2``, ``groove5`` (нет в ``layer_sections["loop"]``).
_LOFI_INTRO: FormSpec = (
    ("intro", _CLUB_BLEND[1], 2, frozenset({"hats", "pad"})),
    ("intro_low", _CLUB_BLEND[0] - _CLUB_BLEND[1], 3, frozenset({"kick", "bass", "pad"})),
)
_LOFI_TAIL: FormSpec = (
    ("outro", 8 - (_CLUB_BLEND[0] - _CLUB_BLEND[1]), 3, frozenset({"kick", "bass", "pad"})),
    ("outro_tail", _CLUB_BLEND[0] - _CLUB_BLEND[1], 1, frozenset({"hats", "pad"})),
)
_LOFI_FORMS: Mapping[str, FormSpec] = {
    "lofi48": (*_LOFI_INTRO, ("drop", 8, 7, _LOFI_GROOVE), ("groove2", 4, 6, _LOFI_GROOVE),
               ("groove3", 4, 7, _LOFI_GROOVE), ("break", 4, 4, _LOFI_GROOVE - {"kick"}),
               ("break2", 4, 4, _LOFI_GROOVE - {"kick", "lead"}), ("groove4", 4, 7, _LOFI_GROOVE),
               ("groove5", 4, 6, _LOFI_GROOVE), *_LOFI_TAIL),
    "lofi32": (*_LOFI_INTRO, ("drop", 8, 7, _LOFI_GROOVE), ("groove2", 4, 6, _LOFI_GROOVE),
               ("break", 4, 4, _LOFI_GROOVE - {"kick"}), *_LOFI_TAIL),
    # #6884 Б4: брейк сразу после темы, петли до и после второго брейка — иначе
    "breakfirst48": (*_LOFI_INTRO, ("drop", 8, 7, _LOFI_GROOVE), ("break", 4, 4, _LOFI_GROOVE - {"kick"}),
                     ("groove2", 4, 6, _LOFI_GROOVE), ("groove3", 8, 7, _LOFI_GROOVE),
                     ("break2", 4, 4, _LOFI_GROOVE - {"kick", "lead"}), ("groove4", 4, 7, _LOFI_GROOVE), *_LOFI_TAIL),
    # #6884 Б4: длинный — петли по 8 тактов, тот же порядок смен, что у lofi48, без второго брейка
    "lofi64": (*_LOFI_INTRO, ("drop", 8, 7, _LOFI_GROOVE), ("groove2", 8, 6, _LOFI_GROOVE),
               ("groove3", 8, 7, _LOFI_GROOVE), ("break", 8, 4, _LOFI_GROOVE - {"kick"}),
               ("groove4", 8, 7, _LOFI_GROOVE), ("groove5", 8, 6, _LOFI_GROOVE), *_LOFI_TAIL),
}
_LOFI_ENERGY_FORMS: Mapping[int, Tuple[str, ...]] = {
    1: ("lofi32", "lofi48"), 2: ("lofi32", "lofi48", "breakfirst48"), 3: ("lofi48", "lofi32", "breakfirst48"),
    4: ("lofi48", "breakfirst48", "lofi64"), 5: ("lofi48", "lofi64"),
}
#: Тёплый верх — статичный: клавиши и лид под LPF 2.8 кГц всю форму (у ``rhpiano`` верх и так < 0.01 энергии), в
#: петлях без бочки — 2 кГц. Брейк-луп фильтра не получает (рендер нарезки ``loop`` LPF не выражает), его темнит
#: замедление: ``rate`` = темп сета/темп брейка ≈ 0.6–0.7. Свипа хвоста блэнда до 300 Гц нет (``lpf_tail_sections``
#: пусто): судья итерации 1 — «уход LPF до 300 Гц — каша».
_LOFI_SECTION_LPF: Mapping[str, Tuple[float, float]] = {
    **{name: (2800.0, 2800.0) for name in ("intro", "intro_low", "drop", "groove2", "groove3", "groove4", "groove5",
                                           "outro", "outro_tail")},
    "break": (2000.0, 2000.0), "break2": (2000.0, 2000.0),
}
_LOFI_SECTIONS: Tuple[str, ...] = tuple(dict.fromkeys(name for form in _LOFI_FORMS.values() for name, *_r in form))
#: Секции брейк-лупа: петли формы, кроме ``groove2``/``groove5`` (брейк уходит) и окон блэнда.
_LOFI_BREAK_SECTIONS: Tuple[str, ...] = ("drop", "groove3", "break", "break2", "groove4")
_LOFI_WINDOW = _LOFI_GENRE_WINDOWS["lofi"]
#: Гармония под хук джаза и lo-fi (#6883, ревью аранжировщика Г1): аккорд держится реже (``hold_p`` 0.15 против 0.25) —
#: смены под мелодию, а не один аккорд на трек (Тетрис: тоника 96–98 % тактов → 48–56 %). Замер `dump_styles_hooks`
#: (9 стилей × 3 трека с хуками): ревью предлагало 0.10 и бонус петель 1.5 — покрытие мелодии аккордом у джаз-трека
#: на хуке ``robot`` падало 68/76 → 58/76; при 0.15 и прежнем бонусе 0.5 там 68/76, у остальных — не хуже −2/62.
CHANGES_HOOK_HARMONY = HookHarmony(hold_p=0.15)
_LOFI_STYLE = Style(
    synth_fit=0.3,  # ADR-0158 §3.2: В10: вердикта Шифу на слух нет — предложение ADR-0158 §3.2
    bpm=_LOFI_WINDOW.bpm, swing=(0.09, 0.14), modes=("dorian", "minor", "major"),
    kick_pool=_LOFI_WINDOW.kick_pool, looks=_LOFI_LOOKS, kits=_LOFI_KITS,
    # Регистры (итерация 2): бас 40–52 — читаем на колонках робота (итерация 1: 35–49 «пропадает»), мелодия ниже —
    # 59–79 (пэд 45–64: обычный низ 47 + 12, ``compose.hook_register``; терции ``drop2`` — в том же коридоре,
    # ``compose.develop_register``), а не 71–83.
    registers={"bass": (40, 52), "pad": (45, 64), "lead": (59, 79)},
    timbres=_LOFI_TIMBRES, default_timbre="warm", bass_figures=_LOFI_WINDOW.bass_figures,
    pad_figures=_LOFI_WINDOW.pad_figures, comp_rhythms=_LOFI_COMP_RHYTHMS, lead_figures=("motif",), chord_size=4,
    progressions=_LOFI_PROGRESSIONS,
    harmonic_dominant=False,  # #3550 Г4: lo-fi держит минорную v (мягкая каденция жанра), остальные — мажорную V
    hook_harmony=CHANGES_HOOK_HARMONY,  # #6883 Г1: смены аккордов, а не тоника на весь трек
    min_loop_chords=3,  # #6883 Г2: петля хука — не меньше трёх ступеней
    forms=_LOFI_FORMS, opening_form="lofi48", energy_forms=_LOFI_ENERGY_FORMS, blend=_CLUB_BLEND,
    # Брейк-луп пака (роль ``loop``, нарезка восьмыми по порядку — ``chop``, ``tempo=`` растягивает под темп сета) в
    # петлях :data:`_LOFI_BREAK_SECTIONS`; шипение пластинки (роль ``fx`` из подложек ``texture``) — каждый такт всей
    # формы (``fx_bars`` 1: файл 8 с, удар — такт).
    layer_sections={"loop": _LOFI_BREAK_SECTIONS, "fx": _LOFI_SECTIONS}, genre_windows=_LOFI_GENRE_WINDOWS,
    # Брейки: Sonic Pi, замедленные до 0.6–0.7 (как до #6884), и хип-хоп лупы пака Renardo (#6884 Б2): ``hiphop_1``
    # (102, замедление 0.7–0.9), ``jazzhop_1`` (138, полутемп — 0.5–0.67). Список явный: брейки dnb/breaks — не сюда.
    loop_names=("sonicpi_loop_amen", "sonicpi_loop_amen_full", "sonicpi_loop_breakbeat", "pg_loop_hiphop_1",
                "pg_loop_jazzhop_1"),
    # Уровни: робот 08.10 (comping/walking) — низ 0.77/0.76 по медиане окон 20 с. #3557: бочка громче на 1 дБ (судья:
    # «бочка тихая»), бас тише на 1 дБ (целые ноты звучат дольше четвертей walking). Итерация 2 (судья 13.10): малый
    # +3 дБ («не даёт ответа на 2 и 4»), хэт −3 дБ («доминирует»), шипение −54 → −42 (на −54 не слышно). Итерация 3:
    # брейк −38 (у клуба −40 — второй слой, здесь грув), бочка −37 (опора под бочкой брейка), шипение −35 (на −42 судья
    # не слышал: у ``vinyl_hiss`` 58 % энергии < 150 Гц, треск 2–4 кГц — 4 %). 24.12: брейк и бочка на −38/−37 на
    # деле звучали на −50/−57 (:data:`FILE_LOUDNESS_DB`) — брейк с верным замером встал на свою цель, бочка −37 → −34.
    role_level_db={"kick": -34.0, "bass": -35.0, "pad": -41.0, "lead": -49.0, "clap": -39.0, "hats": -60.0,
                   "loop": -38.0, "fx": -35.0},
    duck_roles=_SOFT_DUCK_ROLES, section_lpf=_LOFI_SECTION_LPF, lpf_roles=("pad", "lead"),
    lpf_tail_sections=(),
    stereo={"pad": {"pan": 0.5, "detune": PAD_DETUNE}},
    # A9-модель занижает низ lo-fi против записи робота 08.10 на 0.09–0.32 (удары файлами в модели — оценки): порог
    # 0.4 — только страховка от трека совсем без низа; калибровка модели lo-fi не сделана. #3557, итерация 1 (робот
    # 13.10, set41024): модель 0.41 после пэда −4 дБ, запись — низ 0.62–0.88 (медиана окон 20 с 0.78): модель ниже
    # записи на ≈ 0.37. С шипением на −42 модель (шум — середина) при пороге 0.4 глушила Rhodes на 6–10 дБ; порог 0.3.
    a9_model_low=0.3,
    # Клэпа нет ни в одном треке: малый — в брейк-лупе (форма клуба ставит клэп перед дропом — снимается здесь).
    thin_roles={energy: ("clap",) for energy in ENERGY_LEVELS}, swing_roles=("kick", "bass", "pad", "lead"),
    # Педаль ``drum_cymbal_pedal`` снята (итерация 2: судья — «педальный цимбал доминирует»)
    drum_files={"hats": ("muldjord_hihatclosed_16", "muldjord_hihatclosed_18") + _drums_of("lofi", "hats")},
    roll_bars=0, bass_riffs=_LOFI_BASS_RIFFS, bass_riff_sets=_LOFI_BASS_RIFF_SETS, loop_roles=("break",),
    fx_roles=("texture",), fx_bars=1,
    # Руки хэта окон блэнда — 0..12 мс; лид — 2 такта из 4, реже.
    humanize=Humanize(late_ms=12, soften=0.3, cycle_bars=4, roles={"hats": 0}),
    lead_mask="xx..x...",
)

# ── Стиль ``rock`` (ADR-0153 S5): бэкбит 2/4, филлы томами на стыках, пауэр-аккорды, бас-рифф, куплет/припев/бридж ──
#: Эталоны 07.10 (``style_reference_profiles.md``, 16 кГц, медиана [p10..p90] окон 20 с): classic rock — низ < 150 Гц
#: 0.37 [0.11..0.63], середина 0.54, верх 0.10, crest 15.1, LR 0.76, темп ≈ 110 [81..140], свинг ≈ 1.2 (прямые восьмые);
#: grunge (Nirvana) — низ 0.66 [0.26..0.84], середина 0.31, crest 13.2, LR 0.87, темп ≈ 121. Один норматив низа на
#: «рок» неверен (вывод 1 эталонов) — два окна-подстиля со своими уровнями ролей и порогом A9-модели
#: (``GenreWindow.role_level_db``/``a9_model_low``). Окно выбирает слово фразы («гранж» — :data:`WINDOW_WORDS`), иначе
#: план по сиду со штрафом за окна прошлых сетов.
_ROCK_HALF = Look("X.......X.......", SOFT_DUCK)
_ROCK_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["rock"], SOFT_DUCK_DROP)), (5, Look(KICK_PATTERNS["rock_straight"], SOFT_DUCK)),
    (0, _ROCK_HALF))
_GRUNGE_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["grunge"], SOFT_DUCK_DROP)), (5, Look(KICK_PATTERNS["rock"], SOFT_DUCK)), (0, _ROCK_HALF))
#: Уровни ролей (шкала модели, роль звучит всю секцию): гитара (пэд, пауэр-аккорды) — середина 150–2000 Гц, малый
#: громче клубного клэпа; у гранжа бочка и бас громче. Подобраны по записям робота 08.10 (``jack_rec`` 150 с, моно-сумма,
#: окна 20 с, медиана): classic — низ 0.39 [0.33..0.42], середина 0.59, crest 13.3, LR 0.97 (эталон 0.37/0.54/15.1/0.76);
#: grunge — низ 0.74 [0.52..0.80], середина 0.25, crest 13.4, LR 0.98 (эталон 0.66/0.31/13.2/0.87); при бочке/басе
#: гранжа −35/−34 низ был 0.47. A9-модель для рока не откалибрована (classic 0.09 при записи 0.39: удары файлами паков
#: и хвосты в модели — оценки), порог 0.05 — только страховка от трека без низа.
#: 24.12 (:data:`FILE_LOUDNESS_DB`): на тех записях удары звучали на 13–20 дБ тише целей (бочка −57, малый −59, хэты
#: −76) — рок без ударных. С верным замером бочка classic −39 → −33 (под басом на 9 дБ, у клуба — на 8), малый −2 дБ.
_ROCK_CLASSIC_LEVEL_DB: Mapping[str, float] = {
    "kick": -33.0, "bass": -39.0, "pad": -33.0, "lead": -47.0, "clap": -44.0, "hats": -55.0, "toms": -46.0,
    "fx": -44.0}
_ROCK_GRUNGE_LEVEL_DB: Mapping[str, float] = {
    "kick": -32.0, "bass": -31.0, "pad": -33.0, "lead": -49.0, "clap": -43.0, "hats": -56.0, "toms": -45.0,
    "fx": -44.0}
_ROCK_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    "classic": GenreWindow((100, 125), ("rock_r", "acoustic", "rock_r2"), _ROCK_LOOKS, ("riff",), ("power_chords",),
                           _ROCK_CLASSIC_LEVEL_DB, 0.05),
    "grunge": GenreWindow((110, 130), ("rock_r2", "rock_l", "rock_r"), _GRUNGE_LOOKS, ("riff",), ("power_chords",),
                          _ROCK_GRUNGE_LEVEL_DB, 0.05),
}
#: Хэты восьмыми (акцент на доле), «толкающие» (акцент на «и»), четверти (райд): удары только на восьмых.
_ROCK_KITS: Mapping[str, Mapping[str, str]] = {
    "eighths": {"hats": "X.x.X.x.X.x.X.x.", "perc": "................"},
    "pushed": {"hats": "x.X.x.X.x.X.x.X.", "perc": "................"},
    "quarters": {"hats": "X...x...X...x...", "perc": "................"},
}
#: Лид — читаемый темой (:data:`THEME_LEAD_OK`, #3522): ``saw``/``pulse`` — «гитарное» соло, ``brass``/``pluck``/``arpy``/
#: ``keys``; бас — с низом на роботе ≥ 0.6. Гитара (В4, проба прелоада 08.10): ``fuzz`` проиграл — его патч (#3008)
#: делит ``freq`` на 2 и модулирует ``Saw`` между 0.5 и 1.5 частоты ноты: пауэр-аккорд в регистре гитары звучит
#: суб-октавой, низ записи 0.79 и 0.75 при бочке/басе −36 и −42 дБ (середина 0.18–0.25, LR 1.00 — гитары не слышно);
#: ``dirt`` — без замера громкости и полос (в таблицах модели его нет). ``saw`` (замер в рамке пэда, середина 0.94) дал
#: низ 0.39 — «чистая» гитара без перегруза; перегруз — свой ``rbx_guitar`` (фильтр до ``tanh``, пересборка образа).
_ROCK_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    "dark": {"lead": ("saw", "pluck"), "bass": ("jbass", "bass"), "pad": ("saw",)},
    "hard": {"lead": ("saw", "pulse", "arpy"), "bass": ("jbass", "bass"), "pad": ("saw",)},
    "bright": {"lead": ("arpy", "pluck", "saw"), "bass": ("bass", "jbass"), "pad": ("saw",)},
    "warm": {"lead": ("brass", "saw", "keys"), "bass": ("bass", "jbass", "subbass"), "pad": ("saw",)},
}
#: Прогрессии по ступеням (аккорд на 2 такта): i–bVII–bVI–bVII, i–bVI–bVII–i, I–IV–bVII–IV, I–bVII–IV–I (каденция
#: bVII→I), i–iv–v–iv, i–bVI–iv–v, I–V–vi–IV. Ступени 0, 3, 4, 5, 6 — ни одного уменьшённого аккорда в миноре и
#: миксолидийском: квинта ступени — чистая, пауэр-аккорд в ладу.
_ROCK_PROGRESSIONS: Tuple[Tuple[int, ...], ...] = (
    (0, 6, 5, 6), (0, 5, 6, 0), (0, 3, 6, 3), (0, 6, 3, 0), (0, 3, 4, 3), (0, 5, 3, 4), (0, 4, 5, 3),
)
_ROCK_DRUMS = frozenset({"kick", "hats", "clap"})
_ROCK_FULL = _ROCK_DRUMS | {"bass", "pad", "lead", "toms"}
#: Форма рока (ADR-0153 §3: verse/chorus/bridge): интро 4+4 и хвост outro/outro_tail 4+4 — как у клуба (блэнд двух
#: дек, ``model.blend_bars``); куплет — начало хука, припев — хук (первый — тема целиком), бридж — хук вдвое медленнее
#: (:data:`SECTION_KINDS`). Филл томами — последний такт каждой секции (``Style.fill_joints``), крэш — первая доля
#: секций с ``fx``.
_ROCK_INTRO: FormSpec = (
    ("intro", _CLUB_BLEND[1], 2, frozenset({"hats", "pad"})),
    ("intro_low", _CLUB_BLEND[0] - _CLUB_BLEND[1], 3, _ROCK_DRUMS | {"bass", "pad", "toms"}),
)
_ROCK_TAIL: FormSpec = (
    ("outro", 8 - (_CLUB_BLEND[0] - _CLUB_BLEND[1]), 3, _ROCK_DRUMS | {"bass", "pad"}),
    ("outro_tail", _CLUB_BLEND[0] - _CLUB_BLEND[1], 1, frozenset({"hats", "pad"})),
)
_ROCK_FORMS: Mapping[str, FormSpec] = {
    "rock48": (*_ROCK_INTRO, ("verse", 8, 5, _ROCK_FULL), ("chorus", 8, 8, _ROCK_FULL), ("verse2", 8, 6, _ROCK_FULL),
               ("chorus2", 8, 9, _ROCK_FULL), *_ROCK_TAIL),
    "rock32": (*_ROCK_INTRO, ("verse", 8, 5, _ROCK_FULL), ("chorus", 8, 8, _ROCK_FULL), *_ROCK_TAIL),
    "rock64": (*_ROCK_INTRO, ("verse", 8, 5, _ROCK_FULL), ("chorus", 8, 8, _ROCK_FULL), ("verse2", 8, 6, _ROCK_FULL),
               ("chorus2", 8, 9, _ROCK_FULL), ("bridge", 8, 4, _ROCK_FULL), ("chorus3", 8, 9, _ROCK_FULL),
               *_ROCK_TAIL),
    # Первый трек сета: припев (тема) сразу после интро (#3427), куплет и бридж — потом.
    "chorusfirst48": (*_ROCK_INTRO, ("chorus", 8, 8, _ROCK_FULL), ("verse", 8, 5, _ROCK_FULL),
                      ("bridge", 8, 4, _ROCK_FULL), ("chorus2", 8, 9, _ROCK_FULL), *_ROCK_TAIL),
}
_ROCK_ENERGY_FORMS: Mapping[int, Tuple[str, ...]] = {
    1: ("rock32", "rock48"), 2: ("rock32", "rock48"), 3: ("rock32", "rock48", "chorusfirst48"),
    4: ("rock32", "rock48", "chorusfirst48", "rock64"), 5: ("rock64", "rock48", "chorusfirst48"),
}
#: Филлы томами — последний такт секции (``X``/``x`` — акцент 3/2): последняя доля 16-ми, третья доля восьмыми +
#: четвёртая 16-ми, «и» третьей + 16-е, две доли 16-ми. Малый и бочка молчат с последней доли (``clap_fill`` ``cut``,
#: ``rhythm.KICK_CUT_STEP``).
_ROCK_TOM_FILLS: Tuple[str, ...] = (
    "............xxXX", "........x.x.xxXX", "..........x.xxXX", "........xxxxxxXX")
#: Ритмы пауэр-аккордов по тактам по кругу: палм-мьют восьмыми (16-я звучит, 16-я глушится), открытые восьмые,
#: снова палм-мьют, «толчок» 3+3+2.
_ROCK_POWER_CHUG = tuple((step, 1) for step in range(0, 16, 2))
_ROCK_POWER_DRIVE = tuple((step, 2) for step in range(0, 16, 2))
_ROCK_POWER_RHYTHMS: Tuple[Tuple[Tuple[int, int], ...], ...] = (
    _ROCK_POWER_CHUG, _ROCK_POWER_DRIVE, _ROCK_POWER_CHUG, ((0, 3), (3, 3), (6, 2), (8, 3), (11, 3), (14, 2)))
#: Рифф баса: такт восьмыми на тоне такта, такт с квинтой и октавой в конце (двутактовый рифф по кругу).
_ROCK_BASS_RIFFS: Tuple[str, ...] = ("RRRRRRRR", "RRRRRRFO")
#: #6884: другие двутактовые риффы — трек берёт один набор по сиду (было: один рифф на весь стиль; вердикт Шифу 13.10
#: «не рок»): галоп «да-да-дам» с квинтой и октавой, прима–квинта по половинам такта, тяжёлый с протяжкой (гранж).
_ROCK_BASS_RIFF_SETS: Tuple[Tuple[str, ...], ...] = (
    ("R.RRR.RR", "R.RRF.FO"), ("RRRRFFFF", "RRRROOFF"), ("R...R.R.", "R...F.O."))
#: #6884: другие наборы ритмов пауэр-аккордов — «толчок» 3+3+2 через такт с палм-мьютом и открытыми восьмыми; удары
#: со стопами (аккорд — «и» 2 — доля 3 — 4-я доля целиком). Звучат около половины такта, как :data:`_ROCK_POWER_RHYTHMS`
#: (прибавка уровня ``PAD_FIGURES["power_chords"]`` та же).
_ROCK_POWER_PUSH = ((0, 3), (3, 3), (6, 2), (8, 3), (11, 3), (14, 2))
_ROCK_POWER_RHYTHM_SETS: Tuple[Tuple[Tuple[Tuple[int, int], ...], ...], ...] = (
    (_ROCK_POWER_PUSH, _ROCK_POWER_CHUG, _ROCK_POWER_PUSH, _ROCK_POWER_DRIVE),
    (((0, 2), (6, 2), (8, 2), (12, 4)), _ROCK_POWER_CHUG, ((0, 2), (6, 2), (8, 2), (12, 4)), _ROCK_POWER_PUSH),
)
_ROCK_SECTION_LPF: Mapping[str, Tuple[float, float]] = {"outro_tail": (LPF_TOP_HZ, 300.0)}
_ROCK_WINDOW = _ROCK_GENRE_WINDOWS["classic"]
_ROCK_STYLE = Style(
    synth_fit=0.0,  # ADR-0158 §3.2: вердикт Шифу 13.10 «не рок, а какой-то калл», #3597
    min_loop_chords=3,  # #6883 Г2: петля хука — не меньше трёх ступеней
    bpm=_ROCK_WINDOW.bpm, swing=(0.0, 0.02), modes=("minor", "mixolydian"),
    kick_pool=_ROCK_WINDOW.kick_pool, looks=_ROCK_WINDOW.looks, kits=_ROCK_KITS,
    registers={"bass": (36, 52), "pad": (43, 67), "lead": (55, 84)},
    timbres=_ROCK_TIMBRES, default_timbre="hard", bass_figures=_ROCK_WINDOW.bass_figures,
    pad_figures=_ROCK_WINDOW.pad_figures, lead_figures=("motif",), chord_size=3, progressions=_ROCK_PROGRESSIONS,
    forms=_ROCK_FORMS, opening_form="chorusfirst48", energy_forms=_ROCK_ENERGY_FORMS, blend=_CLUB_BLEND,
    layer_sections={"fx": ("verse", "chorus", "verse2", "chorus2", "bridge", "chorus3")},
    genre_windows=_ROCK_GENRE_WINDOWS,
    role_level_db=_ROCK_CLASSIC_LEVEL_DB, duck_roles=_SOFT_DUCK_ROLES, section_lpf=_ROCK_SECTION_LPF,
    lpf_roles=("bass", "pad", "lead"), lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS,
    # Ширина: эталоны LR 0.76 (classic) / 0.87 (grunge) — гитара двумя голосами с расстройкой (дабл-трек) не шире
    # ±0.3, остальное в центре (удары файлами паков ширины не выражают).
    stereo={"pad": {"pan": 0.3, "detune": PAD_DETUNE}},
    a9_model_low=0.05,
    thin_roles={},
    drum_files={"clap": ("muldjord_snare_40", "muldjord_snare_43") + _drums_of("rock", "clap"),
                "hats": ("muldjord_hihatclosed_16", "muldjord_hihatclosed_18", "muldjord_rider_07"),
                "toms": ("muldjord_tom1_08", "muldjord_tom2_08", "muldjord_tom3_08", "muldjord_tom4_09")},
    backbeat_kinds=("intro_low", "build", "build2", "drop", "drop2", "break", "outro"),
    roll_bars=0, fill_joints=True, clap_fill="cut", tom_fills=_ROCK_TOM_FILLS, fx_roles=("crash",),
    power_rhythms=_ROCK_POWER_RHYTHMS, bass_riffs=_ROCK_BASS_RIFFS,
    power_rhythm_sets=_ROCK_POWER_RHYTHM_SETS, bass_riff_sets=_ROCK_BASS_RIFF_SETS,
)

# ── Стиль ``jazz`` (ADR-0153 S6): head–solo–head, свинг ≈ 1.5–1.7, walking, comping, соло по сменам темы ──────────
#: Эталон джаз-кафе 07.10 (``style_reference_profiles.md``, 16 кГц, медиана [p10..p90] окон 20 с): низ < 150 Гц 0.27
#: [0.08..0.48], середина 0.73, crest 17.8, LR 0.85, LUFS −18, σ по минутам 1.6 дБ, свинг 1.54 [1.13..2.39], темп ≈ 96
#: [90..121], пики в 12-TET 0.90. Окна: ``swing`` 104–125 (свинг-квартет: comping, бочка «пёрышком» четвертями),
#: ``ballad`` 90–104 (медиана эталона 96: comping реже, пэд иногда держит аккорд). Свинг 0.20–0.25 доли восьмой: ratio
#: (1 + s)/(1 − s) = 1.50–1.67 — эталон 1.54, не триоль 2.0. Насос мягкий (H7); низ держит walking-бас контрабасового
#: регистра (28–50), бочка тихая.
_JAZZ_LOOKS: Tuple[Tuple[int, Look], ...] = (
    (7, Look(KICK_PATTERNS["four_on_floor"], SOFT_DUCK_DROP)),
    (0, Look("X.......X.......", SOFT_DUCK)),
)
_JAZZ_GENRE_WINDOWS: Mapping[str, GenreWindow] = {
    "swing": GenreWindow((104, 125), ("jazz", "soft", "acoustic"), _JAZZ_LOOKS, ("walking", "walking", "twofeel"),
                         ("comping",)),
    "ballad": GenreWindow((90, 104), ("soft", "jazz"), _JAZZ_LOOKS, ("walking", "twofeel"),
                          ("comping", "comping", "held")),
}
#: Райд «динь, динь-да-динь»: четверти + «и» второй и четвёртой доли (оффбит-восьмую качает свинг), акцент 2 и 4.
_JAZZ_KITS: Mapping[str, Mapping[str, str]] = {
    "ride": {"hats": "x...X.x.x...X.x.", "perc": "................"},
    "ride_skip": {"hats": "x...X.x.x...X...", "perc": "................"},
    "ride_push": {"hats": "x...X.x.x.x.X.x.", "perc": "................"},
}
#: Лид — читаемый темой (:data:`THEME_LEAD_OK`): ``brass`` (духовой вместо сакса: ``soprano``/``eoboe``/``flute``
#: порога не прошли, :data:`LEAD_CLARITY`), ``keys`` (фортепиано), ``pluck`` (гитара), ``arpy``. Бас — с низом на
#: роботе ≥ 0.6 (``bass``/``jbass``/``subbass``, четвертями — контрабаса в прелоаде нет). #6884 (24.12): ``jbass``
#: вернулся — снят он был за низ 0.04 в раунде 2 #3549, когда звучал двумя октавами ниже нот; на высоте нот его
#: полосы как у ``bass`` (низ 0.69 против 0.64); ``subbass`` (почти синус) — в «тёмной» и «тёплой». Пэд comping —
#: ``sinepad``/``space``/``ambi``: ``strings`` снят (#3549) — на потолке ``amp`` он −41.8 дБ, на 4.8 дБ ниже цели
#: пэда, и comping тонул; ``rhpiano`` (на потолке −38.5) и ``epiano`` (−40.7) замерены, в джазе не пробовали.
_JAZZ_TIMBRES: Mapping[str, Mapping[str, Tuple[str, ...]]] = {
    # #6884 Б3: ``rhodes`` — электропиано в «тёмной» и «тёплой» (на потолке ``amp`` −44.9 при цели лида −45)
    "dark": {"lead": ("brass", "keys", "rhodes"), "bass": ("bass", "jbass", "subbass"), "pad": ("sinepad", "space")},
    "hard": {"lead": ("brass", "arpy", "keys"), "bass": ("bass", "jbass"), "pad": ("sinepad", "ambi")},
    "bright": {"lead": ("keys", "pluck", "brass"), "bass": ("jbass", "bass"), "pad": ("ambi", "sinepad")},
    "warm": {"lead": ("brass", "keys", "pluck", "rhodes"), "bass": ("bass", "jbass", "subbass"),
             "pad": ("sinepad", "ambi")},
}
#: Петли ii–V–I и оборотов (I–vi–ii–V, iii–vi–ii–V): их переходы — априорный бонус Витерби под мелодию
#: (``HookHarmony.style_bonus``), а не шаблон поверх темы.
_JAZZ_PROGRESSIONS: Tuple[Tuple[int, ...], ...] = (
    (1, 4, 0, 0), (0, 5, 1, 4), (2, 5, 1, 4), (1, 4, 0, 5), (0, 3, 1, 4),
)
#: Comping мимо сильных долей 1 и 3 (там тема): «Чарльстон со второй доли» (2 и «и» 3), упреждения «и» 2 / «и» 4,
#: обращённый Чарльстон («и» 1 и 4), три удара.
_JAZZ_COMP_RHYTHMS: Tuple[Tuple[Tuple[int, int], ...], ...] = (
    ((4, 2), (10, 3)), ((6, 2), (14, 2)), ((2, 2), (12, 3)), ((6, 3), (12, 2), (14, 2)),
)
#: Фразы соло по 2 такта (шаги 16-х, длины): восьмые — бибоп-линия, синкопа с «и» первой, подхват со второй доли,
#: редкая «вопросом»; хвост каждой — пауза ≥ четверти.
_JAZZ_SOLO_PHRASES: Tuple[Tuple[Tuple[int, int], ...], ...] = (
    ((0, 2), (2, 2), (4, 2), (6, 2), (8, 2), (10, 2), (12, 2), (14, 2), (16, 4), (20, 6)),
    ((2, 2), (4, 2), (6, 4), (10, 2), (12, 2), (14, 2), (16, 2), (18, 2), (20, 8)),
    ((4, 2), (6, 2), (8, 2), (10, 2), (12, 2), (14, 2), (16, 2), (18, 2), (20, 2), (22, 2), (24, 4)),
    ((0, 4), (6, 2), (8, 4), (14, 6), (24, 2), (26, 4)),
)
_JAZZ_DRUMS = frozenset({"kick", "hats", "clap"})
_JAZZ_FULL = _JAZZ_DRUMS | {"bass", "pad", "lead"}
#: Форма head–solo–head (§3): интро 4+4 и хвост 4+4 — блэнд двух дек, как у клуба; голова — тема целиком
#: (:data:`THEME_SECTION`: секция растёт на длину темы), соло — 16 тактов по сменам темы с каденцией ii–V–I в конце,
#: вторая голова — хук в терциях. ``jazz64`` — два квадрата соло; ``trade48`` (#6884 Б4) — два соло по 8 тактов
#: («размены»); ``head32`` — голова дважды без соло (тихий трек, баллада).
_JAZZ_INTRO: FormSpec = (
    ("intro", _CLUB_BLEND[1], 2, frozenset({"hats", "pad"})),
    ("intro_low", _CLUB_BLEND[0] - _CLUB_BLEND[1], 3, _JAZZ_DRUMS | {"bass", "pad"}),
)
_JAZZ_TAIL: FormSpec = (
    ("outro", 8 - (_CLUB_BLEND[0] - _CLUB_BLEND[1]), 3, _JAZZ_DRUMS | {"bass", "pad"}),
    ("outro_tail", _CLUB_BLEND[0] - _CLUB_BLEND[1], 1, frozenset({"hats", "pad"})),
)
_JAZZ_FORMS: Mapping[str, FormSpec] = {
    "jazz48": (*_JAZZ_INTRO, ("head", 8, 7, _JAZZ_FULL), ("solo", 16, 8, _JAZZ_FULL), ("head2", 8, 8, _JAZZ_FULL),
               *_JAZZ_TAIL),
    "jazz64": (*_JAZZ_INTRO, ("head", 8, 7, _JAZZ_FULL), ("solo", 16, 8, _JAZZ_FULL), ("solo2", 16, 9, _JAZZ_FULL),
               ("head2", 8, 8, _JAZZ_FULL), *_JAZZ_TAIL),
    "trade48": (*_JAZZ_INTRO, ("head", 8, 7, _JAZZ_FULL), ("solo", 8, 8, _JAZZ_FULL), ("solo2", 8, 9, _JAZZ_FULL),
                ("head2", 8, 8, _JAZZ_FULL), *_JAZZ_TAIL),
    "head32": (*_JAZZ_INTRO, ("head", 8, 7, _JAZZ_FULL), ("head2", 8, 8, _JAZZ_FULL), *_JAZZ_TAIL),
}
_JAZZ_ENERGY_FORMS: Mapping[int, Tuple[str, ...]] = {
    1: ("head32", "jazz48"), 2: ("jazz48", "head32"), 3: ("jazz48", "trade48", "jazz64"),
    4: ("jazz48", "trade48", "jazz64"), 5: ("jazz64", "trade48", "jazz48"),
}
#: Уровни ролей (шкала модели): лёгкий контрабас, бочка «пёрышком», comping и лид — середина, райд слышен. Приёмка S7
#: (робот 08.10, образ 3e4df37e5, трек 1 ``sinepad``/``keys``/``bass``, уровни −46/−37/−40/−46/−50/−50): низ 0.58,
#: середина 0.41, crest 13.1 против эталона 0.27/0.73/17.8. #3549, раунд 1 (робот 08.10 05:19Z, hotpatch 1d95c5cf6,
#: −48/−43/−37/−44/−50/−47, 2 сета, первые 140 с): низ 0.16 / 0.09, середина 0.82 / 0.90 — перелёт на ≈ 4 дБ (лид
#: ``brass`` и пэд ``ambi`` громче, чем ``keys``/``sinepad`` трека S7); раунд 2 — бас −39, бочка −47, лид −45: трек
#: ``ambi``/``brass``/``bass`` — низ 0.25, середина 0.74, crest 18.4 (с ``jbass`` — 0.04: он звучал двумя октавами
#: ниже нот). На потолке ``amp`` пэд ``sinepad`` — −39.0 дБ при цели −37, ``space`` — −35.9, ``ambi`` — −33.2.
#: Проверка — запись робота, не модель (A9-модель джаза не откалибрована). 24.12 (:data:`FILE_LOUDNESS_DB`): райд,
#: педаль и бочка на тех записях звучали на 17–18 дБ тише целей; райд и педаль с верным замером встали на цель, бочка
#: −47 → −43 — «пёрышко» на 15 дБ тише баса.
_JAZZ_ROLE_LEVEL_DB: Mapping[str, float] = {
    "kick": -43.0, "bass": -39.0, "pad": -37.0, "lead": -45.0, "clap": -50.0, "hats": -47.0}
_JAZZ_WINDOW = _JAZZ_GENRE_WINDOWS["swing"]
_JAZZ_STYLE = Style(
    synth_fit=0.3,  # ADR-0158 §3.2: не принимался Шифу на слух — ADR-0158 §3.2
    bpm=_JAZZ_WINDOW.bpm, swing=(0.20, 0.25), modes=("major", "dorian", "minor"),
    hook_harmony=CHANGES_HOOK_HARMONY,  # #6883 Г1: ii–V–I под хук, а не один аккорд на весь трек
    min_loop_chords=3,  # #6883 Г2: петля хука — не меньше трёх ступеней (ii–V–I, обороты)
    kick_pool=_JAZZ_WINDOW.kick_pool, looks=_JAZZ_LOOKS, kits=_JAZZ_KITS,
    registers={"bass": (28, 50), "pad": (46, 72), "lead": (60, 86)},
    timbres=_JAZZ_TIMBRES, default_timbre="warm", bass_figures=_JAZZ_WINDOW.bass_figures,
    pad_figures=_JAZZ_WINDOW.pad_figures, lead_figures=("motif",), chord_size=5, progressions=_JAZZ_PROGRESSIONS,
    forms=_JAZZ_FORMS, opening_form="jazz48", energy_forms=_JAZZ_ENERGY_FORMS, blend=_CLUB_BLEND,
    layer_sections={}, genre_windows=_JAZZ_GENRE_WINDOWS,
    role_level_db=_JAZZ_ROLE_LEVEL_DB, duck_roles=_SOFT_DUCK_ROLES, section_lpf={"outro_tail": (LPF_TOP_HZ, 300.0)},
    lpf_roles=("bass", "pad", "lead"), lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS,
    # Ширина: эталон LR 0.85 (робот S7 0.99). Comping — два голоса с расстройкой на ±pan. Замер #3549 (первые 140 с
    # сета): ±0.4 (S7) — 0.99; ±0.6 — 0.98 / 0.93; ±0.9 — 0.35 / 0.55. Короткие удары comping почти не расходятся
    # расстройкой, поэтому LR от pan сильно нелинеен; ±0.7 — интерполяция к 0.8–0.9. Бас, бочка и лид — в центре;
    # удары файлами паков (райд, педаль) ширины не выражают (``render.renardo``), а панорама моно корреляцию не снижает.
    stereo={"pad": {"pan": 0.7, "detune": PAD_DETUNE}},
    # A9-модель для джаза не откалибрована (удары файлами и walking в модели — оценки): порог — страховка от трека
    # без низа, норма — эталон 0.27 [0.08..0.48] по записи. Модель занижает низ джаза: трек 1 приёмки S7 — модель 0.391,
    # запись 0.58 (отношение низ/середина в 2.2 раза ниже записи). С уровнями #3549 модель даёт 0.015–0.17, и порог
    # 0.05 глушил пэд на 2–8 дБ в 14 из 90 треков аудита — ровно против цели; 0.01 — только трек совсем без баса.
    a9_model_low=0.01,
    thin_roles={}, swing_steps=(2, 6, 10, 14), swing_roles=("kick", "clap", "bass", "pad", "lead"),
    approach_max_beats=1.0,
    # Райд — хэты (``muldjord_rider_*``, 2–8 кГц 0.51: на 16 кГц робота слышен), педаль хэта на 2 и 4 — роль клэпа.
    drum_files={"hats": ("muldjord_rider_07", "muldjord_rider_09") + _drums_of("jazz", "hats"),
                "clap": ("sonicpi_drum_cymbal_pedal",) + _drums_of("jazz", "clap")},
    comp_rhythms=_JAZZ_COMP_RHYTHMS,
    backbeat_kinds=("intro_low", "drop", "drop2", "solo", "outro"), roll_bars=0, clap_fill="cut",
    cadence=((1, ""), (4, "maj"), (0, "")), section_leads={"solo": "solo"},
    solo_phrases=_JAZZ_SOLO_PHRASES, solo_chromatic=0.4,
    # #3549: аудит S7 — м2/м9 лид–бас у 100 % треков, параллельные квинты/октавы у 62 %; walking обходит их сам.
    bass_lead_clash=(1, 11), bass_lead_parallels=(0, 7),
    # Динамика (#3549): crest робота 13.1 против 17.8 эталона — компрессор 4:1 с makeup 9 дБ давил атаки. Джазу
    # компрессор выключен (ratio 1, makeup 0), выравниватель тянет к −16 дБ: при crest ≈ 17 пик ≈ −1 dBFS — у потолка
    # лимитера, а не под ним. Громкость джаза ниже прочих стилей на ≈ 4–5 дБ — плата за динамику (эталон джаза тоже
    # тише рока на 5 LU).
    master={"lvlTarget": -16.0, "cmpRatio": 1.0, "makeup": 0.0},
)

#: Стили по ключу (ключ — ``ThemeProfile.style``/``SetPlan.style``). ``club`` — сегодняшние клубные таблицы побайтно
#: (``test_style_same_tracks``): 128–138 — решение Шифу 01.10 (ADR-0149 §12 В6, эталон живого диджея ~138); свинг
#: 5–10 % (ADR-0149 §3.4).
STYLES: Mapping[str, Style] = {
    "club": Style(
        bpm=_CLUB_GENRE_WINDOWS["club"].bpm, swing=(0.05, 0.10), modes=("minor", "dorian", "phrygian", "major"),
        kick_pool=("house", "deep", "techno", "garage"), looks=_CLUB_LOOKS, kits=_CLUB_KITS,
        registers=_CLUB_REGISTERS, timbres=_CLUB_TIMBRES, default_timbre="warm",
        bass_figures=_CLUB_GENRE_WINDOWS["club"].bass_figures, pad_figures=_CLUB_GENRE_WINDOWS["club"].pad_figures,
        lead_figures=("motif",),
        chord_size=3, progressions=_CLUB_PROGRESSIONS,
        forms=_CLUB_FORMS, opening_form=_CLUB_OPENING_FORM, energy_forms=_CLUB_ENERGY_FORMS,
        blend=_CLUB_BLEND, layer_sections=_CLUB_LAYER_SECTIONS, genre_windows=_CLUB_GENRE_WINDOWS,
        role_level_db=_CLUB_ROLE_LEVEL_DB, duck_roles=_CLUB_DUCK_ROLES, section_lpf=_CLUB_SECTION_LPF,
        lpf_roles=_CLUB_LPF_ROLES, lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS, stereo=_CLUB_STEREO,
        # #6884: хэт и клэп клуба — сэмплы ``play('-')``/``play('*')`` по сиду трека (было: сэмпл 0 на все треки; хэт 0 —
        # самый тихий в папке, ``amp`` на потолке), уровень — :data:`PLAY_SAMPLE_DB`.
        play_samples={"hats": (0, 2, 3, 4, 5), "clap": (0, 1, 3, 4, 5)},
        # A9′ (низ дропа на роботе ≥ 0.5) + запас в σ остатка модели (0.095 доли на дроп по 133 дропам, #3449):
        # при 0.55 ser7 терял ожидаемый LR дропов (0.64 → 0.56), при 0.6 LR ни в одном сете трёх серий не хуже
        a9_model_low=0.6,
    ),
    # ADR-0153 S1: поля стиля — первое окно (``rave``), как у клуба; всё окно стиля — 140–160 (три окна).
    # Свинг почти нулевой, лады — минор/фригийский (§3). Микс клубный: уровни ролей, сайдчейн, свип, стерео;
    # A9-модель — нижняя граница нормы рейва 0.6–0.85 (§2.1, гипотеза до эталона В1) = клубный порог.
    "rave": Style(
        bpm=_RAVE_GENRE_WINDOWS["rave"].bpm, swing=(0.0, 0.03), modes=("minor", "phrygian"),
        kick_pool=_RAVE_GENRE_WINDOWS["rave"].kick_pool, looks=_CLUB_LOOKS, kits=_RAVE_KITS,
        registers=_CLUB_REGISTERS, timbres=_RAVE_TIMBRES, default_timbre="hard",
        bass_figures=_RAVE_GENRE_WINDOWS["rave"].bass_figures, pad_figures=_RAVE_GENRE_WINDOWS["rave"].pad_figures,
        lead_figures=("motif",),
        chord_size=3, progressions=_CLUB_PROGRESSIONS,
        forms=_CLUB_FORMS, opening_form=_CLUB_OPENING_FORM, energy_forms=_CLUB_ENERGY_FORMS,
        blend=_CLUB_BLEND, layer_sections=_FX_ONLY, genre_windows=_RAVE_GENRE_WINDOWS,
        role_level_db=_RAVE_ROLE_LEVEL_DB, duck_roles=_CLUB_DUCK_ROLES, section_lpf=_RAVE_SECTION_LPF,
        lpf_roles=_CLUB_LPF_ROLES, lpf_tail_sections=_CLUB_LPF_TAIL_SECTIONS, stereo=_RAVE_STEREO,
        a9_model_low=0.6, drum_files=_RAVE_DRUM_FILES,
    ),
    # ADR-0153 S2: поля стиля — первое окно, как у клуба и рейва.
    "synthwave": Style(
        min_loop_chords=3,  # #6883 Г2: петля хука — не меньше трёх ступеней
        bpm=_SYNTHWAVE_GENRE_WINDOWS["synthwave"].bpm, kick_pool=_SYNTHWAVE_GENRE_WINDOWS["synthwave"].kick_pool,
        bass_figures=_SYNTHWAVE_GENRE_WINDOWS["synthwave"].bass_figures,
        pad_figures=_SYNTHWAVE_GENRE_WINDOWS["synthwave"].pad_figures, **_SYNTHWAVE_FIELDS),
    "chiptune": Style(
        bpm=_CHIPTUNE_GENRE_WINDOWS["chiptune"].bpm, kick_pool=_CHIPTUNE_GENRE_WINDOWS["chiptune"].kick_pool,
        bass_figures=_CHIPTUNE_GENRE_WINDOWS["chiptune"].bass_figures,
        pad_figures=_CHIPTUNE_GENRE_WINDOWS["chiptune"].pad_figures, **_CHIPTUNE_FIELDS),
    # ADR-0153 S3: поля стиля — первое окно.
    "breaks": Style(
        bpm=_BREAKS_GENRE_WINDOWS["breakbeat"].bpm, swing=(0.0, 0.05),
        kick_pool=_BREAKS_GENRE_WINDOWS["breakbeat"].kick_pool,
        looks=_BREAKS_LOOKS, bass_figures=_BREAKS_GENRE_WINDOWS["breakbeat"].bass_figures,
        pad_figures=_BREAKS_GENRE_WINDOWS["breakbeat"].pad_figures, progressions=_CLUB_PROGRESSIONS,
        genre_windows=_BREAKS_GENRE_WINDOWS, **_BREAKS_FIELDS),
    "dnb": Style(
        bpm=_DNB_GENRE_WINDOWS["dnb"].bpm, swing=(0.0, 0.03), kick_pool=_DNB_GENRE_WINDOWS["dnb"].kick_pool,
        looks=_DNB_LOOKS, bass_figures=_DNB_GENRE_WINDOWS["dnb"].bass_figures,
        pad_figures=_DNB_GENRE_WINDOWS["dnb"].pad_figures, progressions=_DNB_PROGRESSIONS,
        genre_windows=_DNB_GENRE_WINDOWS, **_DNB_FIELDS),
    "lofi": _LOFI_STYLE,
    "rock": _ROCK_STYLE,
    "jazz": _JAZZ_STYLE,
}
DEFAULT_STYLE = "club"
#: Слова фразы человека → стиль (ADR-0153 §4.1): основа слова (начало) → ключ :data:`STYLES`. Одна таблица:
#: грамматика роутера и ``dj_set`` берут стиль отсюда (``theme.match_style``); слов нет — :data:`DEFAULT_STYLE`.
STYLE_WORDS: Mapping[str, str] = {
    "рейв": "rave", "рэйв": "rave", "rave": "rave", "эйсид": "rave", "эсид": "rave", "acid": "rave",
    "хардкор": "rave", "hardcore": "rave",
    # ADR-0153 S2. «8-бит», «8битный» (цифра) — :data:`STYLE_PATTERNS`; «ретро» без «вейв» — не стиль (стоп-слово темы)
    "синтвейв": "synthwave", "синтвэйв": "synthwave", "synthwave": "synthwave", "ретровейв": "synthwave",
    "ретровэйв": "synthwave", "retrowave": "synthwave", "аутран": "synthwave", "outrun": "synthwave",
    "чиптюн": "chiptune", "chiptune": "chiptune", "восьмибит": "chiptune",
    # ADR-0153 S3. «брейк» без «бит/с» — не стиль («брейкданс», «брейк» трека); «драм» один — не стиль («драма»):
    # «драм-н-бейс», «брейк бит» словами врозь — :data:`STYLE_PATTERNS`. «джунгли» (тема) — не «джангл».
    "брейкбит": "breaks", "брейкс": "breaks", "breakbeat": "breaks", "breaks": "breaks",
    "днб": "dnb", "dnb": "dnb", "драмнбейс": "dnb", "драмэнбейс": "dnb", "драмнбэйс": "dnb", "джангл": "dnb",
    "jungle": "dnb", "drumnbass": "dnb",
    # #3508: клуб — стиль по умолчанию, но тема со своей строкой (киберпанк → synthwave) без слова его не выберет.
    # Основы «клубны/клубна/клубно/клубну», не «клуб»: «клубника» не стиль. «хаус»/«house»/«техно» не берём: «техно» — основа
    # темы cyber, «хаус» — «Доктор Хаус»; окна club/deep/breaks (ADR-0152) стиль не выбирают — окно внутри club.
    "клубны": "club", "клубна": "club", "клубно": "club", "клубну": "club", "клубняк": "club", "club": "club",
    # ADR-0153 S4. «лоу-фай»/«lo fi» словами врозь — :data:`STYLE_PATTERNS`. «чилл» — начало «чиллаут»/«чилловый»;
    # «чили» (страна, перец) — одно «л», не стиль.
    "лоуфай": "lofi", "лофай": "lofi", "лофи": "lofi", "lofi": "lofi", "чилл": "lofi", "chill": "lofi",
    # ADR-0153 S5. «рок»/«rock» — НЕ основы: «роковой», «рокки», «рокот», «rocket» — не стиль; «рок», «рок-н-ролл»,
    # «хард-рок» — :data:`STYLE_PATTERNS` (слово целиком). «барокко» начинается не с «рок».
    "гранж": "rock", "grunge": "rock", "хардрок": "rock", "рокнролл": "rock", "рокенролл": "rock",
    # ADR-0153 S6. «джаз», «джазовый», «джазмен», «jazz»; «свинг» — стиль и окно ``swing`` (приёма «свинг» словом
    # человека в грамматике нет: свинг-ratio выбирает план); «бибоп».
    "джаз": "jazz", "jazz": "jazz", "свинг": "jazz", "swing": "jazz", "бибоп": "jazz", "bebop": "jazz",
}
#: Стили, между которыми выбирает один темп, когда человек назвал только его: «130 BPM» — клуб, «174» — драм-н-бейс,
#: «85» — лоу-фай (``theme.style_at``, rob_box_project#3845). Порядок — предпочтение при равной близости.
TEMPO_STYLES: Tuple[str, ...] = ("club", "lofi", "synthwave", "rave", "dnb")
#: Слова фразы человека → окно стиля (``Style.genre_windows``, ADR-0153 S5): основа → окно. Окно применяется, только
#: если оно есть у стиля сета (``theme.match_window_text``); слов нет — окно выбирает план (``set_plan.pick_genre``).
WINDOW_WORDS: Mapping[str, str] = {"гранж": "grunge", "grunge": "grunge",
                                   # ADR-0153 S6: окна джаза; у стиля без этих окон слово окна не выбирает
                                   "свинг": "swing", "swing": "swing", "баллад": "ballad", "ballad": "ballad"}
#: Окно по умолчанию (первое окно стиля) — то, чем собраны поля ``Style``.
DEFAULT_GENRE = next(iter(STYLES[DEFAULT_STYLE].genre_windows))


def genre_style(style: Style, genre: str = DEFAULT_GENRE) -> Style:
    """Стиль сета в окне ``genre``: темп, пул бочек, виды секций (рисунок бочки), пул рисунков пэда — из окна.
    Единственная точка подстановки: ``arrange/*`` читают поля ``Style`` и о жанре не знают."""
    window = style.genre_windows[genre]
    return replace(style, bpm=window.bpm, kick_pool=window.kick_pool, looks=window.looks,
                   bass_figures=window.bass_figures, pad_figures=window.pad_figures,
                   role_level_db=style.role_level_db if window.role_level_db is None else window.role_level_db,
                   a9_model_low=style.a9_model_low if window.a9_model_low is None else window.a9_model_low)


#: Коридоры регистров стиля по умолчанию (умолчание хука ``arrange.hook``) и объединение ролей сайдчейна всех
#: стилей. Валидатор модели берёт регистры и сайдчейн из стиля трека (``Track.style``, ADR-0153 S1).
REGISTERS: Mapping[str, Tuple[int, int]] = STYLES[DEFAULT_STYLE].registers
DUCK_ROLES: Tuple[str, ...] = tuple(dict.fromkeys(r for st in STYLES.values() for r in st.duck_roles))

#: Все шаблоны форм всех стилей (валидатор ``model.validate``: ``HistoryKey.template`` — известная форма).
FORM_NAMES: frozenset = frozenset(name for st in STYLES.values() for name in st.forms)
#: Все жанровые окна всех стилей (валидатор: ``HistoryKey.genre`` — известное окно).
GENRE_NAMES: frozenset = frozenset(name for st in STYLES.values() for name in st.genre_windows)

__all__ += ["DEFAULT_GENRE", "DEFAULT_STYLE", "DUCK_ROLES", "FORM_NAMES", "GENRE_NAMES", "GenreWindow",
            "PAD_WIDEN", "REGISTERS", "STYLES", "STYLE_WORDS", "Style", "TEMPO_STYLES", "genre_style", "THEME_SECTION",
            "THEME_MAX_BARS", "THEME_REF_NOTES", "THEME_REF_MATCH_MIN", "CLASSIC_REF_MATCH_MIN",
            "CLASSIC_HISTORY_KIT", "KEY_NOTE_WORDS", "KEY_SIGN_WORDS", "KEY_MODE_STEMS", "KEY_TITLE_MODES",
            "CHOOSER_WEIGHTS", "PLAY_COUNT_WINDOW_SEC", "PLAY_HISTORY_LIMIT",
            "CHOOSER_CLEAR_GAP", "CHOOSER_DEADLINE_MS", "CHOOSER_LLM_DEADLINE_MS", "TITLE_EXACT", "TITLE_PARTIAL",
            "WORK_SCORE_CANDIDATES", "FORM_BARS_STEP", "TRACK_MAX_BARS",
            "SECTION_KINDS", "section_kind", "section_base", "PASS_MARK", "LIVE_MAX_BARS", "WINDOW_WORDS", "CHANGES", "TENSION_AVOID"]
__all__ += ["CHOOSER_DICE_TEMPERATURE", "KNOWN_VIEWS_FLOOR", "KNOWN_VIEWS_FULL", "PIECE_LONG_BEATS",
            "REQUEST_SLOTS_WAIT_MS", "REQUEST_SLOTS_CALL_MS", "REQUEST_SLOTS_DOUBT_TEXT"]


# ── Classic-форма «песня» (PR-11, ADR-0149 §3.3, §9): мелодия целиком по куплетам, аккомпанемент — harmonize ──

#: ``Form.kind``: клубная форма (32/48/64 такта, outro ≥ 8) и песня по куплетам (длина — от мелодии).
FORM_CLUB = "club"
FORM_SONG = "song"
#: Куплетов в песне: столько проходов мелодии, чтобы форма была около :data:`SONG_TARGET_BARS` тактов, но не
#: больше, чем строк в :data:`SONG_VERSES` (длинная тема — один куплет; ср. бюджет повторов v1
#: ``arranger._snap_plan_to_theme``).
SONG_TARGET_BARS = 32
#: Самая длинная песня, которую принимает модель (архив 02.10: 10448 тем, p99 — 22 такта, максимум — 158).
SONG_MAX_BARS = 256
_SONG_FULL = frozenset({"kick", "hats", "clap", "bass", "pad", "lead"})
#: Куплеты по их числу: (имя, энергия секции 0..10, роли). Первый куплет — тема поверх пэда и баса, потом
#: входят ударные, последний — полный состав (план состава v1 ``arranger.FORMS``, #2978).
SONG_VERSES: Mapping[int, Tuple[Tuple[str, int, frozenset], ...]] = {
    1: (("verse", 7, _SONG_FULL),),
    2: (("verse", 5, frozenset({"hats", "bass", "pad", "lead"})), ("chorus", 8, _SONG_FULL)),
    3: (("verse", 4, frozenset({"bass", "pad", "lead"})),
        ("verse2", 6, frozenset({"kick", "hats", "bass", "pad", "lead"})), ("chorus", 8, _SONG_FULL)),
}
#: Коридоры регистров песни. Мелодия звучит, как записана (регистр уже нормализовал ``rtttl_compose``, но архив
#: 02.10 даёт лид 36..106, p1–p99 56..92) — коридор лида = клавиатура фортепиано A0..C8. Бас — от
#: ``harmonize.BASS_MIDI_FLOOR`` (архив: 36..54), пэд — ``harmonize.PAD_REGISTER_LIMITS`` (архив: 48..82).
SONG_REGISTERS: Mapping[str, Tuple[int, int]] = {"bass": (36, 60), "pad": (36, 96), "lead": (21, 108)}
#: Аккомпанемент песни в тональности мелодии: доля длительности баса и пэда в ладу трека не ниже порога. Порог
#: ловит чужую тональность, а не заимствованные аккорды ``harmonize``: архив 02.10 — бас min 0.42 / p1 0.81,
#: пэд min 0.50 / p1 0.83.
SONG_KEY_FIT_MIN = 0.4
#: Тембры песни (только синты с замером громкости :data:`LANE_DB_AT_UNIT`); лид выбирается по сиду. Лид — ``pluck``:
#: потолок ``amp`` у него −45.0 дБ модели, у ``karp`` −48.4, у ``marimba`` −59.7 — на 9 дБ ниже даже клубного лида
#: (−50). Владелец 20.12 на песню Грига с ``marimba``: «маримбу не слышно, а она лид, играет где-то на заднем фоне»
#: (rob_box_project#3526). ``karp`` на слух не проверен — вернуть после прослушивания.
SONG_TIMBRES: Mapping[str, Tuple[str, ...]] = {"lead": ("pluck",), "bass": ("bass",), "pad": ("warmpad",)}
#: На сколько октав SynthDef сам опускает ноту: ``bass`` и ``jbass`` берут ``freq / 4``, ``wsawbass`` — ``freq / 2``
#: (``renardo_lib/SynthDefManagement/sclang_code/scsynth/bass.scd``, ``jbass.scd``). Песня играет ноты автора на их
#: высоте: рендер поднимает такой синт на столько же октав (``render.renardo._song_line`` и ``_tonal_line``, ``oct``).
#: Без подъёма бас (коридор песни :data:`SONG_REGISTERS`, клуба 36..52) звучал на две октавы ниже нот: ноты 38..47 —
#: 18–31 Гц, хлопки вместо тона (владелец 20.12: «пердящий звук»; спектр по нотам — NRT 16 кГц, rob_box_project#3526,
#: #6593). Песня — с 0.7.191, стили — с rob_box_project#6593: громкость (:data:`LAYER_MEASURED_DB`), полосы
#: (:data:`LAYER_BANDS`) и A9 сняты на высоте нот.
SYNTH_OCTAVE_DROP: Mapping[str, int] = {"bass": 2, "jbass": 2, "wsawbass": 1}
#: Подъём ступени, полутоны (``root=`` программы), синту, который опускает ноту не на целые октавы: ``subbass`` берёт
#: ``freq / 3`` (``subbass.scd``) — это −19.02 полутона, дуодецима вниз: звучала НЕ ТА ступень (B2 → E1, D2 → G0;
#: под аккордом си — ми). +7 оставляет ноту на октаву ниже записанной (−12.02, на 2 цента ниже) — ступень верная,
#: регистр саба прежний: доля низа 0.948 (замер 24.12) ≥ :data:`BASS_MIN_LOW`. Подъём до высоты нот (+19) дал бы
#: долю низа 0.669 — саб перестал бы быть сабом.
SYNTH_ROOT_LIFT: Mapping[str, int] = {"subbass": 7}


def synth_lift_semitones(synth: str) -> int:
    """На сколько полутонов рендер поднимает ноту синта (:data:`SYNTH_OCTAVE_DROP` и :data:`SYNTH_ROOT_LIFT`)."""
    return 12 * SYNTH_OCTAVE_DROP.get(synth, 0) + SYNTH_ROOT_LIFT.get(synth, 0)


#: Тональные партии песни, которую владелец слушал 20.12 без замечаний (#3526): (синт, уровень, замер синта в
#: :data:`LAYER_MEASURED_DB` того дня). RMS партий — бас −31.7, лид −35.9, пэд −42.3 dBFS; при басе −42 и лиде
#: ``marimba`` (−49.0 dBFS) — «маримбу не слышно». Замер баса −24.4 — на опущенной на две октавы высоте, звучал он уже
#: на высоте нот (0.7.191). ``amp`` этих партий — опора песни: при перемере синта уровень сдвигается на ту же разницу, а
#: ``amp`` и звук остаются прежними (rob_box_project#6593, #6884). Числа уровней руками не правятся.
SONG_HEARD: Mapping[str, Tuple[str, float, float]] = {
    "bass": ("bass", -38.0, -24.4), "lead": ("pluck", -44.0, -53.4), "pad": ("warmpad", -44.0, -43.1)}
#: Уровни песни поверх стиля песни (клуба): тема впереди (у потолка ``pluck``), бас под ней — :data:`SONG_HEARD` в
#: нынешней шкале замера: бас −34.47, лид −45.28, пэд −42.64.
SONG_ROLE_LEVEL_DB: Mapping[str, float] = {
    role: round(level + LAYER_MEASURED_DB[role][1][synth] - measured, 2)
    for role, (synth, level, measured) in SONG_HEARD.items()
}
#: Символ рисунка ударных ``harmonize`` (16 шагов на такт) → роль v2: ``X`` — бочка, ``o`` (малый) — клэп
#: (у малого нет замера громкости), ``-`` — хэты.
SONG_DRUM_SYMBOLS: Mapping[str, str] = {"X": "kick", "o": "clap", "-": "hats"}
#: Песня из материала партитуры (ADR-0154 PR-7B, «сыграй <произведение>»): куплеты — секции материала, без меток —
#: фразы подряд, пока куплет не наберёт столько тактов; аккомпанемент — аккорды автора арпеджио (фактура ``arp``,
#: порядок голосов ``Style.arp_order``) и басовый голос автора; рисунок ударных (символы :data:`SONG_DRUM_SYMBOLS`)
#: и темп материала без метки — отсюда.
SONG_SCORE_VERSE_BARS = 8
#: Средние куплеты длинной пьесы идут волной — номера строк ``SONG_VERSES[3]``: ударные входят, полный состав, снова
#: без клэпа, тема одна с пэдом и басом — и сначала. Раньше все они шли одним составом: у пьес длиннее четырёх куплетов
#: он держался две минуты подряд, теперь — полминуты (медиана по 90 пьесам). Ступень — не меньше
#: :data:`SONG_WAVE_BEATS` долей: куплет на 3/8 — всего двенадцать.
SONG_WAVE: Tuple[int, ...] = (1, 2, 1, 0)
SONG_WAVE_BEATS = 24
SONG_SCORE_DRUMS = "X...o...X...o..."
SONG_SCORE_HATS = "-.-.-.-.-.-.-.-."
SONG_SCORE_BPM = 100
#: Темп пьесы без метронома, четвертей в минуту: медиана темпа партитур каталога в этом размере (PDMX, 139 549 строк,
#: 26.12.2026; размеры от тысячи партитур). Нет в таблице — :data:`SONG_SCORE_BPM`: такова медиана 4/4, 3/4 и 2/4.
SONG_METER_BPM: Mapping[Tuple[int, int], int] = {(2, 2): 120, (4, 2): 130, (3, 2): 176, (6, 4): 210, (3, 8): 82,
                                                 (6, 8): 120, (9, 8): 120, (12, 8): 113}
#: Удар аккорда в «ум-па-па» (такт не на 4/4, ``arrange.song_meter.accompany``) — доля единицы такта: оба «па» слышны
#: порознь, спад ``warmpad`` их связывает. Близко к удару ``harmonize`` (0.4 доли), который владелец слушал.
SONG_STAB_SHARE = 0.5
#: Коридор арпеджио пэда песни из материала: внутри ``SONG_REGISTERS["pad"]``, под мелодией (архив: лид p1 56).
SONG_SCORE_PAD: Tuple[int, int] = (55, 76)

__all__ += [
    "FORM_CLUB", "FORM_SONG", "SONG_DRUM_SYMBOLS", "SONG_KEY_FIT_MIN", "SONG_MAX_BARS", "SONG_REGISTERS",
    "SONG_METER_BPM", "SONG_SCORE_BPM", "SONG_SCORE_DRUMS", "SONG_SCORE_PAD", "SONG_SCORE_HATS", "SONG_SCORE_VERSE_BARS",
    "SONG_STAB_SHARE", "SONG_TARGET_BARS",
    "SONG_WAVE", "SONG_WAVE_BEATS",
    "SONG_HEARD", "SONG_ROLE_LEVEL_DB", "SONG_TIMBRES", "SONG_VERSES", "SYNTH_OCTAVE_DROP",
    "SYNTH_ROOT_LIFT", "synth_lift_semitones",
]


# ── Реестр произведений (ADR-0155 K-2): ручные таблицы знания; логика — ``rob_box_music.works`` ───────────────
#: «Исполнитель» архива, который на деле категория (``artist`` = «Films And Tv», «Computer Games»): значение —
#: тип произведения (``Work.work_type``) или ``""`` — категория без типа («Unknown», «Various»); артиста у такой
#: записи нет. Для «Films And Tv»/«Theme» тип берётся из тегов записи (:data:`TAG_WORK_TYPE`).
CATEGORY_ARTISTS: Mapping[str, str] = {
    "": "", "unknown": "", "various": "", "various artists": "", "in development": "", "wavi": "",
    "films and tv": "", "film theme": "film_theme", "theme": "", "tv": "tv_theme", "movie": "film_theme",
    "movies": "film_theme", "soundtrack": "film_theme", "bollywood": "film_theme", "computer games": "game_theme",
    "game": "game_theme", "games": "game_theme", "anthem": "anthem", "national anthem": "anthem",
    "christmas": "christmas", "classical": "classical", "traditional": "folk",
}
#: Тег каталога RTTTL → тип произведения (когда категория-«исполнитель» типа не даёт).
TAG_WORK_TYPE: Mapping[str, str] = {
    "tv": "tv_theme", "movie": "film_theme", "game": "game_theme", "anthem": "anthem", "christmas": "christmas",
    "classical": "classical", "folk": "folk",
}
#: Название записи без названия: слово «Theme»/«Unknown» — настоящее название стоит в ``artist``.
EMPTY_TITLES: Tuple[str, ...] = ("", "theme", "unknown", "untitled")
#: Стоп-список (ADR-0155 В1, «лёгкий (б)»): композиторы и студии с живыми правами. Всё, что едет из PDMX в git и
#: на публичный показ, с таким именем в ``composer``/``artist`` не берётся; PDMX остаётся только на роботе/katana.
#: Строки — подстроки нормализованного имени (``works.norm``: буквы и цифры без пробелов). Растёт по факту.
LICENSE_STOP_LIST: Tuple[str, ...] = ("zimmer", "kondo", "uematsu", "nintendo", "disney", "johnwilliams")

#: Жанр партитуры PDMX → стиль хора (``arrange.choir_parts.STYLES``); у партитуры их несколько — берётся первый
#: отсюда, других жанров стиль — ``band``.
CHOIR_GENRES: Mapping[str, str] = {
    "rock": "guitars", "metal": "guitars", "punk": "guitars", "grunge": "guitars",
    "classical": "hall", "religiousmusic": "hall", "newage": "hall",
}

__all__ += ["CATEGORY_ARTISTS", "CHOIR_GENRES", "EMPTY_TITLES", "LICENSE_STOP_LIST", "TAG_WORK_TYPE"]

# ── Произносимое название пьесы (#3577): что робот говорит о партитуре — ``rob_box_music.spoken_title`` ──────
#: Композитор по-русски: слово имени в поле «композитор» (или в названии партитуры) латиницей → как его говорят.
#: Прогон 12.10: «…, Wolfgang Amadeus Mozart Franz Xaver SuÌßmayr.» вместо «Моцарт». Растёт по факту.
COMPOSER_RU: Mapping[str, str] = {
    "bach": "Бах", "mozart": "Моцарт", "beethoven": "Бетховен", "tchaikovsky": "Чайковский",
    "tschaikowsky": "Чайковский", "chaikovsky": "Чайковский", "chopin": "Шопен", "vivaldi": "Вивальди",
    "grieg": "Григ", "schubert": "Шуберт", "handel": "Гендель", "haendel": "Гендель", "händel": "Гендель",
    "haydn": "Гайдн", "brahms": "Брамс", "debussy": "Дебюсси", "rachmaninoff": "Рахманинов",
    "rachmaninov": "Рахманинов", "wagner": "Вагнер", "verdi": "Верди", "rossini": "Россини", "bizet": "Бизе",
    "dvorak": "Дворжак", "dvořák": "Дворжак", "liszt": "Лист", "mendelssohn": "Мендельсон", "paganini": "Паганини",
    "pachelbel": "Пахельбель", "satie": "Сати", "mussorgsky": "Мусоргский", "prokofiev": "Прокофьев",
    "shostakovich": "Шостакович", "glinka": "Глинка", "borodin": "Бородин", "ravel": "Равель", "elgar": "Элгар",
    "offenbach": "Оффенбах", "purcell": "Пёрселл", "schumann": "Шуман", "puccini": "Пуччини", "strauss": "Штраус",
    "rimsky": "Римский-Корсаков", "khachaturian": "Хачатурян", "albeniz": "Альбенис", "boccherini": "Боккерини",
    "gounod": "Гуно", "massenet": "Массне", "telemann": "Телеман", "scarlatti": "Скарлатти", "joplin": "Джоплин",
}
#: Те же имена, но только для речи робота: поиск и хук берут :data:`COMPOSER_RU`, эти слова им не нужны. «dvoák» —
#: потерянная буква в самих данных.
AUTHOR_RU: Mapping[str, str] = {
    "dvoák": "Дворжак", "dvorák": "Дворжак", "tschaikowski": "Чайковский", "czajkowski": "Чайковский",
    "tchaikowsky": "Чайковский", "tchaikovski": "Чайковский", "rachmaninow": "Рахманинов", "moussorgsky": "Мусоргский",
    "korsakov": "Римский-Корсаков", "korsakow": "Римский-Корсаков", "korsakoff": "Римский-Корсаков",
    "janacek": "Яначек", "janáček": "Яначек", "saens": "Сен-Санс", "saëns": "Сен-Санс", "faure": "Форе",
    "fauré": "Форе", "holst": "Холст", "monteverdi": "Монтеверди", "palestrina": "Палестрина", "corelli": "Корелли",
    "albinoni": "Альбинони", "couperin": "Куперен", "rameau": "Рамо", "mahler": "Малер", "bartok": "Барток",
    "bartók": "Барток", "sibelius": "Сибелиус", "gershwin": "Гершвин", "piazzolla": "Пьяццолла", "einaudi": "Эйнауди",
    "hisaishi": "Хисаиси", "morricone": "Морриконе", "czerny": "Черни", "buxtehude": "Букстехуде",
    "praetorius": "Преториус", "byrd": "Бёрд", "tallis": "Таллис", "dowland": "Дауленд", "sweelinck": "Свелинк",
    "tarrega": "Таррега", "tárrega": "Таррега", "schutz": "Шютц", "schütz": "Шютц", "scriabin": "Скрябин",
    "stravinsky": "Стравинский", "berlioz": "Берлиоз", "bruckner": "Брукнер", "franck": "Франк", "blanter": "Блантер",
    "alexandrov": "Александров", "aleksandrov": "Александров", "leontovych": "Леонтович", "leontovich": "Леонтович",
    "sedoi": "Соловьёв-Седой", "sedoy": "Соловьёв-Седой",
}
#: Имена известных композиторов: «Johann Sebastian Bach» в названии — подпись, а не часть пьесы.
COMPOSER_FIRST_NAMES: frozenset = frozenset({
    "johann", "sebastian", "wolfgang", "amadeus", "ludwig", "franz", "frederic", "frédéric", "fryderyk", "pyotr",
    "peter", "pjotr", "piotr", "petr", "ilyich", "iljitsch", "ilich", "sergei", "sergey", "claude", "achille", "erik",
    "edvard", "antonio", "george", "georg", "georges", "friedrich", "frideric", "frederick", "joseph", "josef",
    "johannes", "robert", "felix", "bartholdy", "antonin", "antonín", "modest", "niccolo", "niccolò", "richard",
    "giuseppe", "gioachino", "gioacchino", "camille", "gabriel", "maurice", "edward", "henry", "scott", "isaac",
    "domenico", "alessandro", "philipp", "philip", "emanuel", "carl", "jacques", "nikolai", "nikolay", "alexander",
    "aram", "luigi", "charles", "jules", "giacomo", "jean", "françois", "francois", "dmitri", "mikhail", "jr", "sr",
    "johan", "césar", "cesar", "heinrich", "matvei", "matvey", "mykola", "vasily",
})
#: Частицы имён и «и» между ними: сами по себе не имя.
NAME_PARTICLES: frozenset = frozenset({
    "van", "von", "de", "der", "del", "di", "da", "und", "al",
})
#: Подписи перед именем автора: «Words and Music by …», «Autor: …», «Música: …».
AUTHOR_LABELS: frozenset = frozenset({
    "artist", "attr", "attributed", "author", "autor", "beste", "by", "comp", "composed", "composer", "composers",
    "compositeur", "composition", "compositor", "created", "interpret", "komponist", "komposition", "letra", "lied",
    "lyric", "lyrics", "melodia", "melodie", "melody", "music", "musica", "musik", "musique", "muziek", "muzyka",
    "música", "org", "orginal", "orig", "original", "originally", "originaly", "paroles", "singer", "song", "songs",
    "text", "tune", "urheber", "words", "written", "автор", "композитор", "муз", "музыка", "соч",
})
#: Поле автора партитуры, где автора нет: строка начинается с этих основ («Trad. Irish», «Anonymous»,
#: «Unattributedmoderate»),
NOT_AUTHOR_STEMS: tuple = (
    "anon", "anón", "anôn", "desconocid", "folclor", "folklor", "inconnu", "kansan", "miscel", "popula", "trad",
    "unattri", "unbekannt", "unkn", "unkown", "untitled", "vario", "volksl", "volksw", "народн", "неизвест",
)
#: с этих слов («Misc tunes» — 43 % каталога, «Collected by …»),
NOT_AUTHOR_STARTS: frozenset = frozenset({
    "misc", "after", "psalm", "from", "taken", "file", "me", "skidi", "teton", "satz", "based", "this", "tr",
    "longways", "vor",
})
#: эти слова выдают источник, а не человека («Hand of James Lishman», «Church Hymnal»),
NOT_AUTHOR_WORDS: frozenset = frozenset({
    "century", "collection", "composer", "copyright", "datum", "erstbeleg", "folk", "folkemelodi", "folkesang",
    "folketone", "folksong", "folkvisa", "hand", "harmonisatie", "hymnal", "jahrhundert", "known", "lidová", "ludowa",
    "ludowe", "manuscript", "népdal", "partition", "published", "siècle", "version", "musescore", "tome", "ľudová",
    "folio", "soundtrack", "available",
})
#: только из этих слов и подписей (:data:`AUTHOR_LABELS`, :data:`SPOKEN_SMALL_WORDS`) строка состоит («Old Scotch Air»,
#: «English Folk Song»),
NOT_AUTHOR_GENERIC: frozenset = frozenset({
    "old", "scotch", "scots", "scottish", "irish", "english", "american", "french", "german", "welsh", "russian",
    "italian", "spanish", "swedish", "air", "carol", "hymn", "spiritual", "dance", "country", "ancient", "gaelic",
    "authors", "myself", "you", "none", "test", "name", "title", "march", "reel", "jig", "hornpipe", "waltz",
    "strathspey", "band", "guitar", "violin", "solo", "strings", "score", "n",
})
#: или это строка целиком. Категории каталога RTTTL (:data:`CATEGORY_ARTISTS`) — тоже не люди.
NOT_AUTHORS: frozenset = frozenset(CATEGORY_ARTISTS) | frozenset({
    "musicals", "ring", "christmas carols", "nokia", "other", "di", "k", "do", "tv theme", "christmas tunes",
})
#: Слова, по которым круглые скобки названия партитуры — служебная ремарка, а не часть имени пьесы: «(real audio)»,
#: «(Piano solo)», «(from Toccata Adagio and Fugue…)», «(SATB with piano)», «(easy)».
SPOKEN_TITLE_JUNK: frozenset = frozenset({
    "audio", "arrangement", "version", "score", "easy", "simple", "transcription", "from", "for", "with", "solo",
    "satb", "piano", "violin", "flute", "guitar", "cello", "clarinet", "duet", "trio", "quartet", "ensemble",
    "fragment", "part", "midi", "full", "lyrics", "text", "hz", "wip", "setting", "sic", "tune", "arrg", "harm",
    "unfinished", "incomplete", "incompleted", "image", "voices", "hands", "singers", "updated", "fixed", "draft",
    "progress", "parte", "band", "brass", "alto", "clef", "octave", "ver", "description", "demo", "live", "cover",
    "chords", "key", "edition", "edited", "ssa", "ttbb", "traditional", "trad", "anonymous", "snippet", "way",
    "played", "performed", "unplugged", "arr", "arranged", "acapella",
})
#: Служебные слова: на них название не кончается, а после них имя — часть названия («Theme of Paganini»).
SPOKEN_SMALL_WORDS: frozenset = frozenset({
    "of", "the", "and", "a", "an", "in", "on", "at", "to", "for", "from", "by", "with", "or", "like", "de", "la", "le",
    "les", "du", "des", "und", "der", "die", "das", "von", "im", "am", "et", "di", "da", "del", "y", "el", "en", "los",
    "&", "as",
})
#: За именем автора в начале названия эти слова значат, что имя не подпись: «Bach and Rock».
SPOKEN_TIE_WORDS: frozenset = frozenset({
    "&", "after", "and", "for", "in", "of", "virus", "with", "x", "e", "y", "et", "und",
})
#: Хвост названия — состав и вид нот: «… for trumpet quartet», «… Easy Piano». Множественное на «s» узнаёт код.
SPOKEN_TAIL_WORDS: frozenset = frozenset({
    "piano", "keyboard", "organ", "harpsichord", "violin", "viola", "cello", "violoncello", "bass", "contrabass",
    "doublebass", "guitar", "ukulele", "banjo", "mandolin", "harp", "flute", "piccolo", "recorder", "ocarina",
    "clarinet", "oboe", "bassoon", "sax", "saxophone", "trumpet", "trombone", "euphonium", "tuba", "horn", "marimba",
    "vibraphone", "glockenspiel", "percussion", "drum", "timpani", "accordion", "bagpipe", "kalimba", "string",
    "brass", "woodwind", "wind", "orchestra", "band", "ensemble", "choir", "chorus", "voice", "vocal", "satb", "ssaa",
    "ttbb", "ssa", "sab", "ssattb", "soprano", "alto", "tenor", "baritone", "solo", "duet", "duo", "trio", "quartet",
    "quintet", "sextet", "septet", "octet", "cover", "arrangement", "version", "score", "sheet", "music", "lead",
    "leadsheet", "chords", "tab", "fingering", "transcription", "tutorial", "easy", "simple", "simplified", "beginner",
    "intermediate", "advanced", "hard", "lyrics", "instrumental", "karaoke", "acoustic", "live", "accompaniment",
    "parts", "full", "midi", "melody", "notes", "concert", "arranged", "transcribed", "adapted", "tablature",
    "acapella", "arr", "unplugged",
})
#: Слова, которые хвост и в одиночку: «Let it Snow Leadsheet». Остальные режутся вдвоём или после «for», «with»: «Take
#: It Easy», «The Magic Flute» целы.
SPOKEN_TAIL_STRONG: frozenset = frozenset({
    "arrangement", "leadsheet", "satb", "ssaa", "ttbb", "ssa", "sab", "ssattb", "tutorial", "transcription", "tab",
    "tabs", "chords", "midi", "score", "version", "lyrics", "arranged", "transcribed", "adapted", "acapella",
})
#: Связки хвоста.
SPOKEN_TAIL_LINKS: frozenset = frozenset({
    "for", "with", "and", "&", "+", "w",
})
#: Слова внутри хвоста, которые сами его не начинают: «for 1st violin».
SPOKEN_TAIL_SKIP: frozenset = frozenset({
    "short", "jazz", "1st", "2nd", "3rd", "only", "a",
})
#: Название только из этих слов, форм (:data:`SPOKEN_FORMS`) и служебных слов без состава пусто: «Adagio for Strings»,
#: «Six Duets for Two Flutes» остаются целиком.
SPOKEN_GENERIC: frozenset = frozenset({
    "my", "adagio", "allegro", "allegretto", "andante", "andantino", "largo", "larghetto", "lento", "presto", "vivace",
    "moderato", "grave", "gigue", "courante", "allemande", "aria", "air", "song", "songs", "dance", "march", "theme",
    "piece", "pieces", "scales", "intro", "canon", "mass", "first", "second", "third", "fourth", "fifth", "one", "two",
    "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twelve", "romance", "pavane", "polka", "hymn",
    "sinfonia", "tune",
})
#: Классическая форма рядом с именем композитора — это его пьеса: «Chopin Nocturne No. 2»; «Beethoven Virus» — нет.
SPOKEN_FORMS: frozenset = frozenset({
    "ballade", "bourree", "cantata", "capriccio", "caprice", "caprices", "chorale", "concerto", "etude", "etudes",
    "exercise", "exercises", "fantasia", "fantasy", "fugue", "gavotte", "impromptu", "intermezzo", "invention",
    "major", "mazurka", "menuet", "minor", "minuet", "movement", "mvt", "no", "nocturne", "octet", "op", "opus",
    "overture", "partita", "passacaglia", "polonaise", "prelude", "preludes", "quartet", "quintet", "requiem",
    "rhapsody", "rondo", "sarabande", "scherzo", "serenade", "sextet", "sonata", "sonatina", "studies", "study",
    "suite", "symphony", "toccata", "trio", "variations", "waltz", "étude",
})
#: Часть названия, которая не название.
SPOKEN_NOT_TITLES: frozenset = frozenset({
    "sample tune", "traditional music", "sheet music", "untitled", "untitled score", "new score",
})
#: Длина произносимого названия (символов): длиннее — TTS читает каталожную карточку, а не имя пьесы.
SPOKEN_TITLE_MAX = 60
#: Длина произносимого автора (символов).
SPOKEN_AUTHOR_MAX = 40
#: Название, от которого после чистки ничего не осталось.
SPOKEN_UNTITLED = "Без названия"

__all__ += [
    "AUTHOR_LABELS", "AUTHOR_RU", "COMPOSER_FIRST_NAMES", "COMPOSER_RU", "NAME_PARTICLES", "NOT_AUTHORS",
    "NOT_AUTHOR_GENERIC", "NOT_AUTHOR_STARTS", "NOT_AUTHOR_STEMS", "NOT_AUTHOR_WORDS", "SPOKEN_AUTHOR_MAX",
    "SPOKEN_FORMS", "SPOKEN_GENERIC", "SPOKEN_NOT_TITLES", "SPOKEN_SMALL_WORDS", "SPOKEN_TAIL_LINKS",
    "SPOKEN_TAIL_SKIP", "SPOKEN_TAIL_STRONG", "SPOKEN_TAIL_WORDS", "SPOKEN_TIE_WORDS", "SPOKEN_TITLE_JUNK",
    "SPOKEN_TITLE_MAX", "SPOKEN_UNTITLED",
]


# ── Инструменты заказа (ADR-0157 §2.4, §3.4): «сыграй Баха на балалайке» ─────────────────────────────────────────
@dataclass(frozen=True)
class Instrument:
    """Инструмент из реплики человека → тембр лида.

    ``stems`` — основы слова (падеж — окончание :data:`INSTRUMENT_ENDINGS`), в том числе ошибки STT («трамбон»,
    «кселофон»); остальные опечатки — расстояние ≤ 1 к форме (``rob_box_music.instruments``). ``synth`` — синт лида из
    ``SYNTH_PALETTE["lead"]`` или ``None``: пака/синта нет, играет первый сосед той же ``family`` с синтом, фразу об
    этом строит код. ``octave_shift`` — сдвиг лида песни в полутонах (только если остаётся в коридоре регистра).
    ``articulation`` — характер звукоизвлечения, данные для фразировки ADR-0157 PR-6 (рендер пока не читает).
    ``genitive``/``prepositional`` — «для балалайки», «на балалайке» во фразе кода.
    """

    stems: Tuple[str, ...]
    family: str
    synth: Optional[str]
    octave_shift: int
    articulation: str
    genitive: str
    prepositional: str


#: Первый состав — ADR-0157 §3.4; синты — только из ``SYNTH_PALETTE["lead"]`` (тест держит). Порядок внутри семьи —
#: порядок соседей во фразе «могу сыграть на …». Замера NRT «инструмент ↔ синт» на katana ещё нет (ADR-0157 §3.4).
INSTRUMENTS: Mapping[str, Instrument] = {
    "guitar": Instrument(("гитар",), "pluck", "pluck", 0, "pluck", "гитары", "гитаре"),
    "harp": Instrument(("арф",), "pluck", "karp", 0, "pluck", "арфы", "арфе"),
    # rob_box_project#7152: народные инструменты — свои синты робота (``docker/sound/voice_assistant/custom_synthdefs``);
    # до 0.7.331 балалайка играла гитарой, баян — пианино, а «на гуслях» робот не знал.
    "balalaika": Instrument(("балалайк",), "pluck", "balalaika", 0, "pluck", "балалайки", "балалайке"),
    "gusli": Instrument(("гусл",), "pluck", "gusli", 0, "pluck", "гуслей", "гуслях"),
    "trombone": Instrument(("тромбон", "трамбон"), "brass", "brass", -12, "legato", "тромбона", "тромбоне"),
    "xylophone": Instrument(("ксилофон", "кселофон"), "mallet", "marimba", 12, "staccato", "ксилофона", "ксилофоне"),
    "piano": Instrument(("пианино", "роял", "фортепиано", "фортепьяно"), "keys", "rhpiano", 0, "legato",
                        "пианино", "пианино"),
    "organ": Instrument(("орган",), "keys", None, 0, "legato", "органа", "органе"),
    "flute": Instrument(("флейт",), "wind", None, 0, "legato", "флейты", "флейте"),
    # #3592: синты лида с бесспорным русским именем — без строки «ситар» читался как «гитар» (одна правка).
    "sitar": Instrument(("ситар",), "pluck", "sitar", 0, "pluck", "ситара", "ситаре"),
    "marimba": Instrument(("маримб",), "mallet", "marimba", 0, "staccato", "маримбы", "маримбе"),
    "kalimba": Instrument(("калимб",), "mallet", "kalimba", 0, "pluck", "калимбы", "калимбе"),
    # «Сыграй на баяне голубой вагон». Основы «гармон» здесь нет: в одной правке от «гармони» — «гармония» и «гормоны»,
    # а «Одинокая гармонь» и «Играй, гармонь» — названия песен, из которых слово инструмента выпало бы.
    "accordion": Instrument(("баян", "аккордеон", "гармошк"), "keys", "bayan", 0, "legato", "баяна", "баяне"),
}
#: Основы известных инструментов БЕЗ тембра в палитре (#3592): точное слово «скрипка» — не опечатка соседа, а
#: инструмент, которого у робота нет; код не подменяет его чужим по расстоянию правки. Не пересекается с INSTRUMENTS.
UNSUPPORTED_INSTRUMENT_STEMS: Tuple[str, ...] = (
    "банджо", "укулеле", "мандолин", "лютн", "домр", "скрипк", "виолончел", "контрабас", "саксофон",
    "кларнет", "гобо", "фагот", "труб", "волынк", "бубн", "барабан",
)
#: Основы обычных слов в одной правке от «ситара»: «песня о старой дороге» и «сигара» — не опечатка инструмента.
INSTRUMENT_LOOKALIKE_STEMS: Tuple[str, ...] = ("стар", "сигар")
#: Падежные окончания основ :data:`INSTRUMENTS` (закрытый список: «организуй» — не «орган»).
INSTRUMENT_ENDINGS: Tuple[str, ...] = ("", "а", "я", "у", "ю", "е", "ы", "и", "ь", "ой", "ей", "ом", "ем", "ою", "ью",
                                       "ов", "ам", "ами", "ах", "ям", "ями", "ях")
#: Насколько лид заказанного инструмента громче обычной темы, дБ (rob_box_project#7152): просили «на балалайке» — она
#: впереди. Тема песни стоит на потолке ``pluck`` (:data:`SONG_HEARD`), и балалайка там вровень с подкладкой в полосе
#: 300–5000 Гц («Калинка», NRT 27.12), а с прибавкой — впереди на 6 дБ. Синт на своём потолке громче не станет.
ASKED_LEAD_BOOST_DB = 6.0
#: Слова-вставки «на инструменте трамбон».
INSTRUMENT_NOUNS: Tuple[str, ...] = ("инструмент", "инструменте", "инструментах")

__all__ += ["ASKED_LEAD_BOOST_DB", "INSTRUMENTS", "INSTRUMENT_ENDINGS", "INSTRUMENT_LOOKALIKE_STEMS",
            "INSTRUMENT_NOUNS", "Instrument", "UNSUPPORTED_INSTRUMENT_STEMS"]

#: Кавер пьесы по названию (ADR-0158 §2.9, решение Шифу В7): инструмент заказа → EN-теги Suno. Пак не нужен —
#: «валькирии на ситаре» играет Suno поверх нашего рендера мелодии; ключи — только из :data:`INSTRUMENTS` (тест
#: держит). Стиль заказа («роком», «оркестром») — теги ``GEN_STYLES``; ни инструмента, ни стиля —
#: ``COVER_DEFAULT_STYLE``
#: (проба 13.10: оркестр, «звучит шикарно»). На слух проверен только оркестр; остальные теги — предложение.
COVER_STYLES: Mapping[str, str] = {
    "guitar": "acoustic guitar ensemble, fingerpicked and strummed guitars",
    "harp": "concert harp, orchestral harp arpeggios",
    "balalaika": "russian balalaika folk ensemble, domra, bayan",
    "gusli": "russian gusli, plucked psaltery, ringing strings, old russian folk",
    "trombone": "brass band, solo trombone, tuba, horns",
    "xylophone": "xylophone and mallet percussion ensemble, glockenspiel",
    "piano": "solo grand piano, expressive concert pianist",
    "organ": "cathedral pipe organ, church reverb",
    "flute": "solo concert flute, woodwind ensemble, strings",
    "sitar": "indian sitar, tabla, tanpura drone, raga flavour",
    "marimba": "marimba ensemble, mallet percussion",
    "kalimba": "kalimba, thumb piano, soft hand percussion",
    "accordion": "russian bayan, button accordion, folk dance ensemble",
}
COVER_DEFAULT_STYLE = "orchestral"
#: Чего в кавере не надо (проба 13.10): рингтон и голос — всегда; электроника — когда стиль заказа не электронный.
COVER_NEGATIVE_TAGS = "ringtone, vocals"
COVER_ACOUSTIC_NEGATIVE_TAGS = "electronic, chiptune, synth"
#: Стили заказа, при которых кавер — электроника (теги ``COVER_ACOUSTIC_NEGATIVE_TAGS`` не ставятся).
COVER_ELECTRONIC_STYLES: Tuple[str, ...] = ("club", "rave", "synthwave", "chiptune", "breaks", "dnb", "lofi")
#: Насколько Suno держится за наш рендер (проба 13.10: 0.65 — мелодия узнаётся, «обыграл»); модель — как у пробы.
COVER_AUDIO_WEIGHT = 0.65
COVER_MODEL = "V6"
#: Длина ответа Suno на кавер, секунд (проба: 20.8 с исходника → 2 × 89 с).
COVER_DURATION_S = 90
#: Наш рендер мелодии для кавера: не короче (мотив повторяется) и не длиннее, секунд; частота файла.
COVER_SOURCE_MIN_S, COVER_SOURCE_MAX_S, COVER_SOURCE_RATE_HZ = 20.0, 40.0, 22050
#: Ожидание кавера во фразе моста (проба 13.10 ≈ 43 с + загрузка/скачивание).
COVER_WAIT_S = 50.0
#: Признак ``live`` кандидата пути — кавер (генерация или кэш того же произведения): основной путь пьесы по названию
#: (В7) выигрывает у нашего синтеза при деньгах с разрывом ≥ ``CHOOSER_CLEAR_GAP`` (кодом, без модели).
COVER_LIVE_WEIGHT = 4.0
#: Сколько партитур произведения темы сета собирать в мелодии кавера (В14, #4012): ВСЕ материалы темы (≤ ``THEME_HOOKS``
#: поиска) ранжируются по годности мотива эталона RTTTL (``classic.rank_scores``), песня ``score_song`` (порог
#: ``CLASSIC_REF_MATCH_MIN``) собирается из лучших, пока не сложится столько; задачи сета берут мелодии по кругу —
#: разные аранжировки одного произведения. Лимит режет уже ранжированное, отброшенное — в строке ``[cover] тема``.
#: Сборка — на пути запуска сета, поэтому немного. Живой сет 24.10 (Stranger Things): годность партитур
#: 0.96/1.00/1.00/0.96/1.00, прежний срез первых трёх по поиску до ранжирования брал барабанную партию 0.96.
SET_COVER_MATERIALS = 3
#: Сколько произведений темы сета кавером (В16, 14.10): хуки темы по мелодии в произведения (``hook.tune_groups``),
#: главная тема первой; у каждого — свой эталон и своя мелодия кавера (партитура с его мотивом или сам RTTTL).
SET_COVER_PIECES = 4
#: Две RTTTL — одно произведение (``hook.same_tune``): контур начала одной (``THEME_REF_NOTES`` нот) во всей мелодии
#: другой не хуже этого. Замер 14.10 на RTTTL робота: версии главной темы Star Wars (starwars_6/7/8/9) и Имперского
#: марша (starwars_3/4/5, _imp, _imp_2) между собой 1.00, разные пьесы (Cantina, Final, марш, тема) — 0.29–0.58.
PIECE_SAME_TUNE_MIN = 0.8


@dataclass(frozen=True)
class CoverTry:
    """Попытка кавера после отказа Suno (В17): ``source`` — номер мелодии произведения (0 — основная: партитура с
    мотивом эталона, иначе первый хук; дальше — другие хуки той же пьесы; по кругу), ``semitones``/``tempo`` —
    рендер исходника (полутоны, множитель темпа), ``audio_weight`` — насколько Suno держится за исходник."""

    source: int
    semitones: int = 0
    tempo: float = 1.0
    audio_weight: float = COVER_AUDIO_WEIGHT


#: Попытки кавера трека сета по порядку (#3648, Шифу 14.10 «то что откинуло Suno — надо пробовать ещё раз что-то
#: другое»): отказ детектора каталога («This audio matches an existing recording», задача 14acb8fa… — 0 кредитов,
#: 15 с) — следующая строка; кончились — произведение выходит из сета. Каждая строка после первой меняет и рендер:
#: у пьесы с одной мелодией исходник всё равно другой (иной sha). Подбор полутонов/темпа/веса — предложение, не замер.
COVER_TRIES: Tuple[CoverTry, ...] = (CoverTry(0), CoverTry(1, semitones=-2), CoverTry(2, 3, 0.9, 0.5))

__all__ += ["COVER_ACOUSTIC_NEGATIVE_TAGS", "COVER_AUDIO_WEIGHT", "COVER_DEFAULT_STYLE", "COVER_TRIES", "CoverTry",
            "COVER_DURATION_S", "COVER_ELECTRONIC_STYLES", "COVER_LIVE_WEIGHT", "COVER_MODEL", "COVER_NEGATIVE_TAGS",
            "COVER_SOURCE_MAX_S", "COVER_SOURCE_MIN_S", "COVER_SOURCE_RATE_HZ", "COVER_STYLES", "COVER_WAIT_S",
            "PIECE_SAME_TUNE_MIN", "SET_COVER_MATERIALS", "SET_COVER_PIECES"]


# ── Вселенные и настроение темы сета (#3581, ADR-0157 §2.1): «ты диджей Анакин… веселье на звезде смерти» ─────────
@dataclass(frozen=True)
class Universe:
    """Вселенная темы сета: персонажи, места и предметы одного мира — одна тема.

    ``theme`` — тема сета словами человека; это фраза семени ``data/theme_link_seeds.json`` (поиск архива находит её
    мелодии, тест держит). ``aliases`` — алиасы: основы слов подряд (падеж — окончание :data:`UNIVERSE_ENDINGS`,
    опечатка STT — одна правка, ``rob_box_music.universes``). Алиас, совпадающий с обычным словом («дарт» ~ «дартс»,
    «поттер» ~ «потери», «тёмная сторона» — и Pink Floyd), сюда не идёт — только парой с другим словом.
    """

    theme: str
    aliases: Tuple[Tuple[str, ...], ...]


#: Вселенные тем сета. Имя персоны («диджей Анакин Скайуокер») той же вселенной, что тема, — одна тема; персона без
#: темы — тема её вселенной (``engine.theme_grounding.set_theme``).
UNIVERSES: Mapping[str, Universe] = {
    "starwars": Universe("звёздные войны", (
        ("звездн", "войн"), ("звезд", "смерт"), ("анакин",), ("скайуокер",), ("вейдер",), ("джедай",), ("джеда",),
        ("ситх",), ("кеноби",), ("чубакк",), ("хан", "соло"), ("star", "wars"), ("skywalker",), ("vader",), ("jedi",),
    )),
    "harrypotter": Universe("гарри поттер", (
        ("гарри", "поттер"), ("дамблдор",), ("волдеморт",), ("гермион",), ("harry", "potter"),
    )),
}
#: Окончания основ алиасов :data:`UNIVERSES`: падежи существительных (:data:`INSTRUMENT_ENDINGS`) и прилагательных
#: («звёздных войн»). Закрытый список, без регексов (мораторий #3132).
UNIVERSE_ENDINGS: Tuple[str, ...] = INSTRUMENT_ENDINGS + ("ые", "ых", "ым", "ыми", "ий", "ый", "ая", "ую", "ого")
#: Основы слов настроения, а не темы («веселье на звезде смерти», «праздничный космос»): рядом со словами темы они
#: выпадают из темы в настроение; тема только из них («сет на тему праздник») остаётся темой.
THEME_MOOD_STEMS: Tuple[str, ...] = ("весел", "праздн", "угар", "кайф", "драйв", "позитив", "отрыв")
#: Сколько старт ждёт LLM-разбор темы (``engine.theme_links``), секунд — только у фразы, которой нет в хранилище связей
#: (повтор — без LLM, живьём 07.10 трек 1 через 3.4 с после STT). Замер на роботе 07.10 13:20 UTC (hotpatch): ответ на 3
#: части темы — 5.9 с, на одну — 3.5 с (с проверкой каталогом); с дедлайном 3 с оба опоздали. Ожидание 8 с — меньше
#: прежних 17 с до трека 1 (#3491); опоздавший ответ всё равно проверяется и кешируется. Для сета.
THEME_ASK_WAIT_S = 8.0
#: То же для одиночного трека (``request_music``, #3960 п.2): ноль — LLM спрашивается только фоном, трек не ждёт. Замер
#: марафона 23.10: разбор темы 4.4 с (n502) и 9.7 с (n809) при потолке действия музыки 10 с — ход закрывался «музыка
#: пока не заиграла», хотя трек стартовал через 1.4 с. Ответ допишется в хранилище, повтор найдёт связь сразу.
THEME_ASK_WAIT_TRACK_S = 0.0

__all__ += ["THEME_ASK_WAIT_S", "THEME_ASK_WAIT_TRACK_S", "THEME_MOOD_STEMS", "UNIVERSES", "UNIVERSE_ENDINGS", "Universe"]


# ── Путь музыки: синтез / кэш / генерация (ADR-0158 §2.2, §3.2): знание чойсера пути — ``rob_box_music.source`` ──────
#: Годность синтеза ниже — синтез-кандидата пути нет (``Style.synth_fit``).
SYNTH_FIT_MIN = 0.5


@dataclass(frozen=True)
class GenStyle:
    """Стиль генерации: EN-теги Suno (из таблицы, не от LLM), имя для фразы кода, стиль синтеза, который его играет
    (окно стиля — тоже: гранж — окно ``rock``), ``None`` — синтеза нет."""

    tags: str
    name: str
    synth: Optional[str] = None


#: Слова стиля целиком в перечне стилей сета («в стилях клуб, рэйв и джаз», ``source.set_genres``): основой их
#: не взять — «клуб» начинает «клубника» (``STYLE_WORDS`` берёт «клубны…»).
SET_STYLE_EXACT: Mapping[str, str] = {"клуб": "club", "club": "club", "хаус": "club", "house": "club"}
#: Начало перечня стилей сета («в стиле», «в стилях», «жанры»), связки внутри и слова, на которых перечень кончается.
SET_STYLE_LIST_STEMS: Tuple[str, ...] = ("стил", "жанр")
SET_STYLE_LIST_JOIN: Tuple[str, ...] = ("и", "или", "а", "еще", "также", "потом", "немного", "чуть", "плюс")
SET_STYLE_LIST_STOP: Tuple[str, ...] = ("хочу", "хотим", "на", "про", "о", "об", "для", "тема", "тему", "минут",
                                        "минуты", "трек", "трека", "треков", "чтобы", "давай", "пожалуйста", "сет",
                                        "сэт", "музык")
#: Тема сета → EN-теги генерации (решение Шифу 14.10: тема при Suno — в теги трека). Ключ — основы слов темы; тема
#: без строки — её слова как есть, не длиннее ``GEN_THEME_MAX_CHARS`` (#3775: «сет для пленников, прибывших в Эскобар»
#: уходил в Suno обычным «club house»). Правит Шифу; на слух теги тем не проверены.
GEN_THEME_TAGS: Mapping[Tuple[str, ...], str] = {
    ("патриот", "родин", "отечеств", "гимн", "побед"): "patriotic, anthemic, heroic, marching snare",
    ("косм", "звезд", "галакт", "планет"): "cosmic, spacey, wide pads",
    ("кибер", "неон", "матриц"): "cyberpunk, dark neon",
    ("зим", "новогод", "рождеств", "снег"): "festive, winter, sleigh bells",
    ("детск", "дети", "мульт"): "playful, cheerful, cartoon",
    ("праздн", "рожден", "вечеринк"): "festive, celebratory, party",
}
#: Потолок темы в заказе Suno (style/title) — как у ``generate_music(theme ≤ 60)`` (ADR-0158 §3.3).
GEN_THEME_MAX_CHARS = 60
# ── Кэш под тему сета (#3775, решение Шифу 21.10: «надо сет 10 треков по теме, есть 2 — дозаказываем недостающие и
# сразу ставим что есть; нечего поставить — фоном тихо что-то включить и сказать, что готовим сет») ──────────────
#: Трек кэша «по теме», если в его ``prompt``/названии/имени стиля есть не меньше этой доли слов темы
#: (``source.theme_fit``). Треть: из темы в три слова («пленников прибывших эскобар») хватает одного — «Эскобар»;
#: из одного слова — нужно оно само; из EN-тегов строки таблицы (4 слова) — два: одно общее «festive» у зимы и
#: праздника темы не делает.
THEME_FIT_MIN = 1.0 / 3.0
#: Основа слова темы — первые 5 букв (падежи: «эскобар»/«эскобара», «пленников»/«пленные»); короче 4 букв — служебные.
THEME_STEM_LEN, THEME_WORD_MIN = 5, 4
#: Основы, которые есть почти в любом названии/просьбе и тему не несут («RoBBox club set», «музыка для…»).
THEME_FIT_STOP: Tuple[str, ...] = ("музык", "трек", "песн", "мелод", "компози", "robbox", "тем", "сэт", "сет", "set",
                                   "track", "music", "song")
#: Фон, пока пишется первый трек темы, когда в кэше по теме нет ничего (K = 0): трек кэша стиля сета тише обычного —
#: громкость ``amp`` ноты файла (0.35 ≈ −9 дБ; на слух не проверено) — и не длиннее ``SET_BACKGROUND_S`` за проход
#: (первая задача V6_MINI — типично 30 с, ``GEN_MODELS``; не готова — сет продлевает фон ещё проходом).
SET_BACKGROUND_GAIN = 0.35
SET_BACKGROUND_S = 60.0
# ── Тема сета — выбором чойсера из известных тем (решение Шифу 29.10: «мусорной темы не должно быть … в чойсере пусть
# будут все слова из запроса плюс все известные темы»; ``rob_box_music.known_themes``, ``engine.theme_choice``) ──────
#: Известные темы знания словами человека: у каждой — строка таблицы тем (``THEMES``) или тегов заказа
#: (``GEN_THEME_TAGS``); вселенные (``UNIVERSES``) добавляет ``known_themes`` сам. Тест держит опору каждой.
KNOWN_THEMES: Tuple[str, ...] = ("космос", "киберпанк", "детский", "праздник", "новогодний", "патриотический",
                                 "славянский")
#: Сколько тем из кэша библиотеки показывать чойсеру (больше треков — раньше): список не раздувает промпт модели.
KNOWN_THEMES_CACHE_MAX = 30
#: Очки вариантов темы (``rob_box_music.choice.score``): ``asked`` — тему называют слова реплики, ``whole`` — вариант
#: покрывает все слова темы реплики, ``llm`` — её называет тема LLM, ``cached`` — у темы есть треки в кэше,
#: ``bare`` — слова реплики без опоры (не жанр/вселенная/таблица/латиница, без «про», без слова «сет»): огрызок
#: распознавания («уводи сторону тётя гриша подруг добреет», n605) проигрывает «без темы» и известной теме.
THEME_CHOICE_WEIGHTS: Mapping[str, float] = {"asked": 2.0, "whole": 1.0, "llm": 1.0, "cached": 0.5, "bare": -2.0}
#: Стили генерации (ADR-0158 §3.2). Правит Шифу; на слух проверены только теги «synthwave» и «grunge» (§1.3).
GEN_STYLES: Mapping[str, GenStyle] = {
    "club": GenStyle("club house, four on the floor, punchy kick, warm bass", "клуб", "club"),
    "rave": GenStyle("rave, acid techno, 303 bassline, hard kick", "рейв", "rave"),
    "synthwave": GenStyle("synthwave, retro 80s, analog synths, gated drums", "синтвейв", "synthwave"),
    "chiptune": GenStyle("chiptune, 8-bit, square wave lead", "чиптюн", "chiptune"),
    "breaks": GenStyle("breakbeat, chopped breaks, big beat", "брейкбит", "breaks"),
    "dnb": GenStyle("drum and bass, fast breakbeats, deep sub bass", "драм-н-бейс", "dnb"),
    "lofi": GenStyle("lo-fi hip hop, vinyl crackle, mellow rhodes, lazy drums", "лоуфай", "lofi"),
    "jazz": GenStyle("jazz, swing, walking bass, piano trio", "джаз", "jazz"),
    "rock": GenStyle("rock, distorted guitars, live drums", "рок", "rock"),
    "grunge": GenStyle("90s grunge rock, loud-quiet-loud, distorted guitars", "гранж", "rock"),
    "metal": GenStyle("heavy metal, palm-muted riffs, double kick drums", "метал"),
    "blues": GenStyle("blues, electric guitar, shuffle rhythm", "блюз"),
    "chanson": GenStyle("russian chanson, acoustic guitar, accordion", "шансон"),
    "orchestral": GenStyle("epic symphonic orchestra, strings, brass, timpani", "оркестр"),
    "acoustic": GenStyle("acoustic, fingerpicked guitar, warm", "акустика"),
}
#: Основы слов жанров, которых нет в :data:`STYLE_WORDS`/:data:`WINDOW_WORDS` (синтеза нет) → ключ :data:`GEN_STYLES`.
GEN_GENRE_WORDS: Mapping[str, str] = {"метал": "metal", "блюз": "blues", "шансон": "chanson", "оркестр": "orchestral",
                                      "симфони": "orchestral", "акустик": "acoustic"}
#: Глаголы пения — ТОЧНЫЕ слова речи, не основы (ревью #4071 B1: основа «спой» ловила «спойлеры», «вокал» — «без
#: вокала»). Повелительное («спой», «пой»), инфинитив, «ты споёшь», «давай споём»; «спою» нет — это человек о себе.
#: Строчные, без «ё». Отрицание перед глаголом (:data:`SING_NEGATIONS`: «не пой больше») — не просьба; «споём» — просьба
#: только с «давай» (:data:`SING_JOINT_ASKS`).
SING_VERBS: Tuple[str, ...] = ("спой", "спойте", "споешь", "споете", "спеть", "споем", "пропой", "пропойте",
                               "пропеть", "напой", "напойте", "напеть", "пой", "пойте")
#: Основы слов просьбы о пути (ADR-0158 §2.2, слоты ``asked_*``): «сгенерируй», «новую», «сочини». ``vocal`` — точные
#: глаголы пения :data:`SING_VERBS` — точные слова и в грамматике v1 (первое слово команды), и в пути v2
#: (``source.sing_kind``): «спойлер», «пойдём» — не пение. «Новый» — не основа, а слова целиком (:data:`FRESH_FORMS`).
SOURCE_ASK_STEMS: Mapping[str, Tuple[str, ...]] = {
    "generated": ("сгенер", "сгенир", "генерир", "нагенер", "генерац"),
    "vocal": SING_VERBS,
    "fresh": ("новеньк", "новинк", "новейш", "свеж"),
    "own": ("сочин", "придума"),
}
#: «Новую песню» — слово «новый» целиком, во всех формах. Основа «нов» брала и «новогоднюю», «новоселье», «новости»:
#: готовая песня считалась ненужной, и кавер каждый раз заказывался заново, за деньги (rob_box_project#3609).
FRESH_FORMS: Tuple[str, ...] = (
    "новый", "новая", "новое", "новые", "нового", "новой", "новому", "новую", "новым", "новых", "новыми", "новом",
    "новою")
#: «Новый год» — праздник, а не просьба нового. Слова целиком: «новый годный трек» — просьба.
NEW_YEAR_FORMS: Tuple[str, ...] = ("год", "года", "году", "годом", "годе")
#: Каким словом «новый год» идёт в таблицу тем (:data:`THEMES`).
NEW_YEAR_WORD = "новогодний"
#: После какого слова «новый» — часть имени: «Новый год», симфония «Из Нового Света», «Новый поворот».
FRESH_NAME_NEXT: Tuple[str, ...] = (*NEW_YEAR_FORMS, "света", "поворот")
#: «Песня» — основы слова (грамматика v1 и признаки темы); просьба петь узнаётся не по ним, а по прямому дополнению
#: глагола (:data:`SING_OBJECTS`): «поставь песню Калинка» — мелодия, «запиши название песни» — не песня.
SONG_STEMS: Tuple[str, ...] = ("песн", "песен")
#: «Вокал» — музыку поют (``сгенерируй трек с вокалом``); после слова из :data:`VOCAL_NEGATIONS` («без вокала») — отказ
#: от пения: просьба инструментала, не песни (ревью #4071 B1). «Со словами», «с текстом», «этими словами», «этим
#: текстом» — то же фразой (#4973: «сгенерируй трек с этими словами» — песня, не инструментал; «своими словами» — нет).
VOCAL_STEMS: Tuple[str, ...] = ("вокал",)
VOCAL_NEGATIONS: Tuple[str, ...] = ("без",)
VOCAL_PHRASES: Tuple[str, ...] = ("со словами", "с текстом", "этими словами", "этим текстом")
#: Отказ от пения тем же словом (#4090 E): сразу после слова из :data:`VOCAL_NEGATIONS` стоит слово, НАЧИНАЮЩЕЕСЯ с
#: основы «вокала» или его синонима - «без вокала», «без слов», «без пения», «без голоса», «без текста» - просьба
#: инструментала, а не песни. Основы сравниваются по началу слова (как :data:`VOCAL_STEMS`): «слов» ловит и «словами»,
#: «текст» - «текстов»; редкое чужое слово с той же основой после «без» («без словаря») отказом тоже сочтётся - цена общей
#: основы. «Без лишних слов» (между «без» и «слов» стоит другое слово) отказом от пения не считается.
NO_VOCAL_STEMS: Tuple[str, ...] = (*VOCAL_STEMS, "слов", "пени", "голос", "текст")
#: Слово самого инструментала в просьбе: «сгенерируй инструментальную песню» - инструментал, как и «без слов». Явная
#: просьба голоса в той же фразе («своим голосом», «с вокалом», «со словами») сильнее: «песню своим голосом под
#: инструментал» - песня с голосом, а не инструментал (``source._no_vocal``).
INSTRUMENTAL_STEMS: Tuple[str, ...] = ("инструментал",)
#: Глаголы «исполни» — пение только с дополнением-песней или рэпом («исполни песню», «исполни эту песню», «исполни
#: рэп»): «исполни мою просьбу» — не пение. Точные слова.
SING_PERFORM_VERBS: Tuple[str, ...] = ("исполни", "исполните", "исполнить", "исполнишь", "исполним")
#: Глаголы просьбы СОЗДАТЬ песню (#4071 ревью B2) — точные слова: повелительное, инфинитив, «ты …-ешь», «давай …-ем»
#: (1-е лицо мн. — только с «давай», :data:`SING_JOINT_ASKS`, #4090 C). Пение — только с прямым дополнением-песней
#: (:data:`SING_OBJECTS`, ревью #4071 круг 2): «расскажи про песни, которые написала нейросеть» (прошедшее), «запиши,
#: что я люблю песни» (дополнение в другой части), «запиши название песни», «создай плейлист песен» (дополнение
#: «название», «плейлист») — не просьба. Значение — путь, который глагол называет: ``generate`` — готовый трек KIE
#: (маркер пути пения, :func:`source.sing_markers`), «» — путь не назван: сочинить и спеть робот может и сам (решает
#: чойсер).
SING_CREATE_VERBS: Mapping[str, str] = {
    **dict.fromkeys(("сгенерируй", "сгенерируйте", "сгенерировать", "сгенерируешь", "сгенерируем", "сгенерь",
                     "сгенери", "нагенерируй", "генерируй", "генерируйте", "генерировать", "запиши", "запишите",
                     "записать", "запишешь", "запишем", "сделай", "сделайте", "сделать", "сделаешь", "сделаем"),
                    "generate"),
    **dict.fromkeys(("сочини", "сочините", "сочинить", "сочинишь", "сочиним", "придумай", "придумайте", "придумать",
                     "придумаешь", "придумаем", "напиши", "напишите", "написать", "напишешь", "напишем", "создай",
                     "создайте", "создать", "создадим"), ""),
}
#: Глаголы создания со вторым чтением — «сделать звучащее каким-то» и «записать звучащее куда-то» (#4090 A): у них
#: хвост дополнения-песни решает, создать ли новую или править/записать звучащую (``source._edited``). У «сгенерируй»,
#: «сочини», «напиши» второго чтения нет: «сгенерируй песню короче» — заказ, не правка.
SING_EDIT_VERBS: Tuple[str, ...] = ("сделай", "сделайте", "сделать", "сделаешь", "сделаем", "запиши", "запишите",
                                    "записать", "запишешь", "запишем")
#: «Сыграй … своим голосом» — пение только с голосом робота: «сыграй песню своим голосом»; «сыграй песню» — мелодия.
SING_PLAY_VERBS: Tuple[str, ...] = ("сыграй", "сыграйте", "сыграть", "сыграешь")
#: Правка звучащего у глагола со вторым чтением (:data:`SING_EDIT_VERBS`, ревью #4071 B2 и круг 2, #4090 A) — по
#: структуре, а не списком слов на каждый случай. Правка — первое значимое слово рядом с парой «глагол + песня»
#: (после неё; перед ней — только степень и слова этой таблицы), служебные (:data:`SING_OBJECT_FILLERS`) и слова
#: степени (:data:`SING_DEGREE_WORDS`) пропускаются:
#:
#: * сравнительная степень — по окончанию (:data:`SING_COMPARATIVE_ENDINGS`: «слышнее, короче, лучше, чище, поярче,
#:   пониже, звонче, менее, более»);
#: * предлог правки (:data:`SING_EDIT_PREPOSITIONS`: «на репите, на паузу, на диктофон, на 10 секунд короче, без шума,
#:   с эхом, в моно, в избранное»), кроме хвоста-слота заказа: тема, стиль, повод, язык (:data:`SING_ORDER_TAILS`),
#:   голос («с вокалом», «со словами» — :data:`VOCAL_STEMS`, :data:`VOCAL_PHRASES`) и движок («на Ренардо», «на
#:   синтезаторе» — :data:`MUSIC_ENGINES`);
#: * придаточное «который …» с говорящим (:data:`SING_SELF_WORDS`): «запиши песню, которую я сейчас спою»;
#: * слово или фраза этой таблицы — образ действия, который окончанием не узнать («потише» узнаёт окончание, «тихо» —
#:   нет), и «не такой громкой»;
#: * повтор (:data:`SING_REPEAT_PHRASES`) — где угодно во фразе: «сделай песню ещё раз», «снова запиши песню»; с темой
#:   в той же части фразы («про/о», :data:`ENGINE_TOPIC_LEADS`: «сделай песню про енота ещё раз») — новый заказ.
#:
#: ТОЧНЫЕ слова (одно слово) и фразы (несколько слов подряд). «Громкую песню» — не правка: прилагательное-определение.
SING_CREATE_MODIFIERS: Tuple[str, ...] = ("громко", "тихо", "потихоньку", "тихонько", "тихонечко", "не такой",
                                          "не такую")
#: Сравнительная степень (правка звучащего): окончание слова не короче :data:`SING_COMPARATIVE_MIN_LEN` букв — «-ее»
#: («слышнее, длиннее, веселее, менее, более»), «-че» («короче, громче, поярче, звонче»), «-ше» («лучше, тише, выше,
#: больше»), «-же» («ниже, пониже»), «-ще» («чище, попроще»). «Ещё» короче порога.
SING_COMPARATIVE_ENDINGS: Tuple[str, ...] = ("ее", "че", "ше", "же", "ще")
SING_COMPARATIVE_MIN_LEN = 4
#: Слова степени перед сравнительной степенью или прилагательным: «чуть громче», «немного веселее».
SING_DEGREE_WORDS: Tuple[str, ...] = ("чуть", "чуточку", "немного", "немножко", "слегка", "капельку", "гораздо",
                                      "намного")
#: Повтор звучащего — где угодно во фразе с глаголом второго чтения: «сделай песню ещё раз», «снова запиши песню».
SING_REPEAT_PHRASES: Tuple[str, ...] = ("еще раз", "снова", "опять")
#: Предлоги хвоста правки после дополнения-песни: «на репите», «без шума», «с эхом», «в моно».
SING_EDIT_PREPOSITIONS: Tuple[str, ...] = ("на", "в", "во", "без", "с", "со")
#: Хвост-слот заказа после предлога правки (основы следующего слова): тема («на тему»), повод («на день рождения», «на
#: праздник», «на Новый год», «на свадьбу», «на юбилей»), язык («на английском»), стиль («в стиле», «в жанре», «в
#: духе», «в манере»). Голос и движок — свои таблицы (:data:`VOCAL_STEMS`, :data:`MUSIC_ENGINES`). Хвост не из
#: таблицы — правка: заказ не узнан, решает модель (кредиты KIE не тратятся молча). Основа — не короче слова заказа,
#: когда короткая основа — начало чужого слова (ревью PR #4107): «тему», не «тем» («на темпе»), «день», не «ден» («на
#: деньги»), «новый/новогод», не «нов».
SING_ORDER_TAILS: Mapping[str, Tuple[str, ...]] = {
    "на": ("тему", "день", "праздник", "новый", "новогод", "свадьб", "юбиле", "английск", "русск", "язык"),
    "в": ("стил", "жанр", "дух", "манер"),
    "во": (),
}
#: Относительные местоимения: граница части фразы; придаточное «который я …» после дополнения — песня говорящего
#: (правка, :data:`SING_CREATE_MODIFIERS`).
SING_RELATIVE_WORDS: Tuple[str, ...] = ("который", "которая", "которое", "которые", "которую", "которых", "которым",
                                        "которой", "котором", "которого")
#: Границы части фразы для «глагол + объект» (кроме знаков препинания): «запиши что я люблю песни» без запятой.
SING_CLAUSE_BREAKS: Tuple[str, ...] = ("что", "чтобы", "чтоб", *SING_RELATIVE_WORDS, "если", "потому", "когда", "где")
#: Прямое дополнение глагола пения/исполнения/создания (ревью #4071 круг 2: не любое «песн…» в части фразы, а
#: винительный — ТОЧНЫЕ слова): ``song`` — песня, ``rap`` — рэп, ``music`` — музыка, которую поют только с голосом
#: («сгенерируй пиздатый музон своим голосом», «трек с вокалом»; без голоса — трек, не пение). Родительный и
#: предложный («песни», «песен», «песне») — не дополнение: «запиши слова песни», «придумай название для песни».
SING_OBJECTS: Mapping[str, Tuple[str, ...]] = {
    "song": ("песню", "песенку", "песнь", "песнюшку"),
    "rap": ("рэп", "рэпчик", "рэпак", "рэпом"),
    "music": ("музыку", "музычку", "музон", "музончик", "трек", "трэк", "мелодию", "хит", "композицию"),
}
#: Виды дополнения, которые просят спеть и без глагола — с названным синтом, когда предложение и есть заказ («рэп под
#: бит», «песню на Ренардо», ``source._elliptic``, #4090 C). Музыки нет: «трек под бит» — не пение.
SING_ELLIPSIS_OBJECTS: Tuple[str, ...] = ("song", "rap")
#: Множественное число дополнения (#4090 C: «сгенерируй две песни на синтезаторе») — дополнение только после слова
#: количества (:data:`SING_QUANTITY_WORDS`, не дальше трёх слов): без него «песни» — и родительный («запиши слова
#: песни»), и чужие песни («запиши песни Цоя»).
SING_PLURAL_OBJECTS: Mapping[str, Tuple[str, ...]] = {"song": ("песни", "песенки", "песен", "песенок")}
SING_QUANTITY_WORDS: Tuple[str, ...] = ("две", "три", "четыре", "пять", "пару", "парочку", "несколько", "обе")
#: Между словом количества и мн. ч. дополнения — только прилагательные мн. ч. (по окончанию: «две новые песни», «пару
#: новых песен»); существительное между ними («сделай пару копий песни») — «песни» его родительный, не дополнение
#: (ревью PR #4107).
SING_PLURAL_ADJ_ENDINGS: Tuple[str, ...] = ("ые", "ие", "ых", "их")
#: Слова между глаголом и дополнением (точные): «спой мне», «сочини ещё одну», «сгенерируй своим голосом песню»,
#: «спой-ка» («ка» — отдельное слово после дефиса). Прилагательное-определение — по окончанию
#: (:data:`SING_OBJECT_ADJ_ENDINGS`), предлог со своим словом после глагола — :data:`SING_OBJECT_PREPOSITIONS`.
SING_OBJECT_FILLERS: Tuple[str, ...] = (
    "мне", "нам", "ему", "ей", "им", "для", "меня", "нас", "нибудь", "то", "либо", "еще", "одну", "один", "пожалуйста",
    "плиз", "сейчас", "быстро", "ка", "своим", "твоим", "собственным", "голосом", "свою", "свой", "твою", "твой")
#: Окончания прилагательного-определения дополнения: жен. винит. («новую», «короткую» — песню/музыку), муж. («пиздатый»,
#: «короткий», «крутой» — рэп/трек/музон), мн. («две новые песни»; «-ие» нет — это и существительные «название»,
#: «исполнение»).
SING_OBJECT_ADJ_ENDINGS: Tuple[str, ...] = ("ую", "юю", "ый", "ий", "ой", "ые")
#: Предлог со следующим словом между глаголом и дополнением: «зачитай под бит рэп».
SING_OBJECT_PREPOSITIONS: Tuple[str, ...] = ("под", "на")
#: Дополнение ищется не дальше стольких слов от глагола (в обе стороны: «рэп мне зачитай»; «сочини мне ещё одну
#: короткую весёлую песенку» — пять служебных слов).
SING_OBJECT_REACH = 6
#: Звучащая или чужая песня — не просьба СОЗДАТЬ (глагол :data:`SING_CREATE_VERBS`): «запиши эту песню», «сделай эту
#: песню на повтор», «запиши мою песню». Исполнить и спеть её можно («исполни эту песню»).
SING_EXISTING_WORDS: Tuple[str, ...] = ("эту", "этот", "ту", "тот", "эти", "те", "мою", "мой", "мои", "нашу", "наш",
                                        "его", "ее", "их")
#: Отрицание прямо перед глаголом: «не пой больше», «не спой, а сыграй» — не просьба. Перед 2-м лицом ед. ч.
#: (окончание :data:`SING_POLITE_ENDING`) — вежливая просьба, не отрицание (#4090 C): «ты не споёшь на синте?», «не
#: сочинишь песню?».
SING_NEGATIONS: Tuple[str, ...] = ("не",)
SING_POLITE_ENDING = "шь"
#: Инфинитив (окончание :data:`SING_INFINITIVE_ENDING`) глагола пения/создания — просьба, только когда в той же части
#: фразы есть слово просьбы :data:`SING_INFINITIVE_ASKS` («можешь спеть?», «попробуй сочинить песню», «я прошу тебя
#: спеть») и это не человек о себе: говорящий (:data:`SING_SELF_WORDS`: «я/мы», «мне/нам» — «мне надо спеть на
#: конкурсе», «нам нужно спеть дуэтом», #4090 B) без исполнителя-робота — местоимения :data:`SING_ROBOT_AGENT_WORDS`
#: или слова просьбы 2-го лица (значение ``True`` в :data:`SING_INFINITIVE_ASKS`: «можешь спеть мне песню?»). «Я хочу
#: спеть караоке», «я не могу спеть эту песню», «я мог бы спеть», «расскажи, как спеть эту песню» — не просьба.
SING_INFINITIVE_ENDING = "ть"
SING_INFINITIVE_ASKS: Mapping[str, bool] = {
    **dict.fromkeys(("можешь", "можете", "сможешь", "сможете", "попробуй", "попробуйте", "хочешь", "хотите"), True),
    **dict.fromkeys(("мог", "могла", "могли", "прошу", "просим", "давай", "давайте", "надо", "нужно"), False),
}
SING_SELF_WORDS: Tuple[str, ...] = ("я", "мы", "мне", "нам", "мной", "мною")
SING_ROBOT_AGENT_WORDS: Tuple[str, ...] = ("ты", "тебя", "тебе", "вы", "вас", "вам")
#: 1-е лицо мн. глагола таблиц (окончание :data:`SING_JOINT_ENDINGS`: «споём», «сочиним», «напишем», «зачитаем») —
#: просьба, только когда во фразе есть «давай/давайте» (:data:`SING_JOINT_ASKS`): «давай споём» — просьба, «послушай,
#: мы споём» — человек о себе (#4090 B, C).
SING_JOINT_ENDINGS: Tuple[str, ...] = ("ем", "им")
SING_JOINT_ASKS: Tuple[str, ...] = ("давай", "давайте")


@dataclass(frozen=True)
class ForkCell:
    """Клетка вилки Шифу 27.10: ``route`` — путь (``live`` — робот поёт сам, ``synth`` — синт играет, ``generate`` —
    генерация KIE), ``kind`` — вид исполнения или генерации («» — решает путь: стиль синтеза — ``source.synth_key``)."""

    route: str
    kind: str = ""


#: Вилка Шифу 27.10 (2×2, без отказа «движок так не играет», #4090 H) — ЕДИНСТВЕННОЕ место решения «чем играть × поют
#: ли». Строка: ``synth`` — синт назван (имя «Ренардо» и слова движка :data:`MUSIC_ENGINES`, «под бит/синт» —
#: строка ``synth`` :data:`SING_ROUTE_MARKERS`), ``generate`` — синт не назван (генерация KIE; без пения тул выбирает
#: ещё кэш и синтез-запас). Столбец — поют ли. Клетки:
#:
#: * синт + пение — ``live``: робот поёт сам под синт-подложку (``perform`` диалога v2), сразу и бесплатно;
#: * синт без пения — ``synth``: синтез, жанр, который синт не играет, — ближайшим стилем (:data:`GEN_BRIDGE_STYLES`);
#: * генерация с пением — ``generate:song`` («своим голосом» — ``robot_song``);
#: * генерация без пения — ``generate:instrumental``.
#:
#: Читают её ``source.sing_markers`` (путь пения до модели), ``source._named_cell`` (путь тула музыки) и вид генерации
#: (``source.gen_kind_of``).
MUSIC_FORK: Mapping[Tuple[str, bool], ForkCell] = {
    ("synth", True): ForkCell("live", "song"),
    ("synth", False): ForkCell("synth"),
    ("generate", True): ForkCell("generate", "song"),
    ("generate", False): ForkCell("generate", "instrumental"),
}
#: Путь пения (#4079; вилка Шифу 27.10: «либо на Ренардо поём, либо синтезируем песню»). Единственная таблица маркеров
#: пути — ПО ПРИОРИТЕТУ, первое совпадение решает (``source.sing_markers``). Строка — строка вилки :data:`MUSIC_FORK`
#: (``synth``, ``generate``: путь — её клетка с пением) или путь (``live`` — робот поёт сам: диалог v2 ``perform`` kind
#: song/rap под синт-подложку, сразу, бесплатно, не сохранится; ``generate`` — готовый трек KIE/Suno: ``generate_music``,
#: 1–3 мин, кредиты, ляжет в библиотеку). Маркер пути — кандидат только этого пути, решает код; маркера нет — чойсер.
#: Формат — как у :data:`TRACK_EDITS`: запись из одного слова — основа (начало слова речи), из двух и больше —
#: эти слова подряд, точно. Строчные, без «ё».
#:
#: 1. ``synth`` — синт назван подложкой («под синт/бит/музыку», «под этот бит»): вместе со словами движка
#:    (:data:`MUSIC_ENGINES`: «на Ренардо» с искажениями STT, «на синтезаторе», «вживую», «живьём» — их таблица одна,
#:    здесь их нет) ВСЕГДА клетка «синт + пение» — живое пение, даже рядом с «сгенерируй/сочини/запиши» (решение Шифу
#:    27.10: «он должен на «Сгенерируй песню на Ренардо» сделать перформ»; KIE на Ренардо не играет).
#: 2. ``generate`` — «нейросетью», «суно», «чтобы сохранилась», «сохрани для …» и глагол со значением ``generate`` из
#:    :data:`SING_CREATE_VERBS` с прямым дополнением-песней (:data:`SING_OBJECTS`: «сгенерируй/запиши/сделай (новую)
#:    песню»).
#: 3. ``live`` — «спой сам», «прямо сейчас»: слабее «сгенерируй» («сгенерируй песню прямо сейчас» — генерация).
#:
#: «Сам» — только рядом с глаголом пения («спой сам»): голое «сам» — «я сам не знаю». «Сочини», «новую», «своим
#: голосом» — не маркеры: сочинить и спеть робот может и сам; «своим голосом» выбирает вид генерации (``robot_song``),
#: когда путь — генерация. «Сохрани» — только фразой: «сохрани песню, которую ты спел» не просьба сгенерировать.
#: Маркер после отрицания (:data:`ENGINE_NEGATIONS`: «но не нейросетью», «не под бит») путь не называет.
SING_ROUTE_MARKERS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("synth", ("под синт", "под синтом", "под бит", "под битом", "под биток", "под музыку", "под музычку", "под ритм",
               "под минус", "под этот бит", "под эту музыку", "под этот трек", "под эту мелодию")),
    ("generate", ("нейросетью", "через нейросеть", "suno", "суно", "чтобы сохранилась", "чтоб сохранилась",
                  "чтобы сохранился", "чтоб сохранился", "чтобы осталась", "чтоб осталась", "сохрани для")),
    ("live", ("спой сам", "сам спой", "спой сама", "сама спой", "споешь сам", "сам споешь", "спеть сам", "сам спеть",
              "прямо сейчас")),
)
#: Рэп: глаголы чтения (точные слова) — с дополнением-рэпом (:data:`SING_OBJECTS` ``rap``: «зачитай рэп», «рэп мне
#: зачитай», «зачитай под бит рэп») поют рэп (``live:rap``); «включи рэп и прочитай новости», «прочитай статью про
#: рэп» — дополнение не рэп, не пение; «включи рэп» без глагола — трек жанра.
SING_RAP_VERBS: Tuple[str, ...] = ("зачитай", "зачитайте", "зачитать", "зачитаешь", "зачитаем", "прочитай",
                                   "прочитайте", "прочитать", "прочитаешь", "читай", "читайте", "читани", "зачитни")
#: Глаголы «рэповать» (точные слова) — рэп и без дополнения (#4090 C): «порепь под бит».
SING_RAP_BARE_VERBS: Tuple[str, ...] = ("порепь", "порэпь", "порепьте", "порэпьте", "зарепь", "зарэпь")


@dataclass(frozen=True)
class SingVerbRule:
    """Правило глагола просьбы спеть (ревью #4071 круг 2: пение — глагол + его прямое дополнение, а не слова фразы
    вразброс). ``verbs`` — точные слова; ``objects`` — виды дополнения (:data:`SING_OBJECTS`), с которыми глагол —
    пение; ``voiced`` — виды, которые поют только с голосом в той же части фразы («своим голосом», «с вокалом»);
    ``bare`` — вид пения без дополнения («спой» — ``song``; «» — без дополнения не пение); ``made_new`` — просьба
    СОЗДАТЬ: звучащая или чужая песня (:data:`SING_EXISTING_WORDS`) — не просьба; ``edits`` — у глагола второе чтение
    «сделать/записать звучащее» (:data:`SING_EDIT_VERBS`): правка рядом с дополнением (:data:`SING_CREATE_MODIFIERS`)
    — не просьба создать. Без ``bare`` глагол не поёт и рядом с «без вокала»."""

    verbs: Tuple[str, ...]
    objects: Tuple[str, ...] = ()
    voiced: Tuple[str, ...] = ()
    bare: str = ""
    made_new: bool = False
    edits: bool = False


#: Единственная таблица глаголов пения (``source.sing_kind``): дополнение-рэп — вид ``rap``, остальное — ``song``.
SING_VERB_RULES: Tuple[SingVerbRule, ...] = (
    SingVerbRule(SING_VERBS, objects=("rap",), bare="song"),
    SingVerbRule(SING_RAP_VERBS, objects=("rap",)),
    SingVerbRule(SING_RAP_BARE_VERBS, objects=("rap",), bare="rap"),
    SingVerbRule(SING_PERFORM_VERBS, objects=("song", "rap"), voiced=("music",)),
    SingVerbRule(tuple(v for v in SING_CREATE_VERBS if v not in SING_EDIT_VERBS), objects=("song", "rap"),
                 voiced=("music",), made_new=True),
    SingVerbRule(SING_EDIT_VERBS, objects=("song", "rap"), voiced=("music",), made_new=True, edits=True),
    SingVerbRule(SING_PLAY_VERBS, voiced=("song", "music")),
)
#: Последних реплик человека в контексте выбора пути пения: «сохрани для Бориса» минуту назад — довод за генерацию.
SING_CONTEXT_REPLIES = 2
#: «Своим/твоим голосом» (творительный, фразой) — песня голосом робота (``robot_song``). «Свой голос», «твой голос» —
#: сам голос, не пение: «сделай свой голос помягче», «мне нравится твой голос» (ревью #4071 круг 2 BLOCK-1/4).
ROBOT_VOICE_PHRASES: Tuple[str, ...] = ("своим голосом", "твоим голосом", "собственным голосом")
#: Веса признаков кандидатов пути (ADR-0158 §2.2; ``choice.score`` с весами вопроса). Правит Шифу.
#: Решение Шифу 13–14.10 (ADR-0158 §8, В13): порядок пути ВЕЗДЕ (трек, сет, тематический сет) — кэш по теме/стилю →
#: генерация (деньги, лимит дня/сета, живой провайдер — жёсткие фильтры ``source.gen_block``) → синтез, только когда
#: больше нечего включить. ``Style.synth_fit`` — лишь фильтр «синтез для стиля вообще допустим» (``SYNTH_FIT_MIN``),
#: не очки: признака ``synth_fit`` в весах нет. ``fallback`` (1 у синтеза) — синтез запас: ниже генерации и кэша
#: с разрывом ≥ ``CHOOSER_CLEAR_GAP``. ``cache_theme`` (свой жанр 1, семья 0.5) — кэш выше генерации без просьбы;
#: ``asked`` (генерация 1, синтез −1, кэш — :data:`SOURCE_CACHE_ASKED`) на «сгенерируй» — генерация выше кэша темы.
#: ``cost`` −0.03 (12 кр. = −0.36): без жанра свежий трек кэша выше генерации с разрывом ≥ 1. Таблица «фраза → путь» и очки — тест ``test_source_weights_table``.
#: Путь пения (#4079): ``sing_live`` (1 у ``live:*``) — перевес живому: голое «спой» без контекста — живое с разрывом
#: ≥ ``CHOOSER_CLEAR_GAP`` (1.5 − 0.015 против −0.36 − 0.255 у генерации V6), модель не зовётся. ``recent_asked`` —
#: маркер пути (:data:`SING_ROUTE_MARKERS`) в последних репликах человека («сохрани для Бориса»): разрыв меньше
#: ``CHOOSER_CLEAR_GAP`` — решает модель чойсера по контексту. Таблица «фраза → путь пения» — тест ``test_sing_route``.
#: ``synth_poor`` (1 у генерации, когда жанр просьбы синт не играет: ``synth_fit`` < :data:`SYNTH_FIT_MIN` — «спой
#: метал», ревью #4071 N2) — перевес генерации: 2.5 − 0.615 = 1.885 против 1.485 у живого; разрыв 0.4 меньше
#: ``CHOOSER_CLEAR_GAP`` — решает модель чойсера по контексту («быстро» в репликах — живое под свой бит), без модели —
#: генерация. Генерация мертва — живое кодом (подложка своим битом, фраза кандидата говорит об этом честно).
SOURCE_WEIGHTS: Mapping[str, float] = {"fallback": -2.0, "theme_match": 1.5, "cache_theme": 5.0, "asked": 6.0,
                                       "fresh": 0.5, "rating": 0.5, "cost": -0.03, "wait_s": -0.005,
                                       "live": COVER_LIVE_WEIGHT, "sing_live": 1.5, "recent_asked": 2.0,
                                       "synth_poor": 2.5}
#: Признак ``asked`` трека кэша по слотам просьбы (первый совпавший): «новую» и «сгенерируй»/«сочини» — новое, кэш
#: ниже генерации (а без генерации — выше синтеза: сочинённое раньше лучше своего); «спой» — спетое раньше годится.
SOURCE_CACHE_ASKED: Tuple[Tuple[str, float], ...] = (("fresh", -1.0), ("generated", -0.5), ("own", -0.5),
                                                     ("vocal", 0.5))


@dataclass(frozen=True)
class MusicEngine:
    """Путь «играю сам, синтезом» — не трек кэша и не генерация KIE: человек называет его по имени движка («сыграй на
    Ренардо», с искажениями STT) или по смыслу («на синтезаторе», «на синте», «вживую»). Ключ — значение слота
    ``engine`` в ``request_music``; ``name`` — имя для фраз и логов; ``route`` — путь, который он играет.

    Имя: ``stems`` — основы (начало слова речи). ``cores`` — «ядро»: устойчивая середина названия, переживающая
    искажение STT дальше основ («виндарда», «наррендарда», «нарен дарда» — ``ндард``); ищется внутри слова и на стыке
    двух соседних слов. ``lookalikes`` — начала слов, где ядро встречается случайно («леонардо» содержит ``нардо``):
    такие слова движком не считаются. Имя называет движок всегда.

    Слова движка: ``name_words`` — слова, которые называют движок, как имя, при любом пути просьбы (решение Шифу 27.10,
    #4090 D: «на синтезаторе» = «на Ренардо» и для инструментала — «сгенерируй трек на синтезаторе» играет синт
    бесплатно); ``words`` — слова по смыслу («вживую», «живьём»): называют движок трека, только пока просьба не
    называет другой путь («спой», «сгенерируй», «своим голосом», «новую», «сочини», ``SourceAsk.asks_path``):
    «сгенерируй трек вживую» — все пути открыты. Оба набора — ТОЧНЫЕ слова (не основы): «синт» как основа зацепила бы
    «синтвейв» и «синти-поп». Запись из двух слов — эти слова подряд: «на синте» (голое «синт» — часть «синт вейв»,
    «синт-поп», «синт бас», нужен предлог). Значение записи — слова, после которых она движок не называет («на
    синт» перед «вейв»: составной стиль). В просьбе спеть все слова движка — маркер живого пения
    (``source.sing_markers``: «спой на синтезаторе» — робот поёт сам под синт, вилка Шифу 27.10).

    ``lead_words`` (#6949) — слова по смыслу, что называют движок только ПЕРЕД своими словами: «живой» перед «сет».
    В место движка входит одно слово: «сет» — слово заказа, а «живой» перед любым другим словом — не движок
    («живой звук»)."""

    key: str
    name: str
    stems: Tuple[str, ...]
    route: str
    cores: Tuple[str, ...] = ()
    lookalikes: Tuple[str, ...] = ()
    words: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    name_words: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    lead_words: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)


#: Вторые половины составных стилей («синт вейв», «синт-поп», «синт бас»): запись «на синт» перед ними — стиль, а не
#: путь синтеза (:attr:`MusicEngine.name_words`). Точные слова: «на синт баса» («добавь на синт баса») — не стиль.
SYNTH_STYLE_TAILS: Tuple[str, ...] = ("вейв", "вейве", "вэйв", "вэйве", "поп", "бас")
#: Синтез по имени приёма (#6949): диджей пишет музыку кодом на глазах — «живой код», «лайвкод», «живой режим»;
#: «лайф» — так STT слышит «лайв». Слова по смыслу, как «вживую» (:attr:`MusicEngine.words`).
LIVE_CODE_WORDS: Tuple[str, ...] = (
    "живой код", "живого кода", "живому коду", "живым кодом", "живом коде",
    "живой режим", "живого режима", "живому режиму", "живым режимом", "живом режиме",
    "лайвкод", "лайвкода", "лайвкоду", "лайвкодом", "лайвкоде", "лайвкодинг", "лайвкодинга", "лайвкодингом",
    "лайв код", "лайв кода", "лайв коду", "лайв кодом", "лайв коде", "лайв кодинг", "лайв кодинга", "лайв кодингом",
    "лайфкод", "лайфкода", "лайфкодом", "лайф код", "лайф кода", "лайф кодом", "лайф кодинг",
    "livecoding", "live code", "live coding")
#: Формы слова «сет», перед которыми «лайв» и «live» — способ играть (:attr:`MusicEngine.lead_words`).
_LIVE_SET_FORMS: Tuple[str, ...] = (
    "сет", "сета", "сету", "сетом", "сете", "сеты", "сетов", "сэт", "сэта", "сэтом", "set",
)

#: Единственная таблица движков (ADR-0148: слот решает код, не регекс в промпте): путь синтеза зовут и по имени
#: «Ренардо», и по смыслу. Основы, ядра и слова — строчные, без «ё». Основа сверяется с началом слова речи и с парой
#: соседних слов, склеенных («ре нардо»); ядро — с любым местом слова и со стыком пары («нарен дарда»). Искажения —
#: живые прогоны 23.10 (Yandex STT: «на ренардо» → «на индардо», «нарен дарда», «наррендарда», «виндарда»), 27.10
#: («на рем дарда» → ядро ``мдард``, #4070) и вариации написания; новый вариант — строка сюда. Слово-двойник
#: («леонардо», «нардов» — множ. число нард) — в ``lookalikes``, а не в код.
#: Слова движка (#4070, предложение Шифу 27.10: STT коверкает «Ренардо», а «играй сам, синтезом» человек говорит
#: словами): «синтезатор» во всех падежах (ед. число), «на синт/синте/синту», «под синт», «синтом» — слово движка
#: (``name_words``, как имя, решение Шифу 27.10 17:07 UTC, #4090 D: «сгенерируй трек на синтезаторе» — синт ближайшим стилем,
#: бесплатно, без генерации KIE); «вживую», «живьём», «живым кодом», «лайвкодом» (:data:`LIVE_CODE_WORDS`) — по
#: смыслу (``words``): называют движок трека, только пока просьба не называет другой путь: «сгенерируй трек
#: вживую» — все пути открыты. «Живой сет», «лайв-сет» — тоже синтез, но «живой» здесь только перед «сет»
#: (``lead_words``, #6949): само «сет» — слово заказа.
#: Вилка Шифу 27.10 (2×2, :data:`MUSIC_FORK`, отказа «движок так не играет» нет): названный синт без пения — синтез
#: (жанр, который синт не играет, — ближайшим стилем :data:`GEN_BRIDGE_STYLES`); с пением («спой вживую», «спой на
#: синтезаторе», «сгенерируй песню на Ренардо») — живое пение робота (``perform`` под синт-подложку, #4079: путь пения
#: решает ``source.sing_markers`` по этой таблице и :data:`SING_ROUTE_MARKERS`). Нет в таблице намеренно: стили («синтвейв»,
#: «синти-поп», «synthwave» — слова стиля, ``STYLE_WORDS``; «на синт вейв» — ``SYNTH_STYLE_TAILS``), «синты»/«синтов»
#: (множ. число — «добавь синты» правка тембра, не путь), «синтезаторный» (прилагательное — окраска звука), «синтез»
#: («синтез речи»), «живой звук»/«живая музыка» (человек просит настоящие инструменты — обратное синтезу). Отрицание
#: и тема (ревью #4071 круг 2 NIT-1) движок не называют — ни словами, ни именем: :data:`ENGINE_NEGATIONS`,
#: :data:`ENGINE_TOPIC_LEADS`.
MUSIC_ENGINES: Mapping[str, MusicEngine] = {
    "synth": MusicEngine("synth", "синтез", (
        "ренард", "рэнард", "рейнард", "рэйнард", "реинард", "рендард", "ринард", "индард", "инард",
        "renard", "reynard", "rainard"), "synth", cores=("ндард", "нардо", "мдард"),
        lookalikes=("леонард", "лионард", "бернард", "нардов", "нардом"),
        name_words={"синтезатор": (), "синтезатора": (), "синтезатору": (), "синтезатором": (), "синтезаторе": (),
                    "на синт": SYNTH_STYLE_TAILS, "под синт": SYNTH_STYLE_TAILS, "на синте": (), "на синту": (),
                    "синтом": ()},
        words={"вживую": (), "в живую": ("очередь",), "живьем": (), **dict.fromkeys(LIVE_CODE_WORDS, ())},
        lead_words={"живой": ("сет", "сэт", "диджейский"), "живого": ("сета", "сэта", "диджейского"),
                    "живым": ("сетом", "сэтом", "диджейским"), "живом": ("сете", "сэте", "диджейском"),
                    "живые": ("сеты", "сэты"), "живых": ("сетов", "сэтов"),
                    "лайв": _LIVE_SET_FORMS, "лайф": _LIVE_SET_FORMS, "live": _LIVE_SET_FORMS}),
}
#: Слово движка после отрицания — не просьба к синтезу, а наоборот: «сгенерируй песню не на синтезаторе», «без
#: синтезатора», «но не вживую»; отрицание может стоять через предлог или глагол пения
#: (:data:`ENGINE_NEGATION_BRIDGES`, :data:`SING_VERBS`: «не на синтезаторе», «а не пой вживую»). После вводов темы
#: (:data:`ENGINE_TOPIC_LEADS`) — тема песни, а не движок: «сгенерируй песню про синтезатор», «про Ренардо»,
#: «о синтезаторе». Строчные, без «ё».
ENGINE_NEGATIONS: Tuple[str, ...] = ("не", "без")
ENGINE_NEGATION_BRIDGES: Tuple[str, ...] = ("на", "под")
ENGINE_TOPIC_LEADS: Tuple[str, ...] = ("про", "о", "об", "обо")
#: Значение слота ``engine`` «движок не назван»: путь решает код по ``SOURCE_WEIGHTS``.
ENGINE_AUTO = "auto"


@dataclass(frozen=True)
class TrackEdit:
    """Правка ИГРАЮЩЕГО трека (#4029, ADR-0148): слова человека и что правка меняет у своего синт-трека на ходу.

    ``group`` — вид правки (``tempo``/``bass``/``timbre``/``layers``/``develop``): встречные виды одной оси —
    :data:`EDIT_OPPOSED_GROUPS`, ``develop`` — играть дальше: как есть или, с ``vary``, сразу следующей вариацией темы
    («развивай»; сама она пришла бы через фразу-другую). Любой вид в словах — просьба правит играющее, и
    движок она наследует (``source.ask_tweak`` → ``settle_engine``: «ускорь» под синтезом — синтез). ``words`` — записи
    речи: одно слово — основа (начало слова речи;
    только сравнительные формы: «медленную» — не правка, «медленнее» — правка), несколько — слова речи подряд, точно
    («в том же духе», «меньше баса»). ``tempo`` — множитель темпа (1 — темп тот же), ``timbre`` — семья тембров стиля
    (ключ ``Style.timbres``; :data:`EDIT_NEXT_TIMBRE` — следующая по кругу; «» — та же), ``bass_db`` — сдвиг уровня
    баса, дБ. ``done`` — что сделано, ``limit`` — правка упёрлась в предел и звук не изменился: слова фразы исхода
    (``track_edit.edit_text``; ``{bpm}`` — темп после правки).

    ``about`` — предмет правки, слова целиком (бас — :data:`EDIT_BASS_FORMS`). Он есть — ``words`` лишь направление
    («добавь», «поменьше», «слишком много»), и правка засчитывается, только когда предмет и направление стоят в одной
    части реплики: «баса» одно направления не несёт (ревью PR #4116: «басы потише», «басов поменьше» давали +3 дБ).
    ``lead`` — повелительное, которым начинается часть реплики («ускорь там, а то мы засыпаем», n506 28.10): под
    играющей музыкой это просьба правки при любом продолжении, тема и «вся реплика — правка» не нужны (повелительное
    называет только скорость; другого владельца слов — речь, движение — хост отсекает раньше,
    ``rob_box_dialog.knowledge.EDIT_OTHER_OWNER_STEMS``).
    ``bare`` — слово правки само называет играющую музыку, когда вся реплика — правка («Робот, ускорь», «сделай
    потяжелее»: под музыкой темп и жёсткость — её, ``rob_box_dialog.knowledge.MUSIC_AMBIGUOUS_STEMS``); без ``bare``
    часть реплики должна назвать играющее (:data:`EDIT_TOPIC`): «мрачнее», «теплее», «продолжай» бывают про лицо,
    свет, комнату и рассказ.
    ``move``, ``layer`` — ход со слоем (группа ``layers``, #6949 Ж5): ключи :data:`LAYER_MOVES` и :data:`LAYERS`
    («» — все слои: «верни всё»). ``words`` у них пусто: глагол и слой читает закрытая грамматика ``layer_words``."""

    group: str
    words: Tuple[str, ...]
    tempo: float = 1.0
    timbre: str = ""
    bass_db: float = 0.0
    done: str = ""
    limit: str = ""
    about: Tuple[str, ...] = ()
    bare: bool = False
    lead: Tuple[str, ...] = ()
    move: str = ""
    layer: str = ""
    vary: bool = False


@dataclass(frozen=True)
class EditTopicWords:
    """Правка — про ИГРАЮЩУЮ музыку (#4029, ревью PR #4116; закрытая грамматика, ADR-0148 п.2). Слова правки бывают и
    про другое: «иди быстрее к двери», «сделай лицо мрачнее», «в комнате стало теплее», «продолжай рассказывать», «это
    тот же трек?». Путь хода «правка играющего» (``track_edit.edit_route``) код решает только по правке, чья часть
    реплики называет играющее — ``stems`` (основы: «трек», «музык», «атмосфер») или ``forms`` (слова целиком: «бит» —
    не «битва», «темп» — не «температура», бас — :data:`EDIT_BASS_FORMS`), — или по реплике, где кроме правки только
    обращение (``address``) и служебные слова (``fillers``), — для правок с ``TrackEdit.bare``. Вопрос — не просьба:
    первое слово после обращения и ``lead_skip`` — из ``question_leads`` или в реплике частица ``question_particles``
    («это тот же трек?»). Строчные, без «ё»."""

    stems: Tuple[str, ...]
    forms: Tuple[str, ...]
    address: Tuple[str, ...]
    fillers: Tuple[str, ...]
    lead_skip: Tuple[str, ...]
    question_leads: Tuple[str, ...]
    question_particles: Tuple[str, ...]


@dataclass(frozen=True)
class Layer:
    """Слой играющего трека, который человек называет словом (#6949 Ж5): «убери бас», «оставь одни барабаны», «верни
    мелодию». ``roles`` — роли модели (:data:`ROLES`). Слова целиком, строчные, без «ё»; запись из нескольких слов —
    слова подряд, длинная побеждает короткую («бас бочку» — не «бас»): ``forms`` — дополнение хода («убери бочку»,
    «без бочки», «только бочка»), ``joined`` — творительный после «с» («бас с бочкой»), ``some`` — «убери баса»:
    убавить, а не убрать (правка ``less_bass``), ``tune`` — слово называет и целую музыку: «выключи мелодию», «включи
    ритм», «верни мелодию из Титаника» — не про слой. ``whom``, ``of`` — винительный и родительный для фраз исхода
    (:data:`LAYER_MOVES`)."""

    roles: Tuple[str, ...]
    whom: str
    of: str
    forms: Tuple[str, ...]
    joined: Tuple[str, ...] = ()
    some: Tuple[str, ...] = ()
    tune: Tuple[str, ...] = ()


@dataclass(frozen=True)
class LayerMove:
    """Ход со слоем: ``kind`` — имя вида правки, ``done`` — что сделано, ``limit`` — звук и так такой; ``{layer}`` —
    ключ слоя, ``{whom}``/``{of}`` — слои хода словами («бас и барабаны»)."""

    kind: str
    done: str
    limit: str


#: Слои, которые убирают и возвращают словами (#6949 Ж5 шаг 3, единственная таблица). «Барабаны» — вся ритм-секция
#: вместе с лупом и psr-слоем: оставить их одни — оставить ритм. ``fx`` (подъёмы и удары на стыках) ни в один слой не
#: входит. Нет в таблице намеренно: «бит» и «музыка» — это весь трек («выключи бит» — стоп), «тарелки», «фон»,
#: «подложка», «вокал», «соло» — слова не про один слой трека. Новое слово — строка сюда.
LAYERS: Mapping[str, Layer] = {
    "bass": Layer(
        ("bass",), "бас", "баса",
        ("бас", "баса", "басы", "басов", "басок", "басуха", "басуху", "бас гитара", "бас гитару", "бас гитары",
         "басовая линия", "басовую линию", "басовая партия", "басовую партию", "линию баса", "партию баса",
         "дорожку баса", "слой баса", "звук баса"),
        ("басом", "басами", "басухой"), some=("баса", "басов")),
    "drums": Layer(
        ("kick", "hats", "clap", "perc", "toms", "loop", "sample"), "барабаны", "барабанов",
        ("барабаны", "барабанов", "барабан", "барабана", "ударные", "ударных", "ударная", "ударную", "ударка", "ударку",
         "ударки", "ритм", "ритма", "ритм секция", "ритм секцию", "ритм секции"),
        ("барабанами", "барабаном", "ударными", "ударкой", "ритмом", "ритм секцией"), tune=("ритм", "ритма")),
    "kick": Layer(
        ("kick",), "бочку", "бочки",
        ("бочка", "бочку", "бочки", "бочек", "кик", "кика", "кики", "бас бочка", "бас бочку", "бас бочки",
         "бас барабан", "бас барабана"),
        ("бочкой", "бочками", "киком", "бас бочкой", "бас барабаном")),
    "hats": Layer(
        ("hats",), "хэты", "хэтов",
        tuple(f"{hi}{hat}" for hi in ("", "хай", "хай ")
              for hat in ("хэт", "хэта", "хэты", "хэтов", "хет", "хета", "хеты", "хетов")),
        tuple(f"{hi}{hat}" for hi in ("", "хай", "хай ") for hat in ("хэтом", "хэтами", "хетом", "хетами"))),
    "melody": Layer(
        ("lead",), "мелодию", "мелодии",
        ("мелодия", "мелодию", "мелодии", "мелодий", "лид", "лида", "мелодическую линию"), ("мелодией", "лидом"),
        tune=("мелодия", "мелодию", "мелодии", "мелодий")),
    "chords": Layer(
        ("pad",), "аккорды", "аккордов",
        ("аккорды", "аккордов", "аккорд", "аккорда", "пэд", "пэды", "пэдов", "пэда", "пад", "пады", "падов", "пада",
         "гармония", "гармонию", "гармонии"),
        ("аккордами", "пэдом", "пэдами", "падом", "падами", "гармонией")),
}
#: Ходы со слоями: виды правки ``no_bass``, ``only_bass``, ``bass_back`` и фразы их исхода.
LAYER_MOVES: Mapping[str, LayerMove] = {
    "out": LayerMove("no_{layer}", "убрал {whom}", "{of} и так не слышно"),
    "only": LayerMove("only_{layer}", "оставил только {whom}", "кроме {of} и так ничего не слышно"),
    "back": LayerMove("{layer}_back", "вернул {whom}", "{whom} я и не убирал"),
}
#: Вернуть все слои («верни всё»): вид правки и фразы исхода.
LAYER_ALL_BACK = LayerMove("all_back", "вернул всё", "ничего и не убирал — играет всё")
#: Слоя нет в треке; вернувшийся слой по форме ещё молчит (или до конца трека уже не вступит).
LAYER_MISSING = "{of} в этом треке нет"
LAYER_ENTERS = "услышишь через {bars}"
LAYER_ENTERS_NEVER = "до конца этого трека уже не услышишь"
#: Роли, чей рисунок продлевается там, где форма их не заказала: «оставь одни барабаны» в брейке — барабаны, а не
#: тишина (``layers.with_layers``). Рисунок переносится кусками по :data:`LAYER_HOLD_BARS` тактов — это шаг секций.
LAYER_HOLD_ROLES: Tuple[str, ...] = ("kick", "hats", "clap", "bass", "pad", "lead")
LAYER_HOLD_BARS = 4


def _layer_edits() -> Dict[str, TrackEdit]:
    """Виды правки ходов со слоями: по одному на слой и ход, плюс «верни всё»."""
    out = {}
    for name, layer in LAYERS.items():
        for move, spec in LAYER_MOVES.items():
            words = {"whom": layer.whom, "of": layer.of}
            out[spec.kind.format(layer=name)] = TrackEdit(
                "layers", (), done=spec.done.format(**words), limit=spec.limit.format(**words), bare=True, move=move,
                layer=name)
    every = LAYER_ALL_BACK
    out[every.kind] = TrackEdit("layers", (), done=every.done, limit=every.limit, bare=True, move="back")
    return out


#: Семья тембров «следующая по кругу» (``Style.timbres``): «смени тембр» не называет, какой.
EDIT_NEXT_TIMBRE = "next"
#: Шаг темпа одной правки (×; «медленнее» — деление): 138 → 149 BPM. Предел — :data:`BPM_RANGE`.
EDIT_TEMPO_STEP = 1.08
#: Пределы суммарного сдвига уровня баса правками одного трека, дБ (выше — ещё и потолок ``amp`` роли).
EDIT_BASS_DB_RANGE: Tuple[float, float] = (-9.0, 6.0)
#: Слово «бас» в речи — формы целиком (основа «бас» открыла бы «басню», «баскетбол», «бассейн»): предмет правок баса
#: (``TrackEdit.about``) и тема правки (:data:`EDIT_TOPIC`).
EDIT_BASS_FORMS: Tuple[str, ...] = ("бас", "баса", "басу", "басы", "басов", "басом", "басам", "басами", "басах")
#: «Развивай тему», «развей эту тему дальше» — о чём просьба развивать; записями целиком: одно слово «тема» музыку не
#: называет («сменим тему»), и вся реплика из такой записи — правка (``TrackEdit.bare``).
_VARY_VERBS: Tuple[str, ...] = ("развивай", "развивайте", "развей", "развейте", "развить", "развивать",
                                "продолжай развивать", "продолжайте развивать")
_VARY_OBJECTS: Tuple[str, ...] = ("тему", "эту тему", "дальше", "тему дальше", "эту тему дальше")
_VARY_WORDS: Tuple[str, ...] = tuple(f"{verb} {what}" for verb in _VARY_VERBS for what in _VARY_OBJECTS)
#: Слова правки играющего (единственная таблица, ADR-0148; #4013, #4029): просьба меняет то, что звучит сейчас, а не
#: заказывает другое. Свой синт-трек (``request_music`` и бит выступления) правка меняет на ближайшем такте, без
#: остановки и без генерации (``engine.track_edit``); готовая запись, пьеса и сет — честный отказ кодом с предложением
#: (:data:`EDIT_REFUSALS`). Играющий движок правка не меняет (``source.settle_engine``: «ускорь» под синтезом правит
#: синтез, а не заказывает кавер). Остальное — другое произведение, исполнитель, тема, «другое», «включи музыку»,
#: «ещё», громкость — не правка: путь решает код заново (кэш и генерация остаются кандидатами). «Металл» и «тяжёлый
#: рок» — жанр, а не правка: здесь только сравнительные «тяжелее/потяжелее» и «металличнее/металлический» (кейс Шифу
#: 27.10: «сделай бит потяжелее, более металлический» посреди рэпа). Что правка — про играющую музыку, а не про
#: движение, лицо, свет или рассказ, решает :data:`EDIT_TOPIC` (``TrackEdit.bare``); направление баса — слово рядом с
#: «басом» (``TrackEdit.about``). Строчные, без «ё». Новое слово — строка сюда.
TRACK_EDITS: Mapping[str, TrackEdit] = {
    "faster": TrackEdit("tempo", ("ускор", "быстрее", "быстрей", "побыстрее", "побыстрей"), tempo=EDIT_TEMPO_STEP,
                        done="ускорил до {bpm} BPM", limit="быстрее уже некуда — {bpm} BPM", bare=True,
                        lead=("ускорь", "ускорьте", "ускоряй", "ускоряйте", "ускорить", "ускорять")),
    "slower": TrackEdit("tempo", ("замедл", "медленнее", "медленней", "помедленнее", "помедленней"),
                        tempo=1.0 / EDIT_TEMPO_STEP, done="замедлил до {bpm} BPM",
                        limit="медленнее уже некуда — {bpm} BPM", bare=True,
                        lead=("замедли", "замедлите", "замедляй", "замедляйте", "замедлить", "замедлять")),
    "heavier": TrackEdit("timbre", ("тяжелее", "тяжелей", "потяжел", "металличн", "металлическ", "жестче", "жестчей",
                                    "пожестче", "жирн", "пожирн", "резче", "порезче", "мощнее", "помощнее"),
                         timbre="hard", bass_db=2.0, done="сделал звук тяжелее",
                         limit="тяжелее этот бит уже не сделаю", bare=True),
    "darker": TrackEdit("timbre", ("мрачнее", "мрачней", "помрачнее", "помрачней", "темнее", "темней", "потемнее",
                                   "потемней"), timbre="dark", done="сделал звук мрачнее", limit="уже звучит мрачно"),
    "brighter": TrackEdit("timbre", ("светлее", "светлей", "посветлее", "посветлей", "звонче", "позвонче", "веселее",
                                     "повеселее"), timbre="bright", done="сделал звук светлее",
                          limit="уже звучит светло"),
    "softer": TrackEdit("timbre", ("мягче", "помягче", "теплее", "потеплее", "спокойнее", "поспокойнее", "спокойней",
                                   "поспокойней"), timbre="warm", done="сделал звук мягче",
                        limit="уже звучит мягко"),
    "other_timbre": TrackEdit("timbre", ("тембр",), timbre=EDIT_NEXT_TIMBRE, done="сменил тембр"),
    # бас: направление — слово рядом с «басом» в той же части реплики; «баса» одно — не правка (ревью PR #4116)
    "more_bass": TrackEdit("bass", ("добав", "прибав", "больше", "побольше", "громче", "погромче", "подним", "усил",
                                    "мало", "не хватает", "недостаточно"), about=EDIT_BASS_FORMS, bass_db=3.0,
                           done="добавил баса", limit="баса больше не добавить — он на пределе"),
    # «убери бас» целиком — ход со слоем (``no_bass``); сюда доходит «убери баса», «убери немного бас»
    "less_bass": TrackEdit("bass", ("меньше", "поменьше", "тише", "потише", "убав", "убери", "убрать", "убирай",
                                    "приглуш", "многовато", "перебор", "слишком много", "слишком громкий",
                                    "слишком громко"), about=EDIT_BASS_FORMS, bass_db=-3.0, done="убавил бас",
                           limit="бас уже на минимуме"),
    **_layer_edits(),
    # «развивается», «продолжает» — не просьба: только повелительные и инфинитив после них
    "vary": TrackEdit("develop", ("развивай", "развей", "развивать", "развить", "продолжай развивать",
                                  "продолжайте развивать", "разнообраз", "поразнообраз", *_VARY_WORDS),
                      vary=True, bare=True, done="развиваю тему дальше"),
    "develop": TrackEdit("develop", ("продолжай", "продолжи", "продолжать", "такой же", "такую же", "такое же",
                                     "такие же", "тот же", "том же", "таком же"), done="играю дальше эту тему"),
}
#: Виды правки (``TrackEdit.group``).
TRACK_EDIT_GROUPS: Tuple[str, ...] = ("tempo", "bass", "timbre", "layers", "develop")
#: Оси правки: два разных вида одной оси в одной части реплики — встречные («быстрее или медленнее», «добавь баса,
#: слишком много баса») — не правка: делать противоположное просьбе хуже, чем ничего.
EDIT_OPPOSED_GROUPS: Tuple[str, ...] = ("tempo", "bass")
#: Отрицание раньше слова правки в той же части реплики: «не быстрее, а громче», «не надо больше баса», «не добавляй
#: баса» — не правка. Запись, что начинается с него («не хватает баса»), — сама правка.
EDIT_NEGATIONS: Tuple[str, ...] = ("не",)
#: Повелительные совершенного вида, перед которыми «не» — не отрицание, а оговорка STT (М9 03.11 n504: «...и не добавь
#: баса пожирнее» вместо «и добавь баса» — бас и «пожирнее» снялись, ``edit_music`` ничего не сделал). Запрет по-русски
#: — несовершенный вид («не добавляй», «не ускоряй», «не делай»): он в этом списке не стоит и правку снимает, как раньше.
EDIT_NEGATION_SLIP_VERBS: Tuple[str, ...] = (
    "добавь", "добавьте", "прибавь", "прибавьте", "ускорь", "ускорьте", "замедли", "замедлите", "сделай", "сделайте",
    "подними", "поднимите", "усиль", "усильте", "убавь", "убавьте", "убери", "уберите", "приглуши", "приглушите",
    "верни", "верните", "оставь", "оставьте")
#: Слова слоёв (:data:`LAYERS`), что называют играющую музыку: «барабаны потяжелее» — правка, а не ремонт.
_LAYER_TOPIC_FORMS: Tuple[str, ...] = tuple(dict.fromkeys(
    word for layer in LAYERS.values() for word in layer.forms if " " not in word))
#: Правка — про играющую музыку (:class:`EditTopicWords`, ревью PR #4116).
EDIT_TOPIC = EditTopicWords(
    stems=("музык", "музон", "трек", "мелоди", "ритм", "звук", "звуч", "атмосфер", "подложк", "аранжир", "саунд"),
    forms=("бит", "бита", "биту", "битом", "бите", "биты", "битов", "темп", "темпа", "темпу", "темпом", "темпе",
           *EDIT_BASS_FORMS, *_LAYER_TOPIC_FORMS),
    address=("робот", "роботы", "робота", "роботик", "робби"),
    fillers=("сделай", "сделайте", "давай", "давайте", "ка", "а", "и", "но", "ну", "вот", "так", "еще", "чуть",
             "немного", "немножко", "слегка", "капельку", "более", "можно", "можешь", "пожалуйста", "его", "ее", "бы",
             "по", "очень", "сильно", "намного", "гораздо", "надо", "нужно", "теперь", "сейчас"),
    lead_skip=("а", "и", "ну", "вот", "слушай"),
    question_leads=("это", "что", "кто", "где", "куда", "откуда", "как", "какой", "какая", "какое", "какие", "каким",
                    "почему", "зачем", "сколько", "когда", "разве", "неужели"),
    question_particles=("ли",),
)
#: Слова ходов со слоями (#6949 Ж5 шаг 3; закрытая грамматика, ADR-0148 п.2): вид слова → записи. Глагол и слой стоят
#: порознь («бас и барабаны убери, а мелодию верни», «убери всё, кроме барабанов»), поэтому таблица — слова, а не
#: готовые фразы; что с чем связано, решает ``layer_words``. Слова целиком, запись из нескольких слов — подряд, длинная
#: побеждает; слово вне таблиц — чужое: дальше него дополнение глагола не идёт. Строчные, без «ё»; знаки «. ! ? ;»
#: кончают предложение, остальные отделяют его части. Новое слово — строка сюда.
LAYER_SPEECH: Mapping[str, Tuple[str, ...]] = {
    # глаголы хода: убрать, выключить, вернуть, оставить, добавить, включить, играть
    "out": ("убери", "уберите", "убирай", "убирайте", "убрать", "убирать", "уберем", "убираем", "удали", "удалите",
            "удалить", "вырежи", "вырежьте", "вырезать", "срежь", "срежьте", "срезать", "отруби", "отрубите",
            "отрубить"),
    "off": ("выключи", "выключите", "выключай", "выключить", "отключи", "отключите", "отключай", "отключить", "выруби",
            "вырубите", "вырубай", "вырубить", "заглуши", "заглушите", "заглушить", "глуши", "замьють", "замьютить"),
    "back": ("верни", "верните", "вернуть", "возвращай", "возвращайте", "возвращать", "вернем", "возвращаем"),
    "keep": ("оставь", "оставьте", "оставляй", "оставляйте", "оставить", "оставим", "оставляем"),
    "add": ("добавь", "добавьте", "добавляй", "добавить", "добавим"),
    "play": ("включи", "включите", "включай", "включить", "вруби", "врубите", "врубай", "врубить", "запусти",
             "запустите", "запустить", "подключи", "подключите", "подключить", "дай", "дайте"),
    "run": ("играй", "играйте", "играть", "сыграй", "сыграйте", "продолжай", "продолжайте", "продолжим", "послушать",
            "послушаем"),
    # что с дополнением: «только барабаны», «без баса», «кроме бочки», «остальное», «не нужны», «обратно»
    "only": ("только", "лишь", "один", "одни", "одна", "одну", "исключительно", "чисто"),
    "without": ("без",),
    "but": ("кроме", "помимо", "за исключением", "только не"),
    "all": ("все", "остальное", "остальные", "все остальное", "все остальные", "весь трек", "весь бит", "всю музыку"),
    "music": ("музыку", "музыка", "музыки", "бит", "трек"),
    "needless": ("не нужен", "не нужны", "не нужна", "не хочу", "не хотим", "больше не нужен", "больше не нужны",
                 "больше не нужна", "больше не хочу", "хватит"),
    # после «убери бас» — просьба не трогать («убери бас, барабаны не надо»), одна — слой не нужен («баса не надо»)
    "unasked": ("не надо", "не нужно", "больше не надо", "больше не нужно"),
    "backward": ("обратно", "назад", "снова", "опять", "как было", "как был", "как раньше", "на место",
                 "на свое место"),
    "not": ("не", "больше не"),
    "and": ("и", "да", "плюс", "тоже", "также", "а также", "а еще", "и еще", "но и", "вместе с"),
    # границы частей: «убери бас, а барабаны оставь»; «пусть/чтобы» открывают желаемое: «чтобы остались одни барабаны»,
    # и только там «играют», «остались» — просьба
    "turn": ("а", "но", "зато"),
    "next": ("потом", "затем"),
    "wish": ("пусть", "пускай", "чтобы", "чтоб", "что бы"),
    "be": ("были", "был", "была", "было", "быть", "будут", "будет", "играют", "играет", "играли", "играл", "играла",
           "играло", "звучат", "звучит", "звучали", "звучал", "звучала", "вернутся", "вернется", "вернулись",
           "вернулся", "вернулась", "слышно"),
    "stay": ("останутся", "останется", "остались", "остался", "осталась", "осталось"),
    # громкость слоя, а не слой: «оставь бас погромче», «убери барабаны потише»; «немного» — убавить, а не убрать
    "loud": ("громче", "погромче", "тише", "потише", "больше", "побольше", "меньше", "поменьше", "сильнее",
             "посильнее", "слабее", "послабее", "громкость"),
    "degree": ("чуть", "чуток", "немного", "немножко", "слегка", "капельку"),
    # «эту мелодию» — что играет целиком, а не слой трека
    "pointer": ("этот", "эту", "эти", "эта", "этого", "этих", "тот", "ту", "те", "свой", "свою", "свои", "твой", "твою",
                "твои"),
    # предлог рядом со слоем: «мелодию из Титаника» — чужая мелодия, «верни бас под барабаны» — вернуть один бас
    "of": ("с", "со", "к", "ко", "под", "за", "из", "от", "у", "про", "о", "об"),
    "spare": ("мне", "нам", "я", "мы", "ты", "вы", "пока", "тут", "там", "здесь", "хочу", "хотим", "хочется",
              "хотелось", "попробуй", "попробуйте", "попробуем", "предлагаю", "может", "лучше", "хорошо", "совсем",
              "полностью", "вообще", "целиком", "просто", "сразу", "быстро", "срочно", "уже", "наконец", "дальше",
              "весь", "всю", "сначала", "мол", "типа", "короче", "нафиг", "нахрен", "нахер", "нахуй", "на фиг",
              "на хрен", "на хер", "на хуй", "к черту", "к чертям", "блин", "бля", "блядь", "будь добр", "будьте добры",
              "если можно", "если можешь", "не мог бы", "не могла бы", "не могли бы", "не только", "все таки", "все же",
              "все равно", "инструмент", "инструменты", "инструментов", "слой", "слои", "слоев", "дорожку", "дорожки",
              "дорожек", "партию", "партии", "линию", "линии", "звук", "звуки", "из трека", "в треке", "из музыки",
              "в музыке", "из песни", "в песне", "из микса", "в миксе", "из бита", "в бите"),
}
#: Слова, что называют ДРУГУЮ музыку (точные слова речи; дефис делит слово: «что-нибудь» — «что», «нибудь»): со словом
#: правки рядом это заказ нового трека, а не правка играющего — «поставь что-нибудь помрачнее», «включи другую,
#: побыстрее». «Сыграй» не здесь: «сыграй побыстрее» — правка.
EDIT_NEW_ORDER_OBJECTS: Tuple[str, ...] = (
    "другое", "другую", "другой", "другие", "новое", "новую", "новый", "новые", "нибудь")
#: Глаголы «включить музыку» (#4173, n607 28.10 «помягче поставь спокойно…» под диджей-сетом заказало новый трек и
#: убило сет): сам по себе глагол - заказ нового; вплотную к слову правки («помягче поставь», «поставь потяжелее»,
#: «включи побыстрее») - просьба править играющее: глагол называет играющую музыку (``track_edit._plays_edit``). Между
#: ними - только обращение и служебные слова (:data:`EDIT_TOPIC` ``address``/``fillers``): «поставь джаз помягче» -
#: заказ джаза. Слово из :data:`EDIT_NEW_ORDER_OBJECTS` рядом с глаголом - заказ нового при любом порядке слов.
EDIT_PLAY_VERBS: Tuple[str, ...] = ("включи", "включите", "поставь", "поставьте", "заведи", "вруби", "врубай")
#: Все слова заказа нового (глаголы + названия другого): для кода, которому важно только наличие.
EDIT_NEW_ORDER_WORDS: Tuple[str, ...] = EDIT_PLAY_VERBS + EDIT_NEW_ORDER_OBJECTS
#: Честный отказ правки кодом (#4029, ADR-0148): что играет и почему так не изменить — и что можно вместо, а не платная
#: генерация молча. Ключ — вид играющего (``track_edit.EditTarget.kind``) или причина.
EDIT_REFUSALS: Mapping[str, str] = {
    "none": "Сейчас ничего не играет — менять нечего.",
    "file": ("Это готовая запись — её темп и звук на ходу не изменю. Могу сделать музыку громче или тише или сыграть "
             "свой бит в таком духе."),
    "piece": "Пьесу по нотам на ходу не переделываю. Могу сделать её громче или тише.",
    "set": "Это диджей-сет — его треки на ходу не правлю. Могу сделать громче или тише или поставить новый сет.",
    "other": "Этот трек на ходу не изменю. Могу сделать его громче или тише.",
    "unknown": ("Не понял, что поменять: быстрее, медленнее, тяжелее, мрачнее, светлее, мягче, басов больше — или "
                "убрать что-то одно: бас, барабаны, мелодию?"),
    # ход со слоем оставил бы тишину: музыка играет как играла
    "last_layer": "Тогда останется тишина. Скажи «верни всё» или «стоп».",
    "backing_tempo": "Под выступление темп не меняю — куплеты собьются с такта.",
    "failed": "Не получилось поменять музыку — играет как было.",
    # смена настроения сета (:data:`SET_VIBES`) не заиграла: новый сет мог снять идущий, «играет как было» — не факт
    "set_vibe_failed": "Не получилось сменить настроение сета.",
}


@dataclass(frozen=True)
class SetVibe:
    """Настроение диджей-сета по правке (#4173): ``style`` — стиль сета (ключ :data:`STYLES`), в котором сет идёт
    дальше; ``done`` — что сделано (фраза исхода, ``track_edit.edit_text``), ``limit`` — сет уже в этом стиле."""

    style: str
    done: str
    limit: str


#: Правка настроения под диджей-сетом (#4173, марафон-4 n607 «помягче, поставь спокойное» под сетом — честный отказ, а
#: Шифу ждёт смену настроения). Треки сета на ходу не пересобираются, но сет меняет настроение сменой стиля: та же
#: тема и персона, остаток длины — в стиле отсюда (``dj_set`` start посреди сета, #3400; решает код —
#: ``track_edit.plan_edit``, а не модель). Вид правки не в таблице — честный отказ ``EDIT_REFUSALS["set"]``.
#: Причина «генерации нет» у смены настроения сета (``source.gen_block``, ``source.REASON_WORDS``): платную генерацию
#: она не заказывает (решение 29.10, иначе каждый прогон n607 марафона — деньги) — кэш стиля, иначе сет синтезом.
SET_VIBE_NO_GEN = "set_vibe"
SET_VIBES: Mapping[str, SetVibe] = {
    "softer": SetVibe("lofi", "сделал сет спокойнее — дальше лоуфай", "сет и так спокойный — играет лоуфай"),
    "heavier": SetVibe("rock", "сделал сет тяжелее — дальше рок", "сет и так тяжёлый — играет рок"),
}


@dataclass(frozen=True)
class RenderSide:
    """Слова одного способа играть (:data:`RENDER_SIDES`). ``one`` и ``many`` — слабые слова в единственном и
    множественном числе: «живой» и «готовые» говорят и о другом, им нужна опора рядом («трек», «режим», «дальше»);
    ``firm`` — называют способ сами («фанера»)."""

    one: Tuple[str, ...] = ()
    many: Tuple[str, ...] = ()
    firm: Tuple[str, ...] = ()


#: Способ играть (#6949, решение Шифу 24.12: «в начале говорим, что сейчас всё делаем вживую»): живым кодом (синтез),
#: готовыми записями (кэш и генерация) или вперемешку, через один.
RENDER_LIVE, RENDER_READY, RENDER_MIX = "live", "ready", "mix"
#: Слова способов: слово целиком, запись из нескольких слов — подряд; строчные, без «ё». Живой код называют ещё и слова
#: движка («вживую», «живой код», «на синтезаторе», :data:`MUSIC_ENGINES`) — они твёрдые и здесь не повторяются.
RENDER_SIDES: Mapping[str, RenderSide] = {
    RENDER_LIVE: RenderSide(
        one=("живой", "живого", "живому", "живым", "живом", "живое", "лайв", "лайвом", "live", "кодом"),
        many=("живые", "живых", "живыми")),
    RENDER_READY: RenderSide(
        one=("готовый", "готового", "готовому", "готовым", "готовом", "готовое", "готовую", "готовая", "готовой"),
        many=("готовые", "готовых", "готовыми", "записи", "записей", "записями"),
        firm=("фанера", "фанеру", "фанеры", "фанерой", "фанере", "фонограмма", "фонограмму", "фонограммы",
              "фонограммой", "фонограмме", "из кэша", "из кеша", "из библиотеки")),
    RENDER_MIX: RenderSide(
        one=("чередуй", "чередуйте", "чередовать", "чередуем", "чередуя", "вперемешку", "вперемежку", "через один",
             "через раз", "не только")),
}
#: Остальные слова реплики о способе играть (закрытая грамматика, ADR-0148 п.2, ``render_mode``): вид → записи, длинная
#: побеждает. Слово вне таблиц — чужое: реплика уже не только о способе. Новое слово — строка сюда.
RENDER_SPEECH: Mapping[str, Tuple[str, ...]] = {
    # отказ от того, что названо следом (нет следом — от названного раньше): «без готовых», «готовых хватит»
    "not": ("не",),
    "without": ("без", "ни", "никаких", "никакой", "никакого", "вместо"),
    "enough": ("хватит", "достаточно", "довольно", "выключи", "выключите", "отключи", "отключите", "убери", "уберите",
               "прекрати", "прекратите", "перестань", "перестаньте", "заканчивай", "заканчивайте", "кончай", "кончайте",
               "завязывай", "завязывайте", "не хочу", "не хотим", "больше не", "больше не хочу", "больше не хотим"),
    # отказ от того, что названо рядом с любой стороны: «вживую не надо», «не надо вживую»
    "tired": ("не надо", "не нужно", "не нужен", "не нужны", "больше не надо", "больше не нужно", "больше не нужен",
              "больше не нужны", "надоело", "надоели", "надоел", "достали"),
    "and": ("и", "плюс"),
    # «вживую или готовые», «сначала готовые, потом вживую» — не чередование
    "either": ("или", "либо", "сначала", "потом", "затем"),
    "turn": ("а", "но", "лучше", "зато"),
    "come": ("давай", "давайте"),
    # вежливая просьба с «не» — не отказ
    "please": ("можешь", "можете", "можно", "может", "хочу", "хотим", "хочется", "не можешь", "не можете", "не мог бы",
               "не могли бы", "не хочешь", "не хотите"),
    # надолго: режим, вечер, «всё», «дальше», «теперь», «верни»
    "regime": ("режим", "режиме", "режима", "режимом", "режиму"),
    "evening": ("сегодня", "весь вечер", "целый вечер", "весь день", "всю ночь", "до утра", "всегда", "постоянно",
                "отныне", "пока не скажу"),
    "total": ("все", "только", "полностью", "целиком", "все время"),
    "next": ("дальше", "далее", "следующий", "следующая", "следующую", "следующие", "следующее", "следующих",
             "продолжай", "продолжайте", "продолжаем", "продолжи", "продолжить", "до конца", "остальное", "остальные",
             "весь сет", "до конца сета"),
    "now": ("теперь", "сейчас"),
    "back": ("верни", "верните", "вернись", "вернуть", "вернуться", "возвращай", "возвращайся", "переключи",
             "переключись", "переключай", "переключайся", "переключить", "переключиться", "перейди", "переходи",
             "переходим", "перейти"),
    # глаголы: заказ трека, включение, игра (одному роботу и сообща)
    "order": ("сыграй", "сыграйте", "сыграть", "поставь", "поставьте", "поставить", "заведи", "заведите"),
    "switch": ("включи", "включите", "включай", "включайте", "включить", "вруби", "врубите", "врубай", "врубить",
               "запусти", "запустите", "запустить"),
    "play": ("играй", "играйте", "делай", "делайте", "ставь", "ставьте", "крути", "крутите", "работай"),
    "together": ("играем", "делаем", "работаем", "ставим", "играть", "делать", "ставить", "крутить", "работать"),
    "set": ("сет", "сета", "сету", "сетом", "сете", "сеты", "сэт", "сэта", "сэту", "сэтом", "сэте"),
    "music": ("музыка", "музыку", "музыки", "трек", "трека", "треку", "треком", "треке", "треки", "треков", "треками",
              "песня", "песню", "песни", "песен", "песнями", "композиция", "композицию", "композиции", "вещь", "вещи",
              "версия", "версию", "версии"),
    "you": ("ты", "вы"),
    # первым словом — обращение, дальше — чужое слово («ты диджей, играй всё вживую» — ещё и заказ сета)
    "caller": ("диджей", "ди джей", "dj"),
    "other": ("живой звук", "живого звука", "живым звуком", "живом звуке", "следующий сет", "новый сет"),
    # «мешай живое с готовым»: чередование дают две стороны, а не глагол («не мешай» — не о музыке)
    "spare": ("то", "на", "в", "к", "из", "с", "под", "половину", "пополам", "по очереди", "один", "одну", "больше",
              "да", "нет", "ага", "ок", "окей", "ладно", "эй", "слушай", "тогда", "роббокс", "робокс", "пусть",
              "пускай", "чтобы", "чтоб", "будет", "мешай", "мешать", "смешивай", "смешай", "миксуй", "миксовать",
              "микс", "совмещай", "совмещать", "сочетай", "сочетать", "комбинируй", "комбинировать"),
}
#: Сколько живёт способ, названный на вечер («сегодня всё вживую»), секунд: дальше робот играет как обычно.
RENDER_LASTS_S = 12 * 3600
#: Что робот говорит о смене способа (фраза исхода, а не слова модели): где сменился — на что.
RENDER_PHRASES: Mapping[str, Mapping[str, str]] = {
    # сета нет: новые заказы
    "all": {RENDER_LIVE: ("Хорошо, теперь играю вживую — и сеты, и отдельные заказы. Захочешь готовые — скажи «верни "
                          "готовые»."),
            RENDER_READY: "Хорошо, снова играю готовые треки.",
            RENDER_MIX: "Хорошо, в сетах буду чередовать: один трек готовый, один вживую."},
    # идёт сет: со следующего трека
    "set": {RENDER_LIVE: "Дальше играю вживую, со следующего трека.",
            RENDER_READY: "Дальше — готовые треки, со следующего.",
            RENDER_MIX: "Дальше чередую: один трек готовый, один вживую."},
    # следующий трек сета уже встал в очередь: он доиграет в прежнем способе
    "queued": {RENDER_LIVE: "Один трек уже на очереди, за ним играю вживую.",
               RENDER_READY: "Один трек уже на очереди, за ним — готовые.",
               RENDER_MIX: "Один трек уже на очереди, за ним чередую: один готовый, один вживую."},
    # идёт сет, а сказано про весь вечер
    "both": {RENDER_LIVE: "Хорошо, дальше всё вживую: и этот сет, и остальные заказы.",
             RENDER_READY: "Хорошо, дальше всё готовое: и этот сет, и остальные заказы.",
             RENDER_MIX: "Хорошо, дальше чередую и в этом сете, и в следующих: один трек готовый, один вживую."},
    "same": {RENDER_LIVE: "И так играю вживую.",
             RENDER_READY: "И так играю готовые треки.",
             RENDER_MIX: "И так чередую: один трек готовый, один вживую."},
    # сет начинается вперемешку
    "start": {RENDER_MIX: "Чередую: один трек готовый, один вживую."},
    # готовых под этот сет не нашлось, а генерации нет
    "no_ready": {RENDER_READY: "Готовых под этот сет нет — играю дальше вживую.",
                 RENDER_MIX: "Готовых под этот сет нет — играю дальше вживую."},
}

#: Слова просьбы «следующий трек» (#6949; закрытая грамматика, ADR-0148 п.2, ``next_track``): вид → записи. Слово вне
#: таблиц — чужое: реплика уже не только об этом. Слова целиком, строчные, без «ё». Новое слово — строка сюда.
NEXT_SPEECH: Mapping[str, Tuple[str, ...]] = {
    # сами по себе — уже просьба: «следующий», «давай следующую», «скипни»
    "next": ("следующий", "следующая", "следующую", "некст", "next", "скипни", "скипните", "скипай", "скипнуть",
             "скип"),
    # только вместе с треком: «поставь другую» — о чём угодно, «давай следующего» — о человеке
    "other": ("другой", "другую", "другая", "другого", "следующего", "следующему", "следующей"),
    # уйти с играющего: «переключи трек», «пропусти этот», «смени музыку»
    "leave": ("переключи", "переключите", "переключай", "переключить", "пропусти", "пропустите", "пропускай",
              "пропустить", "смени", "смените", "сменить", "меняй", "поменяй", "поменяйте", "поменять", "пролистни",
              "пролистай", "листай", "перелистни"),
    "track": ("трек", "трека", "треку", "трэк", "трэка", "трэку", "песня", "песню", "песни", "песне", "песенку",
              "композиция", "композицию", "композиции", "мелодия", "мелодию", "мелодии", "вещь"),
    # «поставь другую музыку» — не следующий трек того же сета
    "music": ("музыка", "музыку", "музыки"),
    "this": ("этот", "эту", "текущий", "текущую"),
    # без слова «трек» — о другом: «ты следующий», «перейди к следующей» (картине)
    "vague": ("я", "мы", "ты", "вы", "перейди", "переходи", "перейти"),
    # чем просят и почему: просьбы сами не дают
    "spare": ("включи", "включите", "включай", "включить", "поставь", "поставьте", "ставь", "поставить", "запусти",
              "запускай", "заводи", "заведи", "вруби", "врубай", "играй", "сыграй", "давай", "дай", "переключись",
              "переключайся", "на", "к", "этого", "эта", "этой", "надоел", "надоела", "надоело", "достал", "достала",
              "хватит", "скучно", "скучный", "скучная", "скорее", "быстрее", "роббокс", "диджей"),
}
#: «Вернись к сету», пока сет ждёт конца заказанной песни (#6949): вид → записи, правила те же. Просьба та же, что
#: «следующий трек»: песня снимается, сет играет дальше. Модель рассказывала, что сет вернётся сам, и не звала ничего
#: (прогон 26.12). Служебные слова и слова о песне («хватит этой песни, вернись к сету») — из :data:`NEXT_SPEECH`.
BACK_SPEECH: Mapping[str, Tuple[str, ...]] = {
    "back": ("верни", "верните", "вернуть", "вернись", "вернитесь", "вернемся", "вернуться", "возвращай", "возвращайся",
             "возвращаемся", "обратно", "назад", "продолжай", "продолжайте", "продолжи", "продолжим", "продолжаем",
             "продолжить", "дальше"),
    "set": ("сет", "сэт", "сета", "сэта", "сету", "сэту", "диджейский сет", "диджейскому сету", "вечеринку", "вечеринке",
            "дискотеку", "дискотеке"),
    "spare": ("ладно", "все", "окей", "ок", "поехали", "го", "в", "же", "сейчас", "свой", "своему", "наш", "нашему", "мой",
              "моему"),
}
#: Значение слота ``edit_music.change``: следующий трек сета. Не правка (:data:`TRACK_EDITS`): играющий трек не меняется.
NEXT_TRACK = "next_track"
#: Что робот говорит на «следующий трек» — по исходу (``rob_box_mcp_tools.engine.next_track``): входит на ближайшей
#: фразе; уже вступал сам; ещё собирается или пишется; играет последний; играет не сет; тишина.
NEXT_PHRASES: Mapping[str, str] = {
    "now": "Переключаю на следующий трек.",
    "coming": "Следующий трек уже вступает.",
    "building": "Следующий трек ещё готовится — включу сразу, как будет готов.",
    "last": "Это последний трек сета. Хочешь ещё — скажи «поставь сет».",
    "single": "Это один трек, а не сет: следующего за ним нет. Скажи, что поставить.",
    "silence": "Музыка сейчас не играет.",
}

#: Петь не просили — песня кэша ниже инструментала (добавка к ``asked``).
SOURCE_CACHE_SONG_PENALTY = -0.25
#: Трек кэша, игранный ближе этого, не «свежий» (признак ``fresh``).
GEN_FRESH_HOURS = 12
#: Оценка трека кэша (``generated_tracks.rating``): «нравится» / «не нравится» (ADR-0158 §2.5, PR-9). Меньше нуля — трек
#: не берётся в кандидаты пути (``source.py``), но остаётся на диске до квоты.
RATING_LIKE = 5
RATING_DISLIKE = -1
#: Квота диска под кэш генераций, МиБ (ADR-0158 §2.5, PR-9). Замер Sound Pi 23.12: 284 трека — 2049 МиБ (7.2 МиБ на
#: трек), на ``/data`` свободно 161 ГиБ. При прежних 2 ГиБ каждая новая песня удаляла бы давно не игранную; 8 ГиБ —
#: ~1100 треков.
GEN_LIBRARY_QUOTA_MB = 8192
#: Ожидание до звука у синтеза и кэша, секунд (признак ``wait_s``).
INSTANT_WAIT_S = 3.0
#: Режимы пути (ADR-0158 §2.8): ``synth`` — без генерации, ``generate`` — без синтеза.
SOURCE_MODES: Tuple[str, ...] = ("auto", "synth", "generate")


@dataclass(frozen=True)
class GenModel:
    """Цена и скорость модели генерации (замеры 13.10, ADR-0158 §1.3)."""

    credits_per_task: float      # кредитов за задачу (= 2 варианта трека)
    typical_s: float             # типичное время до success, секунд


#: Модели Suno через KIE — единственное место цены/скорости (перенесено из ``engine.gen.provider``, ADR-0158 PR-3).
GEN_MODELS: Mapping[str, GenModel] = {
    "V6": GenModel(credits_per_task=12.0, typical_s=51.0),
    "V6_MINI": GenModel(credits_per_task=12.0, typical_s=30.0),
}
DEFAULT_GEN_MODEL = "V6"

# ── Сет из генерации (ADR-0158 §2.7, решения Шифу В2/В4/В5; PR-8): ``engine.gen.gen_session`` ────────────────────
#: Не больше задач генерации на сет (В5): 10 задач × 2 варианта — с запасом на 10 треков.
GEN_SET_MAX_TASKS = 10
#: Первая задача сета, когда кэш не закрыл первый трек (играет мост), — быстрая модель; остальные — качество (В2).
GEN_SET_FIRST_MODEL, GEN_SET_MODEL = "V6_MINI", "V6"
#: Длина трека генерации в сете, секунд (ADR §2.7: 150 с, генерация ≤ 52 с — запас ≥ 100 с на заказ N+1).
GEN_SET_DURATION_S = 150
#: Кроссфейд файл ↔ файл и синтез → файл, секунд (решение Шифу 14.10: «трек заканчивается вровень, другой пусть будет
#: 1–2 сек этот кроссфейд»): огибающая синта ``loop`` (атака входящего, спад уходящего), без бит-матчинга (ADR §2.4).
#: Секунды, а не такты: темп кэша часто неизвестен (60 → такт 4 с, 4 такта = 16 с внахлёст — 14.10 из 90-с кавера
#: сольно звучало 72 с). Доли и такты из секунд считает ``render.audio.xfade_beats``.
GEN_XFADE_S = 1.5
#: Мост сета (В4), когда кэш пуст и первый трек ещё пишется: сильный стиль синтеза, ближайший жанру; нет в
#: таблице — :data:`DEFAULT_STYLE`. Правит Шифу.
GEN_BRIDGE_STYLES: Mapping[str, str] = {"rock": "breaks", "grunge": "breaks", "metal": "breaks", "blues": "breaks",
                                        "jazz": "synthwave", "lofi": "synthwave", "orchestral": "synthwave",
                                        "acoustic": "synthwave", "chanson": "synthwave"}

#: Сет «на N минут» набирает треки, пока плановая сумма не дойдёт до N минут минус этот запас (последний трек не
#: тянут ради последних секунд): ``source.route_seconds`` — длина трека по пути.
SET_FILL_SLACK_S = 60

__all__ += ["SET_FILL_SLACK_S", "GEN_BRIDGE_STYLES", "GEN_SET_DURATION_S", "GEN_SET_FIRST_MODEL", "GEN_SET_MAX_TASKS", "GEN_SET_MODEL",
            "GEN_XFADE_S"]

__all__ += ["GEN_LIBRARY_QUOTA_MB", "RATING_DISLIKE", "RATING_LIKE"]
__all__ += ["GEN_THEME_MAX_CHARS", "SET_BACKGROUND_GAIN", "SET_BACKGROUND_S", "THEME_FIT_MIN", "THEME_FIT_STOP",
            "THEME_STEM_LEN", "THEME_WORD_MIN"]
__all__ += ["KNOWN_THEMES", "KNOWN_THEMES_CACHE_MAX", "THEME_CHOICE_WEIGHTS"]
__all__ += ["GEN_THEME_TAGS", "SET_STYLE_EXACT", "SET_STYLE_LIST_JOIN", "SET_STYLE_LIST_STEMS", "SET_STYLE_LIST_STOP"]

__all__ += ["DEFAULT_GEN_MODEL", "GEN_FRESH_HOURS", "GEN_GENRE_WORDS", "GEN_MODELS", "GEN_STYLES", "GenModel",
            "GenStyle", "INSTANT_WAIT_S", "ROBOT_VOICE_PHRASES", "SING_CLAUSE_BREAKS", "SING_CONTEXT_REPLIES",
            "SING_CREATE_MODIFIERS", "SING_CREATE_VERBS", "SING_EXISTING_WORDS", "SING_INFINITIVE_ASKS",
            "SING_INFINITIVE_ENDING",
            "SING_NEGATIONS", "SING_OBJECTS", "SING_OBJECT_ADJ_ENDINGS", "SING_OBJECT_FILLERS",
            "SING_OBJECT_PREPOSITIONS", "SING_OBJECT_REACH", "SING_PERFORM_VERBS", "SING_PLAY_VERBS",
            "SING_RAP_VERBS", "SING_ROBOT_AGENT_WORDS", "SING_SELF_WORDS", "SING_VERB_RULES", "SingVerbRule",
            "SING_ROUTE_MARKERS", "SING_VERBS", "SONG_STEMS", "SOURCE_ASK_STEMS", "FRESH_FORMS", "FRESH_NAME_NEXT",
            "NEW_YEAR_FORMS", "NEW_YEAR_WORD", "SOURCE_MODES", "VOCAL_NEGATIONS",
            "VOCAL_PHRASES", "VOCAL_STEMS", "NO_VOCAL_STEMS", "INSTRUMENTAL_STEMS",
            "SOURCE_CACHE_ASKED", "SOURCE_CACHE_SONG_PENALTY", "SOURCE_WEIGHTS", "SYNTH_FIT_MIN"]
__all__ += ["ForkCell", "MUSIC_FORK", "SING_COMPARATIVE_ENDINGS", "SING_COMPARATIVE_MIN_LEN", "SING_DEGREE_WORDS",
            "SING_EDIT_PREPOSITIONS", "SING_EDIT_VERBS", "SING_JOINT_ASKS", "SING_JOINT_ENDINGS", "SING_ORDER_TAILS",
            "SING_PLURAL_OBJECTS", "SING_POLITE_ENDING", "SING_QUANTITY_WORDS", "SING_RAP_BARE_VERBS",
            "SING_RELATIVE_WORDS", "SING_REPEAT_PHRASES", "SING_ELLIPSIS_OBJECTS", "SING_PLURAL_ADJ_ENDINGS"]
__all__ += ["ENGINE_AUTO", "ENGINE_NEGATIONS", "ENGINE_NEGATION_BRIDGES", "ENGINE_TOPIC_LEADS", "MUSIC_ENGINES",
            "MusicEngine"]
__all__ += ["EDIT_BASS_DB_RANGE", "EDIT_BASS_FORMS", "EDIT_NEGATIONS", "EDIT_NEW_ORDER_OBJECTS", "EDIT_NEW_ORDER_WORDS",
            "EDIT_NEXT_TIMBRE", "EDIT_PLAY_VERBS", "EDIT_OPPOSED_GROUPS", "EDIT_REFUSALS", "EDIT_TEMPO_STEP", "EDIT_TOPIC", "EditTopicWords", "TRACK_EDITS",
            "TRACK_EDIT_GROUPS", "TrackEdit", "SET_VIBES", "SET_VIBE_NO_GEN", "SetVibe"]
__all__ += ["EDIT_NEGATION_SLIP_VERBS"]
__all__ += ["LIVE_CODE_WORDS", "RENDER_LASTS_S", "RENDER_LIVE", "RENDER_MIX", "RENDER_PHRASES", "RENDER_READY",
            "RENDER_SIDES", "RENDER_SPEECH", "RenderSide"]
__all__ += ["LAYERS", "LAYER_ALL_BACK", "LAYER_ENTERS", "LAYER_ENTERS_NEVER", "LAYER_HOLD_BARS", "LAYER_HOLD_ROLES",
            "LAYER_MISSING", "LAYER_MOVES", "LAYER_SPEECH", "Layer", "LayerMove"]
__all__ += ["NEXT_PHRASES", "NEXT_SPEECH", "NEXT_TRACK"]
