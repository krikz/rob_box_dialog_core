"""Как робот называет пьесу вслух (rob_box_project#3577): «Ставлю «Moonlight Sonata», Бетховен.»

Каталог партитур PDMX подписан руками пользователей MuseScore: в названии стоят состав и вид нот («Let it Snow:
Leadsheet», «… for trumpet quartet»), номера каталогов и сборников, обломки кодировки («My Way Ùع تØ…»), в поле
автора — «Misc tunes» (43 % партитур), «Arr. by …», слипшиеся строки. :func:`spoken_title` делает из двух полей то,
что говорят человеку. Поиску нужны исходные строки: он этих функций не зовёт.

Слова, по которым узнаётся лишнее, — таблицы ``knowledge`` (раздел «Произносимое название пьесы»), здесь — порядок:
текст → автор → скобки и номера → части названия → хвосты → регистр → длина.
"""

from __future__ import annotations

import re
from typing import Any, FrozenSet, List, Match, NamedTuple, Sequence, Tuple

from . import knowledge as kn
from .works import readable_title

__all__ = ["author_name", "fix_mojibake", "spoken_title"]

# ── Текст поля каталога ─────────────────────────────────────────────────────────────────────────────────────

#: Пара «UTF-8, прочитанный как latin-1» («Ã©» → «é»).
_PAIR_RE = re.compile("[Â-ô][\u0080-¿]+")
#: Ведущий байт UTF-8 без продолжения внутри слова: продолжение потеряно в самих данных PDMX (``'Su\xcc\xdfmayr'`` —
#: от «ü» остался только ``0xCC``). Букву не восстановить, обломок убирается: «Sußmayr», «Dvoák». После заглавной —
#: настоящая буква («NÃO»).
_LOST_RE = re.compile("(?<=[a-zß-ÿĀ-ɏ])[ÃÄÅÆÈÉÊÌ]+")
#: Письменность, которой голос робота в русской фразе не читает: всё, кроме латиницы, кириллицы и знаков.
_FOREIGN_RE = re.compile("[^\u0020-\u024f\u0400-\u04ff\u1e00-\u1eff\u2010-\u2044№♭♮♯]")
#: Знаки верхней половины latin-1 подряд: в европейском слове рядом стоят только «çã», «öß», «éé» и подобные.
_ACCENTS_RE = re.compile("[À-ÿ¡-¿]{2,}")
_ACCENTS_FINE_RE = re.compile("[çñßðÇÑ][à-ãéêíó-õúûüÀ-ÃÉÍÓ-ÕÚ]|[à-ýÀ-Ý][çñßðÇÑ]|ää|öö|üü|éé")
#: Что убрать из текста поля до разбора: (что, чем заменить).
_CLEAN: Tuple[Tuple["re.Pattern[str]", str], ...] = (
    (re.compile("[\u0080-\u009f\u0300-\u036f\u200b-\u200f\ufeff]"), ""),  # и ударения: «Катю́ша»
    (re.compile(r"(?:https?:|www\.)\S+"), " "),
    (re.compile(r"\S+\.(?:com|org|net)\b\S*"), " "),
    (re.compile(r"\\[vcou](?=[A-ZА-Я])|\\"), ""),  # буква ABC без знака: «\\vZalna», «Pr\\aludium»
    (re.compile(r"(?<=[^\W\d_])\?(?=[^\W\d_])"), ""),  # потерянная буква: «Pr?lude»
    (re.compile(r"\bby(?=[A-Z])"), "by "),
    # «Claude DebussyL. 66», «А.Пахмутова»
    (re.compile(r"(?<=[a-zß-ÿ])(?=(?:Op|BWV|[KL])\.?\s?\d)|(?<=\b[^\W\d_]\.)(?=[^\W\d_]{2})"), " "),
    (re.compile(r"\ba\s?cap+el+a\b", re.I), "acapella"),
    (re.compile(r"(?<=[A-Za-z]\.)\[(\d+)\]?"), r"\1"),  # шифр сборника: «Quay Side. WHL.[172]»
    (re.compile(r"(?<!\w)ã([^ã]*)ã?"), r" \1 "),  # от «「Unravel」» остались первые байты скобок
    (re.compile("([\u0400-\u04ff]{3}(?:[^\\w:|/–—-]|\\d)*?)[\\s(]+[A-Za-z].*$"), r"\1"),  # «Щедрик (Shchedryk)»
    (re.compile("''|[\"“”„«»*_~^]"), " "),
)


