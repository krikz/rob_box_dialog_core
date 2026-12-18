"""Allowlist шва ядра + записи allowlist робота - для гарда на дереве «ядро + робот» в CI ядра.

Job «Core guards» гоняет ``seam_without_consumer.py`` на рабочей копии ядра с наложенным чекаутом робота
(``scripts/ci/robot_overlay.sh``), а оверлей каталог ``scripts/lint`` робота не берёт: гард читал только allowlist ядра.
Новая запись в allowlist робота (17–18.12.2026: ``/perception/observe/mosaic``, ``/hil/state``) роняла гард на
ближайшем PR ядра, пока её не перенесут руками (rob_box_project#6159, доска 18.12 01:58Z). Теперь перед гардом записи
робота добавляются к записям ядра - объединение по разделам; запись ядра с тем же ключом остаётся своей (её описание
ведёт ядро). Пишется только рабочая копия CI, в репо - ничего.

    python scripts/lint/seam_allowlist_merge.py <allowlist робота> [<allowlist ядра>]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence

#: Разделы allowlist (``seam_without_consumer.py``): топики без подписчика, без издателя, тулы без источника событий.
SECTIONS = (
    "publishers_without_local_subscriber",
    "subscribers_without_local_publisher",
    "action_tools_without_event_source",
)
CORE_ALLOWLIST = Path(__file__).with_name("seam_allowlist.json")


def merged(core: Dict[str, Any], robot: Dict[str, Any]) -> Dict[str, Any]:
    """Allowlist ядра, дополненный записями робота по разделам :data:`SECTIONS`; прочие поля - ядра."""
    out = dict(core)
    for section in SECTIONS:
        entries = dict(robot.get(section) or {})
        entries.update(core.get(section) or {})
        out[section] = entries
    return out


def added(core: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, List[str]]:
    """Ключи, которых у ядра не было, по разделам (для строки лога)."""
    found = {section: sorted(set(result[section]) - set(core.get(section) or {})) for section in SECTIONS}
    return {section: keys for section, keys in found.items() if keys}


def main(argv: Sequence[str]) -> int:
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        return 2
    robot_path = Path(argv[1])
    core_path = Path(argv[2]) if len(argv) > 2 else CORE_ALLOWLIST
    core = json.loads(core_path.read_text(encoding="utf-8"))
    result = merged(core, json.loads(robot_path.read_text(encoding="utf-8")))
    core_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"seam_allowlist_merge: из allowlist робота добавлено {added(core, result) or 'ничего'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
