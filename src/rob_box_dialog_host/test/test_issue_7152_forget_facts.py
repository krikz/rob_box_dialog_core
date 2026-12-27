"""«Забудь, что я люблю чай», «забудь всё обо мне»: память стирает записи одного человека (rob_box_project#7152)."""

from __future__ import annotations

import pytest

from rob_box_dialog_host.fact_forget import count_facts, forget_facts
from rob_box_dialog_host.voice_memory import VoiceMemory

SASHA, BORIS = "spk_sasha", "spk_boris"
TEA = "Любит зелёный чай"
ALLERGY = "Аллергия на орехи"
SISTER = "Сестра пьёт чай с мятой"


@pytest.fixture
def memory(tmp_path):
    store = VoiceMemory(db_path=str(tmp_path / "voice_memory.db"), session_id="issue_7152")
    for fact in (TEA, ALLERGY, SISTER):
        store.save_fact(fact, speaker_id=SASHA)
    store.save_fact(TEA, speaker_id=BORIS)
    store.save_fact("В лаборатории есть чай")  # общая запись без хозяина
    yield store
    store.close()


def _facts(memory, speaker_id):
    rows = memory.conn.execute("SELECT fact FROM voice_facts WHERE speaker_id IS ? ORDER BY id", (speaker_id,))
    return [row["fact"] for row in rows]


def test_the_same_record_goes_alone(memory):
    """Дословная запись стирается одна, хотя «чай» есть и в другой."""
    assert forget_facts(memory, SASHA, "любит зелёный чай.") == [TEA]
    assert _facts(memory, SASHA) == [ALLERGY, SISTER]


@pytest.mark.parametrize("asked,left", [
    ("чай", [ALLERGY]), ("чая", [ALLERGY]), ("чай с мятой", [TEA, ALLERGY]), ("аллергию", [TEA, SISTER]),
    ("орехов", [TEA, SISTER]), ("чай с лимоном", [TEA, ALLERGY, SISTER]), ("час", [TEA, ALLERGY, SISTER]),
    ("", [TEA, ALLERGY, SISTER]),
])
def test_by_words_all_of_them_must_be_there(memory, asked, left):
    """Стирание необратимо: по словам подходят записи со всеми словами просьбы в любой форме; пустая просьба - ничего."""
    forget_facts(memory, SASHA, asked)
    assert _facts(memory, SASHA) == left


def test_everything_is_everything_of_this_person(memory):
    assert count_facts(memory, SASHA) == 3
    assert forget_facts(memory, SASHA) == [SISTER, ALLERGY, TEA]
    assert count_facts(memory, SASHA) == 0
    assert _facts(memory, BORIS) == [TEA] and _facts(memory, None) == ["В лаборатории есть чай"]


@pytest.mark.parametrize("nobody", ["", None])
def test_nobody_has_nothing_to_forget(memory, nobody):
    """Собеседник неизвестен - не стирается ничего, в том числе общее."""
    assert forget_facts(memory, nobody) == [] and forget_facts(memory, nobody, "чай") == []
    assert len(_facts(memory, SASHA)) == 3 and len(_facts(memory, None)) == 1


def test_the_search_does_not_find_what_was_forgotten(memory):
    """Поиск читает и реплики: реплика о том же уходит с записью, иначе «забытое» нашлось бы снова."""
    memory.save_turn("user", "я люблю орехи, но на орехи аллергия", speaker_id=SASHA)
    memory.save_turn("user", "а на улице дождь", speaker_id=SASHA)
    forget_facts(memory, SASHA, "аллергия на орехи")
    assert memory.search("орехи", speaker_id=SASHA) == []
    assert [hit["content"] for hit in memory.search("дождь", speaker_id=SASHA)] == ["а на улице дождь"]
