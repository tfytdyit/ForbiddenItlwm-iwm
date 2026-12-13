#!/bin/sh
# awdl-airdrop-autoswitch — 按对端是否在同一网段，自动选择 AirDrop 的传输接口
#
#   lan  : 封掉 awdl0 上的 UDP，AirDrop 走普通 Wi-Fi 接口（en2）
#   awdl : 清空规则，回到原生 AWDL
#
# 判定依据：对端 mDNS 名字解析出的地址是否与本机 Wi-Fi 接口同网段。
# 不依赖 ICMP，对端休眠不会误判；切到 awdl 需连续两次判定（约 20 秒）以抑制抖动。

CONF="${AWDL_AIRDROP_CONF:-/usr/local/etc/awdl-airdrop.conf}"
RULES="${AWDL_AIRDROP_RULES:-/usr/local/etc/awdl-airdrop-lan.pf}"
IFACE="${AWDL_AIRDROP_IFACE:-en2}"
EMPTY="/tmp/awdl-airdrop-empty.pf"
STATEFILE="/tmp/awdl-airdrop.state"
LOG="${AWDL_AIRDROP_LOG:-/var/log/awdl-airdrop.log}"

[ -f "$EMPTY" ] || : > "$EMPTY"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
log "started, rules=$RULES iface=$IFACE"

streak=0

while true; do
  HOST=""; ADDR=""
  [ -f "$CONF" ] && . "$CONF"

  myip=$(ipconfig getifaddr "$IFACE" 2>/dev/null)
  mynet=""
  [ -n "$myip" ] && mynet=$(echo "$myip" | cut -d. -f1-3)

  resolved=""
  [ -n "$HOST" ] && resolved=$(ping -c 1 -W 1500 "$HOST" 2>/dev/null | head -1 | sed -n 's/.*(\([0-9][0-9.]*\)).*/\1/p')
  [ -z "$resolved" ] && [ -n "$ADDR" ] && resolved="$ADDR"

  want="awdl"
  if [ -n "$resolved" ] && [ -n "$mynet" ]; then
    case "$resolved" in
      "$mynet".*) want="lan" ;;
    esac
  fi
  if [ "$want" = "awdl" ] && [ -n "$resolved" ] && ping -c 1 -W 1500 "$resolved" >/dev/null 2>&1; then
    want="lan"
  fi

  cur=$(cat "$STATEFILE" 2>/dev/null)
  if [ "$want" = "awdl" ]; then streak=$((streak+1)); else streak=0; fi

  if [ "$want" != "$cur" ]; then
    if [ "$want" = "lan" ]; then
      pfctl -a airdrop-awdl -f "$RULES" >/dev/null 2>&1
      pfctl -E >/dev/null 2>&1
      echo "lan" > "$STATEFILE"
      streak=0
      log "mode=lan peer=$resolved local=$myip (same subnet)"
    elif [ $streak -ge 2 ]; then
      pfctl -a airdrop-awdl -f "$EMPTY" >/dev/null 2>&1
      echo "awdl" > "$STATEFILE"
      log "mode=awdl peer=$resolved local=$myip (different subnet)"
    fi
  fi

  sleep 10
done
