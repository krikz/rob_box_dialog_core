"""«Забудь»: стереть записанное об одном человеке из :class:`~rob_box_dialog_host.voice_memory.VoiceMemory`.

Зовёт тул робота ``memory_forget`` (rob_box_project#7152): «забудь, что я люблю чай» - :func:`forget_facts` с записью,
«забудь всё, что ты обо мне знаешь» - со всеми, после «да, забудь» (сколько их, говорит :func:`count_facts`). Чужие и
безымянные общие строки (``speaker_id IS NULL``) не трогаются.
"""

from __future__ import annotations

from typing import Any, List, Optional, Sequence, Set

from rob_box_dialog_host.voice_memory import VoiceMemory, query_words

#: Окончания, которые отличают формы одного слова («аллергия» - «аллергию», «орехи» - «орехов»), длинные раньше.
_ENDINGS = ("ями", "ами", "ого", "его", "ому", "ему", "ыми", "ими", "ая", "яя", "ое", "ее", "ой", "ей", "ий", "ый",
            "ую", "юю", "ам", "ям", "ах", "ях", "ом", "ем", "ов", "ев", "а", "я", "о", "е", "ы", "и", "у", "ю", "ь", "й")
#: Слово короче - предлог или союз: «аллергия на орехи» - это «аллергия» и «орехи».
_WORD_MIN = 3


def _roots(words: Sequence[str]) -> Set[str]:
    """Слова без окончаний; от короткого остаётся хотя бы две буквы («чай», «чая» - «ча», «час» - «час»)."""
    found = set()
    for word in (word.replace("ё", "е") for word in words if len(word) >= _WORD_MIN):
        cut = (word[: -len(end)] for end in _ENDINGS if word.endswith(end) and len(word) - len(end) >= 2)
        found.add(next(cut, word))
    return found


def matching(rows: Sequence[Any], fact: str) -> List[Any]:
    """Строки, о которых говорит ``fact``: дословно та же (без учёта регистра и знаков) - только она; иначе те, где есть
    все его слова в любой форме. Стирание необратимо, поэтому совпасть должны все слова, а не одно, как в поиске."""
    asked = query_words(fact)
    same = [row for row in rows if query_words(row["words"]) == asked]
    if same or not asked:
        return same
    roots = _roots(asked)
    return [row for row in rows if roots and roots <= _roots(query_words(row["words"]))]


def _erase(memory: VoiceMemory, table: str, column: str, speaker_id: str, fact: Optional[str]) -> List[str]:
    """Стереть строки человека в одной таблице: подходящие под ``fact`` или все (``None``). Тексты стёртых."""
    rows = memory.conn.execute(
        f"SELECT id, {column} AS words FROM {table} WHERE speaker_id = ? ORDER BY id DESC", (speaker_id,)
    ).fetchall()
    chosen = rows if fact is None else matching(rows, fact)
    memory.conn.executemany(f"DELETE FROM {table} WHERE id = ?", [(row["id"],) for row in chosen])
    return [row["words"] for row in chosen]


def forget_facts(memory: VoiceMemory, speaker_id: Optional[str], fact: Optional[str] = None) -> List[str]:
    """Стереть одну запись человека (:func:`matching`) или все (``fact=None``); тексты стёртых, свежие первыми.

    Вместе с записями уходят его реплики о том же: ``VoiceMemory.search`` читает и их, и «забытое» нашлось бы снова."""
    if not speaker_id:
        return []
    with memory.lock, memory.conn:
        forgotten = _erase(memory, "voice_facts", "fact", speaker_id, fact)
        _erase(memory, "voice_turns", "content", speaker_id, fact)
    return forgotten


def count_facts(memory: VoiceMemory, speaker_id: str) -> int:
    """Сколько записей у этого человека (без безымянных общих)."""
    with memory.lock:
        row = memory.conn.execute("SELECT COUNT(*) FROM voice_facts WHERE speaker_id = ?", (speaker_id,)).fetchone()
    return row[0]


__all__ = ["count_facts", "forget_facts", "matching"]