def fix_mojibake(text: Any) -> str:
    """Починка кракозябр PDMX без новой зависимости: пары UTF-8→latin-1 декодируются обратно, обломки с потерянным
    байтом продолжения убираются (:data:`_LOST_RE`)."""
    def back(match: "Match[str]") -> str:
        try:
            return match.group().encode("latin-1").decode("utf-8")
        except UnicodeDecodeError:
            return match.group()
    return _LOST_RE.sub("", _PAIR_RE.sub(back, str(text or "")))


def _latin(word: str) -> str:
    """Слово без чужого письма и обломков кодировки; своих букв осталось меньше трёх — слова нет."""
    broken = any(len(run) > 2 or not _ACCENTS_FINE_RE.fullmatch(run) for run in _ACCENTS_RE.findall(word))
    if not broken and not _FOREIGN_RE.search(word):
        return word
    rest = re.sub(r"[^\x20-\x7e]+", "", word)
    return rest if len(re.findall("[A-Za-z]", rest)) >= 3 else ""


def _in(word: str, table: FrozenSet[str]) -> bool:
    """Слово есть в таблице, в том числе множественным: «Violins», «Arrangements»."""
    return word in table or word[-1:] == "s" and word[:-1] in table


def _plain(text: Any) -> str:
    """Поле каталога без обломков кодировки, ссылок и разметки."""
    text = readable_title(fix_mojibake(text))
    for pattern, put in _CLEAN:
        text = pattern.sub(put, text)
    return " ".join(word for word in map(_latin, text.split()) if word)


