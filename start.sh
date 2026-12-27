#!/usr/bin/env bash
# 启动协议端（persona-bridge）—— 直接拉起本目录 source/ 下的协议端，不依赖 systemd 单元。
#
#   ./start.sh                    # 起 QQ 协议端（:3000）+ 连接控制台（:8000）—— 最常用
#   ./start.sh all                 # 起控制台 + 全部平台（QQ / 哔哩哔哩 / 抖音）的所有账号
#   ./start.sh status              # 看现在跑没跑
#   ./start.sh 控制台              # 只起连接控制台（:8000）
#   ./start.sh qq <uin>           # 起指定平台 + 账号
#   ./start.sh bili <uid>
#   ./start.sh dy  <uid>
#
# 平台：qq / bili（哔哩哔哩） / dy（抖音）
# 账号：QQ 号 / 平台 uid。不传就取 数据/账号/QQ/ 下第一个目录名。
#
# 所有路径都从本脚本所在目录推出来，整个目录挪到哪都能用。
# 停：./stop.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# 选一个真的装了 yaml + ruamel 的 Python（PATH 里第一个 python3 可能是别的，依赖不全）
pick_python() {
  local c
  if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return 0; fi
  for c in "$HERE/.venv/bin/python" "$HERE/../.venv/bin/python" "$HERE/../.venv/bin/python3" python3 /usr/bin/python3 python; do
    if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then
      if "$c" -c 'import yaml, ruamel.yaml' >/dev/null 2>&1; then echo "$c"; return 0; fi
    fi
  done
  command -v python3 >/dev/null 2>&1 && echo python3 || echo python
}
PY="$(pick_python)"

DATA="$HERE/数据"
LOGDIR="$DATA/日志"
RUNDIR="$DATA/运行"

# 平台名 -> 规范平台名（也是 数据/账号/ 下的目录名）
canon_platform() {
  case "$1" in
    qq|QQ)               echo "QQ" ;;
    bili|哔哩|哔哩哔哩)   echo "哔哩哔哩" ;;
    dy|抖音)             echo "抖音" ;;
    *) echo "不认识的平台：$1（用 qq / bili / dy）" >&2; exit 2 ;;
  esac
}

# 规范平台名 -> pid/日志文件名前缀
unit_prefix() {
  case "$1" in
    QQ)       echo "persona-bridge-qq" ;;
    哔哩哔哩) echo "persona-bridge-bili" ;;
    抖音)     echo "persona-bridge-dy" ;;
    *) echo "不认识的平台：$1" >&2; exit 2 ;;
  esac
}

# 从账号信息.yaml 读 端口
read_port() {
  local file="$1" fallback="$2" val=""
  if [ -f "$file" ]; then
    val="$(sed -n 's/^端口:[[:space:]]*//p' "$file" | head -1 | tr -d "'\"[:space:]")"
  fi
  if [[ "$val" =~ ^[0-9]+$ ]]; then echo "$val"; else echo "$fallback"; fi
}

# 第一个账号目录
first_account() {
  local plat_dir="$1" d
  for d in "$DATA/账号/$plat_dir"/*/; do
    [ -d "$d" ] && [ -f "$d/账号信息.yaml" ] && basename "$d" && return 0
  done
  return 1
}

alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

# ---- 脱离终端：关掉终端窗口不能把服务一起带走 ----
# 桌面环境的终端窗口通常有自己的 systemd app scope 的 cgroup，关窗时整组被杀 ——
# 只 setsid 换会话也不够（还在那个 cgroup 里）。优先把服务放进独立的 user transient scope；
# 用户 systemd 总线不可用时退回 setsid + 忽略 SIGHUP。
用户systemd可用() {
  local rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  command -v systemd-run >/dev/null 2>&1 || return 1
  [ -S "$rt/bus" ] || [ -S "$rt/systemd/private" ] || return 1
  XDG_RUNTIME_DIR="$rt" DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$rt/bus}" \
    systemctl --user show-environment >/dev/null 2>&1
}

# 启动脱离 <日志> <pid文件> <工作目录> <命令...>
启动脱离() {
  local logfile="$1" pidfile="$2" workdir="$3"; shift 3
  local rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  if 用户systemd可用; then
    (
      cd "$workdir"
      XDG_RUNTIME_DIR="$rt" DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$rt/bus}" \
        systemd-run --user --scope --quiet --collect \
          bash -c 'trap "" HUP; echo $$ > "$1"; shift; exec "$@"' _ "$pidfile" "$@"
    ) >> "$logfile" 2>&1 < /dev/null &
    return 0
  fi
  (
    cd "$workdir"
    setsid bash -c 'trap "" HUP; echo $$ > "$1"; shift; exec "$@"' _ "$pidfile" "$@" \
      >> "$logfile" 2>&1 < /dev/null &
  )
}

# 读 yaml 标量行：read_scalar <文件> <键> [默认]
read_scalar() {
  local file="$1" key="$2" fallback="${3:-}" val=""
  if [ -f "$file" ]; then
    val="$(sed -n "s/^${key}:[[:space:]]*//p" "$file" | head -1 | tr -d "'\"[:space:]")"
  fi
  if [ -n "$val" ]; then echo "$val"; else echo "$fallback"; fi
}

