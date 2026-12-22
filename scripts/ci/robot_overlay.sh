#!/usr/bin/env bash
# Наложить файлы робота (чекаут krikz/rob_box_project) на рабочую копию ядра для сверок «ядро ↔ робот» в CI.
#
# Зачем: часть тестов ядра сверяет ядро с файлами робота (профиль робота, rob_box_dialog_msgs, сценарии марафона,
# вердикт шага e2e_tool_match, хосты робота). До ADR-0167 Ш3/Ш5 они живут в репо ядра и идут на чекауте робота.
#
# Правило: НИ ОДИН файл ядра не перезаписывается. Каталоги ядра исключены целиком (иначе старые копии ядра из
# rob_box_project, пока они там есть, воскресили бы удалённые здесь файлы), остальное - --ignore-existing.
#
# Стенд и консоль диалога (scripts/dialog, scripts/dialogue) и их тесты (tests/unit/dialog) - файлы робота
# (rob_box_project#4932 шаг 7): копий здесь нет, наложение их приносит, и robot_cross_check.sh гоняет их на ядре
# под тестом. Спайк «речь в такт» ядра - scripts/rap_sync (у робота его нет).
#
#   bash scripts/ci/robot_overlay.sh <каталог чекаута робота>
set -euo pipefail
ROBOT="${1:?каталог чекаута rob_box_project}"
[ -d "$ROBOT/src" ] || { echo "нет $ROBOT/src - это не чекаут rob_box_project" >&2; exit 2; }
REV="$(git -C "$ROBOT" rev-parse HEAD 2>/dev/null || echo '?')"
rsync -a --ignore-existing \
  --exclude=/.git \
  --exclude=/.github/workflows \
  --exclude=/src/rob_box_core \
  --exclude=/src/rob_box_llm \
  --exclude=/src/rob_box_harness \
  --exclude=/src/rob_box_dialog \
  --exclude=/src/rob_box_dialog_host \
  --exclude=/src/rob_box_music \
  --exclude=/scripts/lint \
  --exclude=/scripts/ci/core_guards.sh \
  --exclude=/scripts/ci/robot_overlay.sh \
  --exclude=/packaging \
  --exclude=/pyproject.toml \
  --exclude=/pytest.ini \
  --exclude=/conftest.py \
  --exclude=/README.md \
  --exclude=/AGENTS.md \
  "$ROBOT/" ./
rm -rf -- "./${ROBOT#./}"
echo "наложены файлы робота rob_box_project@$REV"

# Пин ядра в Dockerfile робота - версия ЭТОГО ядра (rob_box_project#4932, #6858). Генератор каталога инструментов робота
# (tools/gen_tool_catalog.py) читает исходники из поставленного пакета и требует версию, равную пину голоса; в CI ядра
# стоит пакет под тестом, на PR - уже следующая версия. Сверки «ядро ↔ робот» идут так, как будет после подъёма пина.
# Каталога docker/ в ядре нет: правятся только файлы робота.
CORE_VERSION="$(sed -n -E 's/^version = "([0-9]+\.[0-9]+\.[0-9]+)"$/\1/p' pyproject.toml | head -n 1)"
[ -n "$CORE_VERSION" ] || { echo "нет version в pyproject.toml ядра" >&2; exit 2; }
PINNED="$(grep -rl --include=Dockerfile 'rob_box_dialog_core@v' docker 2>/dev/null || true)"
if [ -n "$PINNED" ]; then
  # shellcheck disable=SC2086  # пути Dockerfile робота без пробелов
  sed -i -E "s/(rob_box_dialog_core@v)[0-9]+\.[0-9]+\.[0-9]+/\1$CORE_VERSION/g" $PINNED
  echo "пин ядра в Dockerfile робота -> v$CORE_VERSION: $(echo $PINNED | wc -w) файл(ов)"
fi
