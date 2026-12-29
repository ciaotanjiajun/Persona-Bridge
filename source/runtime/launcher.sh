#!/usr/bin/env bash
# 连接控制台 · 快捷入口（Linux / macOS）
# 优先使用 Bot 根下的共用入口；独立部署兼容原快捷入口。
# 这里只负责「找到 python」和「把参数原样递过去」，别在这儿加业务。
set -euo pipefail
# 真身在 source/runtime/（对齐 nrm packages/runtime/launcher.sh）；HERE 归到 Bridge 根
HERE="$(cd "$(dirname "$0")/../.." && pwd)"

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in "$HERE/.venv/bin/python" "$HERE/../.venv/bin/python" python3 /usr/bin/python3 python; do
    if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then
      if "$c" -c 'import yaml, ruamel.yaml' >/dev/null 2>&1; then PY="$c"; break; fi
    fi
  done
  if [ -z "$PY" ]; then
    if command -v python3 >/dev/null 2>&1; then PY=python3
    elif command -v python >/dev/null 2>&1; then PY=python
    else
      echo "找不到 python3（需要 3.8+ 且装好 requirements.txt 的依赖）：装一个，或用 PYTHON=/path/to/python3 ./bridge_console.sh 指定" >&2
      exit 127
    fi
  fi
fi

if [ -f "$HERE/../run_bridge.py" ]; then
  exec "$PY" "$HERE/../run_bridge.py" open-bridge "$@"
fi
exec "$PY" "$HERE/source/console/scripts/console_entry.py" 连接 "$@"