# 连接控制台（:8000，源码/console/server/服务.py）
start_panel() {
  local name="persona-bridge-panel"
  local entry="$HERE/source/console/server/service.py"
  local workdir="$HERE/source/console/server"
  local cfgfile="$HERE/source/console/console_config.yaml"
  local pidfile="$RUNDIR/${name}.pid"
  local logfile="$LOGDIR/${name}.log"
  local port pid ok

  [ -f "$entry" ] || { echo "找不到连接控制台入口：$entry" >&2; return 1; }

  if [ -f "$pidfile" ]; then
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    if alive "$pid"; then
      echo "✅ ${name} 已在运行（PID ${pid}）"
      return 0
    fi
    rm -f "$pidfile"
  fi

  mkdir -p "$LOGDIR" "$RUNDIR"
  port="$(read_scalar "$cfgfile" "监听端口" 8000)"
  # 端口已经有人在听但 pid 文件里不是活着的那个 → 说明是别处起的（比如 bridge_console.sh）。
  # 这时再起一个只会 bind 失败，干脆说清楚，让用户先 ./stop.sh 控制台。
  if curl --noproxy '*' -s -m 1 -o /dev/null "http://127.0.0.1:${port}/" 2>/dev/null; then
    other="$(pgrep -f -- "$entry" 2>/dev/null | tr '\n' ' ' || true)"
    echo "ℹ 端口 ${port} 已经有面板在应答${other:+（PID ${other}）}；它不在 pid 文件里时先 ./stop.sh 控制台 再启动"
    return 0
  fi
  echo "启动 ${name}（入口 $entry，端口 ${port}）…"
  启动脱离 "$logfile" "$pidfile" "$workdir" "$PY" "$entry" --不开浏览器

  for _ in 1 2 3 4 5 6 7 8 9 10; do
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    alive "$pid" && break
    sleep 0.5
  done
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  if ! alive "$pid"; then
    echo "⚠ ${name} 没起来，看日志：$logfile" >&2
    [ -f "$logfile" ] && tail -n 15 "$logfile" >&2 || true
    rm -f "$pidfile"
    return 1
  fi
  echo "✅ ${name} 已启动（PID ${pid}）"

  ok=0
  for _ in $(seq 1 40); do
    if curl --noproxy '*' -s -m 1 -o /dev/null "http://127.0.0.1:${port}/" 2>/dev/null; then
      ok=1; break
    fi
    alive "$pid" || break
    sleep 0.5
  done
  if [ "$ok" = "1" ]; then
    echo "✅ 端口 ${port} 已就绪：http://127.0.0.1:${port}/"
    return 0
  fi
  echo "ℹ ${name} 进程在跑（PID ${pid}），但端口 ${port} 还没应答；看日志：$logfile"
  return 0
}

cmd="${1:-}"
if [ "$cmd" = "status" ]; then
  echo "===== persona-bridge 协议端状态 ====="
  found=0
  if [ -d "$RUNDIR" ]; then
    for f in "$RUNDIR"/persona-bridge-*.pid; do
      [ -f "$f" ] || continue
      found=1
      name="$(basename "$f" .pid)"
      pid="$(cat "$f" 2>/dev/null || true)"
      if alive "$pid"; then
        echo "  ✅ ${name} 运行中（PID ${pid}）"
      else
        echo "  ⚠ ${name} 未运行（残留 pid 文件：$f）"
      fi
    done
  fi
  [ "$found" = "1" ] || echo "  （没有在跑的协议端）"
  exit 0
fi

