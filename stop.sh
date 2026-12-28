#!/usr/bin/env bash
# 停止协议端（persona-bridge）—— 停掉由 start.sh 拉起的本目录协议端。
#   ./stop.sh                     # 停 QQ 协议端
#   ./stop.sh 控制台              # 停连接控制台（:8000）
#   ./stop.sh QQ <uin>             # 停指定平台 + 账号
#   ./stop.sh 哔哩哔哩 <uid>
#   ./stop.sh 抖音 <uid>
#   ./stop.sh all                 # 停所有协议端 + 连接控制台
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HERE/数据"
RUNDIR="$DATA/运行"

# 平台物理标识只认 layer_path 一张表：平台名全项目统一中文全称，
# 单元前缀由 layer_path 统一声明，脚本不另抄别名映射。
PLAT_IMPORT='import sys; sys.path.insert(0, "'"$HERE"'/source/OneBot"); import layer_path as L'
check_platform() {
  if [ "$(python3 -c "$PLAT_IMPORT; print(1 if sys.argv[1] in L.平台们 else 0)" "$1")" = "1" ]; then
    echo "$1"
  else
    echo "不认识的平台：$1（用 QQ / 哔哩哔哩 / 抖音 / all）" >&2
    exit 2
  fi
}
unit_prefix() {
  python3 -c "$PLAT_IMPORT; print(L.单元前缀(sys.argv[1]))" "$1"
}

first_account() {
  local d
  for d in "$DATA/账号/$1"/*/; do
    [ -d "$d" ] || continue
    basename "$d"
    return 0
  done
  return 1
}

alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

stop_file() {
  local pidfile="$1" name pid
  name="$(basename "$pidfile" .pid)"
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  if ! alive "$pid"; then
    echo "（${name} 本来就没在跑）"
    rm -f "$pidfile"
    return 1
  fi
  echo "停止 ${name}（PID ${pid}）…"
  kill "$pid" 2>/dev/null || true
  for _ in $(seq 1 20); do
    alive "$pid" || break
    sleep 0.25
  done
  alive "$pid" && kill -9 "$pid" 2>/dev/null || true
  rm -f "$pidfile"
  echo "✅ ${name} 已停止"
  return 0
}

cmd="${1:-}"
case "$cmd" in
  控制台|面板|panel|web)
    pidfile="$RUNDIR/persona-bridge-panel.pid"
    if [ -f "$pidfile" ]; then
      stop_file "$pidfile" || true
    fi
    # 不只认 pid 文件：面板也可能是从 bridge_console.sh / 控制台入口.py 直接起的，
    # 那些路径不写 pid 文件；pid 文件过期时也只靠这里兜底。
    pids="$(pgrep -f -- "$HERE/source/console/server/service.py" 2>/dev/null || true)"
    if [ -n "$pids" ]; then
      echo "停止 persona-bridge-panel（PID $(echo "$pids" | tr '\n' ' ')）…"
      echo "$pids" | xargs -r kill 2>/dev/null || true
      sleep 1
      for p in $pids; do kill -9 "$p" 2>/dev/null || true; done
      echo "✅ persona-bridge-panel 已停止"
    fi
    rm -f "$pidfile"
    exit 0
    ;;
esac
if [ "$cmd" = "all" ]; then
  stopped=0
  if [ -d "$RUNDIR" ]; then
    for f in "$RUNDIR"/persona-bridge-*.pid; do
      [ -f "$f" ] || continue
      stop_file "$f" && stopped=$((stopped+1)) || true
    done
  fi
  echo "✅ 共停了 ${stopped} 个协议端"
  exit 0
fi

if [ $# -eq 0 ]; then
  canon="QQ"
  account="$(first_account "$canon")" || { echo "数据/账号/${canon}/ 下没有目录" >&2; exit 1; }
else
  canon="$(check_platform "$1")"
  if [ $# -ge 2 ]; then
    account="$2"
  else
    account="$(first_account "$canon")" || { echo "数据/账号/${canon}/ 下没有目录" >&2; exit 1; }
  fi
fi
prefix="$(unit_prefix "$canon")"
name="${prefix}@${account}"
pidfile="$RUNDIR/${name}.pid"

if [ -f "$pidfile" ]; then
  stop_file "$pidfile" || true
  exit 0
fi

# 没有 pid 文件时按入口路径 + 账号兜底找一次
case "$canon" in
  QQ)       entry="$HERE/source/QQ/protocol_layer/protocol_lib/account_start.py" ;;
  哔哩哔哩) entry="$HERE/source/哔哩哔哩/protocol_layer/protocol_lib/protocol_side.py" ;;
  抖音)     entry="$HERE/source/抖音/protocol_layer/protocol_lib/protocol_side.py" ;;
esac
pids="$(pgrep -f -- "$entry.*${account}" 2>/dev/null || true)"
if [ -n "$pids" ]; then
  echo "停止 ${name}（PID $(echo "$pids" | tr '\n' ' ')）…"
  echo "$pids" | xargs -r kill 2>/dev/null || true
  echo "✅ ${name} 已停止"
else
  echo "（${name} 本来就没在跑）"
fi
