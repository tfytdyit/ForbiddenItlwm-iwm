#!/bin/sh
# awdl-airdrop-mode — 手动切换 AirDrop 接口选择模式
#   lan    : 封掉 awdl0 的 UDP，走普通 Wi-Fi（en2）
#   awdl   : 清空规则，回到原生 AWDL
#   status : 查看当前规则与 pf 状态
# 需要 root；用 sudo 运行，或让它通过 osascript 弹密码框。

RULES="${AWDL_AIRDROP_RULES:-/usr/local/etc/awdl-airdrop-lan.pf}"
EMPTY="/tmp/awdl-airdrop-empty.pf"
STATEFILE="/tmp/awdl-airdrop.state"

apply_rules() {
  pfctl -a airdrop-awdl -f "$1" 2>/dev/null
  pfctl -E 2>/dev/null
}

show() {
  echo "--- mode ---"
  cat "$STATEFILE" 2>/dev/null || echo "unknown (daemon not running?)"
  echo "--- rules ---"
  pfctl -a airdrop-awdl -sr 2>/dev/null
  echo "--- pf ---"
  pfctl -s info 2>/dev/null | head -2
}

case "$1" in
  lan)
    if [ "$(id -u)" -ne 0 ]; then
      exec osascript -e "do shell script \"$0 lan\" with administrator privileges"
    fi
    [ -f "$EMPTY" ] || : > "$EMPTY"
    apply_rules "$RULES"; echo lan > "$STATEFILE"; show ;;
  awdl)
    if [ "$(id -u)" -ne 0 ]; then
      exec osascript -e "do shell script \"$0 awdl\" with administrator privileges"
    fi
    [ -f "$EMPTY" ] || : > "$EMPTY"
    apply_rules "$EMPTY"; echo awdl > "$STATEFILE"; show ;;
  status)
    show ;;
  *)
    echo "usage: $0 lan | awdl | status" >&2; exit 1 ;;
esac