case "$cmd" in
  控制台|面板|panel|web)
    start_panel
    exit $?
    ;;
  all|全部)
    start_panel || true
    rc=0
    for plat_dir in "QQ" "哔哩哔哩" "抖音"; do
      [ -d "$DATA/账号/$plat_dir" ] || continue
      case "$plat_dir" in
        QQ)       plat_arg="qq" ;;
        哔哩哔哩) plat_arg="bili" ;;
        抖音)     plat_arg="dy" ;;
      esac
      for d in "$DATA/账号/$plat_dir"/*/; do
        [ -d "$d" ] || continue
        [ -f "$d/账号信息.yaml" ] || continue
        acct="$(basename "$d")"
        "$HERE/start.sh" "$plat_arg" "$acct" || rc=1
      done
    done
    exit $rc
    ;;
esac

# 不带参数：连同连接控制台（:8000）一起拉起
if [ $# -eq 0 ]; then
  start_panel || true
fi

# 参数：./start.sh [平台] [账号]，账号不传 -> 数据/账号/<平台>/ 下第一个目录
if [ $# -eq 0 ]; then
  platform="qq"
  canon="$(canon_platform "$platform")"
  account="$(first_account "$canon")" || { echo "数据/账号/${canon}/ 下没有目录，没法起" >&2; exit 1; }
else
  platform="$1"
  canon="$(canon_platform "$platform")"
  if [ $# -ge 2 ]; then
    account="$2"
  else
    account="$(first_account "$canon")" || { echo "数据/账号/${canon}/ 下没有目录，没法起" >&2; exit 1; }
  fi
fi
prefix="$(unit_prefix "$canon")"
name="${prefix}@${account}"
pidfile="$RUNDIR/${name}.pid"
logfile="$LOGDIR/${name}.log"

# 已经在跑就不重复拉
if [ -f "$pidfile" ]; then
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  if alive "$pid"; then
    echo "✅ ${name} 已在运行（PID ${pid}）"
    exit 0
  fi
  rm -f "$pidfile"
fi

# 找同目录下的协议端入口、工作目录、参数
case "$canon" in
  QQ)
    entry="$HERE/source/QQ/protocol_layer/protocol_lib/account_start.py"
    workdir="$HERE/source/QQ/protocol_layer"
    args=("$account")
    default_port=3000
    ;;
  哔哩哔哩)
    entry="$HERE/source/bilibili/protocol_layer/protocol_lib/protocol_side.py"
    workdir="$HERE/source/bilibili/protocol_layer"
    args=(--账号 "$account")
    default_port=4000
    ;;
  抖音)
    entry="$HERE/source/douyin/protocol_layer/protocol_lib/protocol_side.py"
    workdir="$HERE/source/douyin/protocol_layer"
    args=(--账号 "$account")
    default_port=5000
    ;;
esac

if [ ! -f "$entry" ]; then
  echo "找不到协议端入口：$entry" >&2
  exit 1
fi

mkdir -p "$LOGDIR" "$RUNDIR"
port="$(read_port "$DATA/账号/${canon}/${account}/账号信息.yaml" "$default_port")"

echo "启动 ${name}（平台=${canon} 账号=${account}）…"
echo "  入口：$entry（端口 ${port}）"
# 新会话脱离终端；$$ 写进 pid 文件后再 exec，保证记下的是协议端自己的 PID
启动脱离 "$logfile" "$pidfile" "$workdir" "$PY" "$entry" "${args[@]}"

# 等它起来（进程层面）
for _ in 1 2 3 4 5 6 7 8 9 10; do
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  alive "$pid" && break
  sleep 0.5
done
pid="$(cat "$pidfile" 2>/dev/null || true)"
if ! alive "$pid"; then
  echo "⚠ ${name} 没起来，看日志：$logfile" >&2
  [ -f "$logfile" ] && tail -n 15 "$logfile" >&2 || true
  rm -f "$pidfile"
  exit 1
fi

echo "✅ ${name} 已启动（PID ${pid}）"

# 探测动作接口 —— 协议端起来后还要等载荷注入才会连上，所以端口没开不算失败
ready=0
for _ in 1 2 3 4 5 6; do
  if curl --noproxy '*' -s -m 2 -o /dev/null "http://127.0.0.1:${port}/" 2>/dev/null; then
    ready=1; break
  fi
  sleep 1
done
if [ "$ready" = "1" ]; then
  echo "✅ 动作接口 :${port} 已就绪，可以直接调了"
else
  echo "ℹ 动作接口 :${port} 暂时还没开 —— 协议端在等「平台主进程被注入」，就绪后会自动开，不用再启动。"
fi
exit 0