def _name_words(text: str) -> List[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


def _tokens(text: str) -> List[str]:
    """Слова имени и с цифрами («C418», «Maroon 5»); без годов жизни и частиц («van», «de»)."""
    return [word for word in re.findall(r"[^\W_]+", text.lower())
            if word not in kn.NAME_PARTICLES and not re.fullmatch(r"\d{4}", word)]


def _long(words: Sequence[str]) -> List[str]:
    """Без инициалов."""
    return [word for word in words if len(word) > 1 or word.isdigit()]


def _bare(word: str) -> str:
    return word.lower().strip(".,:;!?()[]'")


def _tidy(text: str) -> str:
    text = re.sub(r"\s+:(?=[^\W\d_]{2})", ": ", re.sub(r"\(\W*\)", " ", text))  # «Rêverie :Debussy»
    text = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", text))
    text = re.sub(r"\s+([,.:;)])", r"\1", re.sub(r"\s+", " ", text))
    return re.sub(r"([,:;])(?:\s*[,:;.])+", r"\1", text).strip(" -–—:;,/&+|=•·.")


_ROMAN_RE = re.compile("[IVX]+")


def _calm(text: str) -> str:
    """«MOONLIGHT SONATA» → «Moonlight Sonata»: слово заглавными голос читает по буквам. Одно короткое («SOS») и
    римские числа остаются."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 5 or sum(c.isupper() for c in letters) < 0.8 * len(letters):
        return text

    def word(match: "Match[str]") -> str:
        found, small = match.group(), match.group().lower()
        if _ROMAN_RE.fullmatch(found) or match.start() and small in kn.SPOKEN_SMALL_WORDS:
            return found if _ROMAN_RE.fullmatch(found) else small
        return small[:1].upper() + small[1:]
    return re.sub(r"[^\W\d_]+(?:'[^\W\d_]+)?", word, text)


#: Скобка, конец которой обрезан, ушёл с именем или потерян в каталоге: «Alla turca (Rondo K.331 - Mozart)».
_OPEN_RE = re.compile(r"(?<=\w)\W*\([^()]*$")


def _balanced(text: str) -> str:
    """Текст без скобок, у которых нет пары."""
    text = _OPEN_RE.sub("", text)
    return text if text.count("(") == text.count(")") else re.sub("[()]", " ", text)


def _cut_words(text: str, limit: int) -> str:
    """Не длиннее ``limit``: по границе слова, без висящего «of», «the»."""
    if len(text) <= limit:
        return text
    words = (text[:limit + 1].rsplit(" ", 1)[0] if " " in text[:limit + 1] else text[:limit]).split()
    while len(words) > 1 and _bare(words[-1]) in kn.SPOKEN_SMALL_WORDS:
        words.pop()
    return _tidy(_balanced(" ".join(words)))


# ── Автор ───────────────────────────────────────────────────────────────────────────────────────────────────

#: Кто сделал ноты, а не музыку («Arr. by …», «transcribed», «as played by»): от этого слова автора дальше нет. Слово
#: бывает приклеено к имени: «HONNEArr. by …», «C418Arranged …» — MuseScore терял переводы строк.
_MAKER = (r"(?:(?<![^\W_])|(?-i:(?=[A-Z][a-z]|[A-Z]{5}))|(?=arr\.|arrang\w*\s+by|tran?sc))"
          r"(?:(?:re)?(?:ar{2,}(?:n?a*n?[gj]\w*|eglo)?|a?ran[gjż]\w*)|"
          r"tran?s[ck]\w*|transpos\w*|translat\w*|simplif\w*|harmoni[sz](?:ed|ation)|adapt\w*|edit(?:ed|or|ion)|"
          r"b(?:earb|erab)\w*|revi[sz]\w*|perform\w*|played|notat\w*|cover(?:ed)?|engraved|typeset|"
          r"compiled|collected|sung|redone|modified|(?:trans|harm|tabs?|ed)(?=\.|:|\sby\b)|обр(?:аб\w*)?|аранж\w*)"
          r"(?![^\W_])")
#: Где в строке имя автора кончилось: ноты, скобка, годы жизни, «feat.».
_AUTHOR_CUT_RE = re.compile(_MAKER + r"|[(\[{]|\b(?:feat|ft|featuring|op|opus|bwv|hwv)\b|"
                            r"\b(?:c|ca|b|born|circa)\.?\s*1\d{3}\b|(?<!\d)(?:1[4-9]\d|20[0-2])\d(?!\d)", re.I)
#: Слова перед «arr. by», которые относятся к нотам, а не к автору: «Nao'ymt Piano Arr.», «Queen as performed by».
_BEFORE_MAKER = kn.AUTHOR_LABELS | kn.SPOKEN_SMALL_WORDS | {"piano"}
#: Начало следующей строки поля: подпись перед именем, в том числе приклеенная («Toby FoxMusic by …»).
_LINE_RE = re.compile(r"\n|\s*(?=(?:(?<![^\W_])|(?-i:(?=[A-Z])))(?:%s)\.?(?:\s?[:;/&]|\s?by\b|\s(?:and|y|e|et|und)\b))"
                      % "|".join(sorted(kn.AUTHOR_LABELS - {"by"})), re.I)
#: Автор слов: композитор, если он назван, важнее.
_WORDS_RE = re.compile(r"\s*(?:words|lyrics?|lyricist|text|letra|paroles|versuri)\b", re.I)
#: Слово, приклеенное к предыдущему («Olivia RodrigoHigh School»): слева уже есть имя из двух слов.
_GLUED_RE = re.compile(r"(?<=[a-zß-ÿ])(?=[A-Z][a-zß-ÿ]{2})")
_GLUE_KEEP_RE = re.compile(
    r"(?:^|\W)(?:Mc|Mack?|De|Des|La|Le|Lo|Di|Du|Da|Van|Von|The|Fitz|Del|Della|Mal|O|Al|Jo|Mary)$")


class _Names(NamedTuple):
    """Слова имени автора; те из них, без которых кусок названия — ещё не имя (фамилии); слова каждого имени."""

    every: FrozenSet[str]
    last: FrozenSet[str]
    whole: Sequence[FrozenSet[str]] = ()


#: Любой известный композитор: «Bach - Toccata» — чужое название с именем Баха, кто бы ни стоял в поле автора.
_RUSSIAN = {**kn.COMPOSER_RU, **kn.AUTHOR_RU}
_RUSSIAN.update({name.lower().split("-")[-1]: name for name in _RUSSIAN.values()})  # «Э. Григ» → «Григ»
_KNOWN = _Names(frozenset(_RUSSIAN) | kn.COMPOSER_FIRST_NAMES, frozenset(_RUSSIAN))
#: Строка только из этих слов никого не называет: «Old Scotch Air», «Music by the composer».
_NOBODY = kn.NOT_AUTHOR_GENERIC | kn.AUTHOR_LABELS | kn.SPOKEN_SMALL_WORDS


def _author_lines(text: str) -> List[str]:
    """Строки поля автора: по подписям и по местам, где имена слиплись; автор слов — последним."""
    lines: List[str] = []
    for line in _LINE_RE.split(re.sub(r"(?<=[\w.)])([:;])(?=[^\W\d_])", r"\1 ", text)):
        cut = _AUTHOR_CUT_RE.search(line)
        words = line[:cut.start() if cut else None].split()
        while cut and words and _bare(words[-1]) in _BEFORE_MAKER:
            words.pop()
        start, line = 0, " ".join(words)
        for glue in _GLUED_RE.finditer(line):
            left = line[start:glue.start()]
            told = [word for word in left.split() if _bare(word) not in kn.AUTHOR_LABELS]  # «by TheFatRat»
            named = len(told) != 1 or re.match(r"\w+\.?\s?by\b", line[glue.start():], re.I)
            if named and not _GLUE_KEEP_RE.search(left):
                lines.append(left)
                start = glue.start()
        lines.append(line[start:])
    return sorted(lines, key=lambda line: _WORDS_RE.match(line) is not None)


def _unlabelled(line: str) -> str:
    """Строка без подписей перед именем: «Composed by», «Words and Music by», «Autor:», «A minor»."""
    words = line.split()
    for _again in range(3):  # «Original Artist: Composed by …»
        end = next((k for k, w in enumerate(words[:6]) if _bare(w) in ("by", "to") or w[-1:] in ":;"), 0)
        if not kn.AUTHOR_LABELS.isdisjoint(_name_words(" ".join(words[:end + 1]))):
            words = words[end + 1:]
    return re.sub(r"^[A-G]\s(?:minor|major)\b\s*", "", " ".join(words), flags=re.I)


def _first_person(line: str) -> str:
    """Первый из длинного списка имён: каталог потерял запятые («Stefani Germanotta Andrew Wyatt Mark Ronson and …»)."""
    words = re.split(r"\s*(?:[,/&;|+]|\b(?:and|und|et|y|e)\b)\s*", line)[0].split()
    full = [k for k, word in enumerate(words) if max(map(len, _name_words(word)), default=0) > 2
            and _bare(word) not in kn.NAME_PARTICLES | kn.SPOKEN_SMALL_WORDS]
    return _cut_words(" ".join(words[:full[1] + 1] if len(full) > 1 else words), kn.SPOKEN_AUTHOR_MAX)


def _is_remark(line: str) -> bool:
    """Не имя, а замечание («Longways for as many as will») или обломок в одну букву."""
    words = [w for w in line.split() if _bare(w) not in kn.NAME_PARTICLES | kn.SPOKEN_SMALL_WORDS]
    small = sum(word[0].islower() for word in words)
    return len(re.sub(r"[\W_]", "", line)) < 2 or len(words) > 3 and small * 2 >= len(words)


def _person(line: str) -> str:
    """Имя из строки поля автора или «»: «Composed by Toby Fox» → «Toby Fox», «Arr. by X» и «Misc tunes» → «»."""
    line = _calm(_tidy(re.sub(r"\s+/\s*|/\s+", ", ", _unlabelled(line))))
    words = _name_words(line)
    if not words or words[0] in kn.NOT_AUTHOR_STARTS:
        return ""
    if any(word in kn.NOT_AUTHOR_WORDS or word.startswith(kn.NOT_AUTHOR_STEMS) for word in words):
        return ""
    if _NOBODY.issuperset(words) or line.lower() in kn.NOT_AUTHORS or _is_remark(line):
        return ""
    return line if len(line) <= kn.SPOKEN_AUTHOR_MAX or _in_russian(line) else _first_person(line)


def author_name(composer: Any) -> str:
    """Автор из поля каталога — первая строка, где назван человек или группа; «» — никто не назван («Misc tunes»)."""
    return next(filter(None, map(_person, _author_lines(_plain(composer)))), "")


def _in_russian(text: str) -> str:
    """Русское имя первого известного автора в тексте или «»."""
    return next(filter(None, map(_RUSSIAN.get, _name_words(text))), "")


def _names(written: str, author: str) -> _Names:
    """Слова, которыми автор может быть назван в названии пьесы: как он записан и, если известен, во всех написаниях."""
    people = [words for words in map(_tokens, re.split(r"[&,/]|\band\b", written)) if words]
    every = {word for words in people for word in words}
    last = {word for words in people for word in (words[-1], *_long(words)[-1:])}  # «Kenny G» — и так, и так
    same = {word for word, name in _RUSSIAN.items() if name == author}
    first = kn.COMPOSER_FIRST_NAMES if same else frozenset()
    whole = [frozenset({word}) for word in same] or [frozenset(words) - kn.SPOKEN_SMALL_WORDS for words in people]
    return _Names(frozenset(every | same | first), frozenset(last | same), whole)


def _is_label(part: str, names: _Names) -> bool:
    """Кусок названия — только имя автора: «J. S. Bach», «Ludwig van Beethoven», «Bach/Gounod», «Bach (1685-1750)»."""
    words = _long(_tokens(part))
    return not names.last.isdisjoint(words) and names.every.issuperset(words)


def _is_signature(part: str, names: _Names) -> bool:
    """Отдельная часть или скобка — подпись, и фамилия в ней не обязательна: «Stand By Me (Ben E King)»."""
    words = _long(_tokens(part))
    return bool(words) and names.every.issuperset(words)


# ── Скобки и номера ─────────────────────────────────────────────────────────────────────────────────────────

_NUMBER = r"(?:Anh(?:ang)?\.?\s*)?(?:\d+(?:[a-z]{1,2}\b)?|(?-i:[IVX]+)\b)(?:(?:\s?[:/.]\s?|-)\d+(?:[a-z]{1,2}\b)?)*"
#: Номер произведения в каталоге автора: «BWV 1001», «Op. 9 No. 2», «Hob. XVI:37», «D. 899».
_CATALOG_RE = re.compile(
    r"\(?\b(?:BWV|HWV|KV|K|Op|Opus|Hob|RV|WoO|TWV|SWV|BuxWV|WWV|ZWV|Wq|Anh|Sz)(?:\b\.?\s*" + _NUMBER
    # и слитно: «K545», «HWV56N10», «K370/368b»
    + r"|\d+(?:[a-z]\d+)*[a-z]?\b(?:[:/.-]\w*\d\w*)*)(?:\s*[,.]?\s*(?:No|Nr|N[o°º]|#)\.?\s*\d+)?\)?|"
    r"\(?\b(?-i:[DSLPHM])\.\s*\d{2,}[a-z]?\b(?:\s*/\s*\d+)?\)?", re.I)
#: Шифр сборника мелодий в конце: «Hull's Victory. BF11.23», «Fly. Ru2.021 The.», «Waltz. JMT.016 A».
_BOOK_RE = re.compile(r"[\s.]+(?!(?:N|No|Nr|Op|Vol|Pt|Var|App|Mvt|Bk|Ch)\.)[A-Z][A-Za-z]{0,4}\d{0,4}(?:/\d+)*\."
                      r"\s?\d{2,4}[a-z]?(?:\s+(?!The)[A-Z][a-z']{0,2})?(?=\s*(?:The)?\s*\.?$)")
#: Артикль, стоящий в конце: «Highwayman The», «HighwaymanThe».
_ARTICLE_RE = re.compile(r"^(.*[a-z'!?.)])\s*\bThe$|^(.*[a-z])The$")
#: Номер в списке или номер части перед названием: «36. The Holly and the Ivy», «1. Sinfonia».
_LIST_NUMBER_RE = re.compile(r"^\d{1,3}\s?[.)]\s*(?=[^\W\d_])")
#: Версия файла и «feat. X» — до следующей части: «Gotye ft Kimbra - Somebody That I Used To Know».
_VERSION_RE = re.compile(r"\b(?:v|ver)\.?\s?\d+(?:\.\d+)*\b|"
                         r"\s+(?:feat|ft|featuring)\b\.?\s(?:(?!\s[-–—]\s).)*", re.I)
_PAREN_RE = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]|\{([^{}]*)\}")
#: Скобки из одной тональности, буквы или годов: «(in D)», «(Em)», «(G major)», «(1852 - 1909)».
_KEY_ONLY_RE = re.compile(r"(?:in\s+)?[a-z](?:\s?(?:flat|sharp|b|♭|♯))?\s?(?:m|major|minor|maj|min|dur|moll)?\.?|"
                          r"\W*\d{4}[\W\d]*", re.I)


#: «… arranged by Rousseau», «… as performed by James Charles»: до конца названия — о нотах.
_MADE_BY_RE = re.compile(r"\b(?:as\s+)?(?:" + _MAKER + r"\s+by|arr)\b[^()]*$", re.I)


def _drop_remarks(title: str, names: _Names) -> str:
    """Скобки-ремарки («(real audio)», «(Piano solo)», «[First Book]», «(Bach/Gounod)», «(in D)») — прочь, «(1st
    Movement)» и «(Kingdom Hearts II)» остаются. Квадратные и фигурные — всегда: голос читает их как разметку."""
    def keep(match: "Match[str]") -> str:
        inner = _tidy(_CATALOG_RE.sub(" ", match.group(1) or ""))
        remark = any(_in(word, kn.SPOKEN_TITLE_JUNK) for word in _name_words(inner)) or _is_service(inner, False)
        signed = _is_signature(inner, names) or _is_label(inner, _KNOWN)
        return " " if not inner or remark or signed or _KEY_ONLY_RE.fullmatch(inner) \
            else "(%s)" % _PARTS_RE.sub(", ", inner)
    title = _PAREN_RE.sub(keep, title)
    made = _MADE_BY_RE.search(title)
    if made and made.start() < 2:  # «Transcribed by John Layton - Dance of the Honey Bee»
        return title.partition(" - ")[2]
    return title[:made.start()] if made else title


def _drop_numbers(title: str) -> str:
    """Без номеров каталога и сборника, номера в списке, версии файла; артикль из конца — в начало."""
    title = _tidy(_BOOK_RE.sub(" ", _VERSION_RE.sub(" ", _CATALOG_RE.sub(" ", title))).strip())
    moved = _ARTICLE_RE.match(title)
    if moved:
        title = "The " + (moved.group(1) or moved.group(2))
    return _LIST_NUMBER_RE.sub("", title)


# ── Части названия ──────────────────────────────────────────────────────────────────────────────────────────

_PARTS_RE = re.compile(r"\s+[-–—|/]+\s+|\s*(?<!\d):\s+|\s+:\s*|(?<=\w)[-–—]\s+|\s+[-–—](?=[^\W\d_])")
#: Название только из этих слов без состава пусто: «Adagio for Strings», «Six Duets for Two Flutes».
_GENERIC = kn.SPOKEN_GENERIC | kn.SPOKEN_FORMS | kn.SPOKEN_SMALL_WORDS


def _is_tail(word: str) -> bool:
    """Слово о составе или виде нот, в том числе «Violins» и «piano/vocal»."""
    return all(w in kn.SPOKEN_TAIL_WORDS or w[-1:] == "s" and w[:-1] in kn.SPOKEN_TAIL_WORDS
               for w in re.split("[/&+-]", word))


def _tail_start(words: Sequence[str]) -> int:
    """Номер слова, с которого название кончается составом или видом нот («… for 2 Pianos», «… Piano solo»)."""
    start = len(words)
    for k in range(len(words) - 1, 0, -1):
        word = _bare(words[k])
        if _is_tail(word):
            start = k
        elif word in kn.SPOKEN_TAIL_LINKS or not word:
            start = min(start, k) if start < len(words) else start
            if start == k and word == "for":  # «Air on G String for Violin»: «String» — название
                break
        elif words[k][-1:] == ")" or not (word.isdigit() or word in kn.SPOKEN_TAIL_SKIP):
            break
    return start


def _stands_alone(head: Sequence[str], linked: bool) -> bool:
    """Без хвоста остаётся название: не номер, не «The Magic», за которым «Flute», не одни общие слова («Adagio for
    Strings», «Six Duets for Violin and Viola»)."""
    if "".join(head).isdigit() or _bare(head[-1]) in kn.SPOKEN_SMALL_WORDS or head[-1].endswith("'s"):
        return False
    return not all(_is_tail(word) or linked and word in _GENERIC for word in map(_bare, head))


def _drop_tail(part: str) -> str:
    """Часть без служебного хвоста. Слабое слово режется не в одиночку: «Take It Easy», «The Magic Flute» целы."""
    words = part.split()
    start = _tail_start(words)
    head, tail = words[:start], [w for w in map(_bare, words[start:]) if w not in kn.SPOKEN_TAIL_LINKS]
    linked = start < len(words) and _bare(words[start]) in kn.SPOKEN_TAIL_LINKS
    if not tail or not _stands_alone(head, linked):
        return part
    strong = linked or len(tail) > 1 or tail[0] in kn.SPOKEN_TAIL_STRONG or tail[0] == "piano" and len(head) > 1
    return " ".join(head) if strong else part


def _is_name(words: Sequence[str], names: _Names) -> bool:
    """Слова названия — имя автора целиком: «Coldplay», «Yiruma», из известных довольно фамилии; «Scoop» у Fatman
    Scoop — нет."""
    text = " ".join(words)
    return _is_label(text, names) and any(name and name <= set(_tokens(text)) for name in names.whole)


def _ends_name(word: str, names: _Names) -> bool:
    """На этом слове имя в начале названия кончается. Одинокая буква и частица — уже название: «Bach B minor»,
    «Gounod O Divine Redeemer»; но «Kenny G» и «J.» — имя."""
    words = _tokens(word)
    return bool(_long(words)) or word[-1:] == "." or not names.last.isdisjoint(words)


#: Имя, приклеенное к концу названия: «Lay Me Down-Sam Smith», «TrumpetsJason Derulo».
_GLUED_NAME_RE = re.compile(r"(?<=\w\w)[-–—]+(?=\w)|(?<=[a-zß-ÿ])(?=[A-Z\d])")


def _lead_name(part: str, words: Sequence[str], names: _Names) -> int:
    """Сколько слов в начале — имя автора, за которым идёт название; 0 — имени нет или оно само часть названия."""
    formal = not kn.SPOKEN_FORMS.isdisjoint(_name_words(part))  # «Vierne Organ Symphony», а не «Green Skies»
    lead = next((k for k in range(min(5, len(words) - 1), 0, -1) if _ends_name(words[k - 1], names)
                 and (_is_name(words[:k], names) or formal and _is_label(" ".join(words[:k]), names))), 0)
    if not lead or _bare(words[lead]) in kn.SPOKEN_TIE_WORDS:
        return 0
    if lead == len(words) - 1 and words[lead - 1].endswith("'s"):  # «Carolan's Concerto»
        return 0
    return lead if _in_russian(part) or not all(_bare(word) in _GENERIC for word in words[lead:]) else 0


def _drop_names(part: str, names: _Names) -> str:
    """Часть без имени автора в начале и в конце: «Beethoven Symphony No. 5» → «Symphony No. 5», «Fix You Coldplay» →
    «Fix You», «… by W. A. Mozart». Имя — только с фамилией: «Black Dog» у The Black Keys цел; после предлога имя —
    часть названия («Theme of Paganini»)."""
    glue = next((g for g in _GLUED_NAME_RE.finditer(part) if _is_name(part[g.end():].split(), names)), None)
    words = part[:glue.start() if glue else None].split()
    by = next((k for k in range(len(words) - 2, 0, -1) if _bare(words[k]) == "by"), 0)
    if by and _is_label(" ".join(words[by + 1:]), names):
        words = words[:by]
    words = words[_lead_name(part, words, names):]
    end = next((k for k in range(max(1, len(words) - 4), len(words)) if _is_name(words[k:], names)), 0)
    if end and _bare(words[end - 1]) not in kn.SPOKEN_SMALL_WORDS:
        words = words[:end]
    return " ".join(words)


def _is_service(part: str, first: bool) -> bool:
    """Часть только о составе и виде нот: «Leadsheet», «Violin 2», «Easy Piano». Первая из сказанных — лишь с
    явным словом: «Piano Trio: Allegro», «Mozart - Oboe Quartet» — название."""
    words = {w for word in part.split() for w in re.split("[/&+-]", _bare(word)) if w and not w.isdigit()}
    if part.lower() in kn.SPOKEN_NOT_TITLES:
        return True
    if not all(_is_tail(w) or w in kn.SPOKEN_TAIL_LINKS or w in kn.SPOKEN_TAIL_SKIP for w in words):
        return False
    return not words.isdisjoint(kn.SPOKEN_TAIL_STRONG) if first else any(map(_is_tail, words))


def _parts(title: str, names: _Names) -> List[str]:
    """Части названия, которые говорят: без имён, состава и повторов."""
    out: List[str] = []
    for part in filter(None, map(_tidy, _PARTS_RE.split(title))):
        for _again in range(3):  # «Moonlight Sonata Beethoven for Piano»: за хвостом открывается имя
            if _is_signature(part, names) or _is_label(part, _KNOWN) or _is_service(part, not out):
                part = ""
            part = _tidy(_balanced(_drop_tail(_drop_names(part, names))))
        if part and part.lower() not in (p.lower() for p in out):
            # «Beethoven (Eroica) Symphony No. 3» без имени — «Eroica Symphony No. 3»
            out.append(_calm(part if out else _tidy(re.sub(r"^\(([^()]*)\)", r"\1 ", part))))
    return out


# ── Название целиком ────────────────────────────────────────────────────────────────────────────────────────

#: «Название - Имя»: последняя черта с пробелом хотя бы с одной стороны; цифры за ней — годы жизни или номер.
_SIGNED_RE = re.compile(r"(.*)(?:\s-\s?|-\s)(\D+)", re.S)


def _signed_twice(title: str, field: str) -> Tuple[str, str]:
    """Подписаны оба поля: «Panis Angelicus - Claudio Casciolini» | «Panis angelicus - Casciolini» (2679 партитур) —
    название из первого, имя целиком оттуда же. Узнаётся по двум первым словам названия или по фамилии."""
    mine, other = _SIGNED_RE.fullmatch(title), _SIGNED_RE.fullmatch(field)
    if not mine or not other:
        return title, field
    (work, name), (same, last) = mine.groups(), other.groups()
    left, right = _name_words(work), _name_words(same)
    surname = _name_words(last)[-1:]
    if not left or not surname or left[:2] != right[:2] and _name_words(name)[-1:] != surname:
        return title, field
    return work, name if author_name(name) else last


_BY_NAME_RE = re.compile(r"^(.+?)\s+by\s+((?:[A-Z][\w.'!-]*\s*(?:&\s*)?){2,3})$")


def _named_in(title: str) -> str:
    """Известный композитор, названный в самом названии: отдельной частью («Bach - Toccata», «Toccata (Bach)»), «by
    Mozart» или рядом с формой («Chopin Nocturne No. 2»). «Beethoven Virus», «Homage to Chopin» — не его пьесы."""
    parts = _PARTS_RE.split(re.sub(r"[()\[\]]", " - ", title))
    label = next((part for part in parts if _is_label(part, _KNOWN)), "")
    if label:
        return _in_russian(label)
    words = [word for word in _name_words(title) if len(word) > 1]
    formal = not kn.SPOKEN_FORMS.isdisjoint(words)
    for k, word in enumerate(words):
        left = words[k - 1] if k else ""
        by = left == "by" and not words[k - 2].startswith("theme")
        if word in _KNOWN.last and (by or formal and left not in kn.SPOKEN_SMALL_WORDS):
            return _in_russian(word)
    return ""


def _shorten(parts: Sequence[str], limit: int) -> str:
    """Части через «: », не длиннее ``limit``: сначала уходят скобки, затем последние части, затем слова."""
    parts, text = list(parts), ": ".join(parts).replace(": (", " (")
    if len(text) > limit:
        parts = [p for p in (_tidy(re.sub(r"\([^()]*\)", " ", part)) for part in parts) if p] or parts
    while len(parts) > 1 and len(": ".join(parts)) > limit:
        parts.pop()
    return _cut_words(": ".join(parts).replace(": (", " ("), limit)


def spoken_title(title: Any, composer: Any = "", limit: int = kn.SPOKEN_TITLE_MAX) -> Tuple[str, str]:
    """``(название, автор)``, как их говорит робот; фразу строит ``media_phrases.piece_text``.

    «Requiem in D Minor K. 626 III. Sequentia: Rex Tremendae By W. A. Mozart», «Wolfgang Amadeus Mozart Franz Xaver
    SuÌßmayr» → «Requiem in D Minor III. Sequentia: Rex Tremendae», «Моцарт». Автор — по-русски, если он есть в
    ``COMPOSER_RU``/``AUTHOR_RU``, иначе как в каталоге; никто не назван — «». Название не пустое и не длиннее
    ``limit``."""
    title, composer = _signed_twice(str(title or ""), str(composer or ""))
    raw, author = _plain(title), author_name(composer)
    if not author:
        by = _BY_NAME_RE.match(_drop_tail(_tidy(_drop_remarks(raw, _KNOWN))))
        raw, author = (by.group(1), _person(by.group(2))) if by else (raw, author)
    written, author = author, _in_russian(author) or _named_in(raw) or author
    names = _names(written, author)
    text = _shorten(_parts(_drop_numbers(_drop_remarks(raw, names)), names), limit)
    text = text or _cut_words(_calm(_tidy(raw)), limit)
    return text if re.search(r"\w", text) else kn.SPOKEN_UNTITLED, author
