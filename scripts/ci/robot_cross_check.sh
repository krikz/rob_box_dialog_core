#!/usr/bin/env bash
# Сверки «ядро ↔ файлы робота» одним скриптом (rob_box_project#4932).
#
# Тесты ядра частью сверяют ядро с файлами робота: профиль робота docker/sound/config, сообщения rob_box_dialog_msgs,
# сценарии марафона .github/e2e, вердикт шага e2e_tool_match, хосты rob_box_voice/rob_box_supervisor, библиотека
# мелодий rob_box_mcp_tools, замки resource_pack; стенд и консоль диалога робота (scripts/dialog, scripts/dialogue,
# tests/unit/dialog) — на ядре под тестом. Гоняют их двое:
#   * CI ядра (.github/workflows/ci.yml) — ядро этой рабочей копии, чекаут робота develop;
#   * CI робота («G: Core Cross-Check» в rob_box_project) — ядро по тегу пина, чекаут PR робота: правка файла робота,
#     который сверяет ядро, краснеет на своём PR, а не на ближайшем PR ядра.
# Оба зовут этот скрипт — набор проверок один.
#
#   VENV=<venv с поставленным ядром: pip install ".[test]"> bash scripts/ci/robot_cross_check.sh <чекаут робота>
#
# Запуск — из корня рабочей копии ядра. Чекаут робота накладывается (robot_overlay.sh: файлы ядра не затираются,
# пин в Dockerfile робота = версия ядра) и удаляется. Порог покрытия провайдера TTS и тесты гардов — в CI ядра,
# с роботом они не связаны.
set -euo pipefail
: "${VENV:?нужен VENV — venv с поставленным ядром (pip install \".[test]\")}"
ROBOT="${1:?каталог чекаута rob_box_project}"
PY="$VENV/bin/python"
PYTEST="$VENV/bin/pytest"
[ -x "$PY" ] || { echo "нет $PY" >&2; exit 2; }
[ -f pyproject.toml ] && [ -d src/rob_box_dialog ] || { echo "запуск не из корня рабочей копии ядра" >&2; exit 2; }

bash scripts/ci/robot_overlay.sh "$ROBOT"

echo "::group::core packages"
for pkg in rob_box_dialog rob_box_dialog_host rob_box_core rob_box_llm; do
  echo "=== $pkg ==="
  # тестовые каталоги без __init__.py: в sys.path попадает только test/, ядро - из venv
  ( cd "src/$pkg" && "$PYTEST" -v -p no:cacheprovider test )
done
echo "=== rob_box_harness ==="
# у harness test/ - пакет: importlib-режим, чтобы pytest не положил src/rob_box_harness в sys.path.
( cd src/rob_box_harness && "$PYTEST" -v -p no:cacheprovider --import-mode=importlib -o asyncio_mode=auto test )
echo "::endgroup::"

echo "::group::rob_box_music"
# Из корня репо через -c: каталог пакета не попадает в sys.path ни у pytest, ни у воркеров xdist (`python -c` кладёт
# в путь текущий каталог) - код только из venv. test_theme.py берёт библиотеку мелодий rob_box_mcp_tools,
# test_sample_pack_catalogs.py - замки resource_pack: это файлы робота с наложения.
"$PY" -m pip install -q pytest-xdist
( cd / && "$PY" -c "import rob_box_music as m; assert '/src/' not in m.__file__, m.__file__; print(m.__file__)" )
"$PYTEST" -c src/rob_box_music/pytest.ini -p no:cacheprovider -n 4 src/rob_box_music/test
echo "::endgroup::"

echo "::group::dry stand and console"
# Стенд, консоль и их тесты - файлы робота с наложения (rob_box_project#4932 шаг 7): здесь они идут на ядре под тестом.
# Тесты стенда сканируют и код ядра из venv (владельцы тулов и таблица вейков передаются явно).
"$PY" - <<'EOF'
import sys
sys.path.insert(0, "scripts/dialog")
import dry_stand, rob_box_dialog, rob_box_dialog_host.dialog_v2_ports as ports
assert dry_stand.core_installed()
for m in (rob_box_dialog, ports):
    assert "/src/" not in m.__file__, m.__file__
    print(m.__name__, "->", m.__file__)
EOF
"$PYTEST" -v -p no:cacheprovider tests/unit/dialog
"$PY" scripts/dialog/dry_marathon.py --acts 1 --list
echo "::endgroup::"

echo "::group::prompt budget"
# Промпт Личности - основа и правила ядра с персоной робота: ядро растёт, а потолок (knowledge.CONTEXT_BUDGET_TOKENS)
# краснел только на PR робота с пином (0.7.296, 0.7.318). --noconftest: conftest робота тянет ROS.
"$PYTEST" -v -p no:cacheprovider --noconftest src/rob_box_voice/test/unit/test_master_prompt_budget.py
echo "::endgroup::"
echo "сверки ядро ↔ робот: OK"
