"""Режим подтверждения поездок у хоста (``trip_confirm_store``): держится после перезапуска, один у голоса и чатов."""

import json

from rob_box_dialog.chats import ChatPorts
from rob_box_dialog.trip_confirm import ALWAYS, NEVER
from rob_box_dialog_host.trip_confirm_store import TripConfirmStore


def test_mode_is_kept_after_a_restart(tmp_path):
    path = tmp_path / "data" / "trip_confirm.json"
    store = TripConfirmStore(str(path))
    assert store.mode == ""
    store.set(ALWAYS)
    assert TripConfirmStore(str(path)).mode == ALWAYS and json.loads(path.read_text(encoding="utf-8")) == {"mode": ALWAYS}
    store.set(NEVER)
    assert TripConfirmStore(str(path)).mode == NEVER and [item.name for item in path.parent.iterdir()] == [path.name]


def test_broken_or_foreign_file_means_the_mode_was_not_told(tmp_path):
    for text in ("не json", "[]", '{"mode": "maybe"}', '{"mode": 7}', "{}"):
        path = tmp_path / "trip_confirm.json"
        path.write_text(text, encoding="utf-8")
        assert TripConfirmStore(str(path)).mode == ""


def test_mode_that_cannot_be_written_holds_until_the_restart(tmp_path):
    lines = []
    (tmp_path / "file").write_text("", encoding="utf-8")
    store = TripConfirmStore(str(tmp_path / "file" / "trip_confirm.json"), log=lines.append)  # «папка» - файл
    store.set(NEVER)
    assert store.mode == NEVER and len(lines) == 1 and "до перезапуска" in lines[0]


def test_chat_reads_the_mode_of_the_robot():
    class Base:
        trip_confirm = TripConfirmStore()

    chat = ChatPorts(Base(), 42, send=lambda *args, **kwargs: None)
    chat.trip_confirm.set(ALWAYS)
    assert Base.trip_confirm.mode == ALWAYS
    assert ChatPorts(object(), 42, send=lambda *args, **kwargs: None).trip_confirm is None
