#!/bin/sh
# install.sh — 安装 awdl-airdrop 工具与开机自启的切换守护进程
# 需要 root：sudo sh install.sh
set -e

HERE=$(cd "$(dirname "$0")" && pwd)
BIN=/usr/local/bin
ETC=/usr/local/etc
DAEMON=/Library/LaunchDaemons/local.awdl-airdrop.autoswitch.plist
LABEL=local.awdl-airdrop.autoswitch

if [ "$(id -u)" -ne 0 ]; then
  echo "please run with sudo: sudo sh $0" >&2
  exit 1
fi

mkdir -p "$BIN" "$ETC"

install -m 755 "$HERE/awdl-airdrop-autoswitch.sh" "$BIN/awdl-airdrop-autoswitch"
install -m 755 "$HERE/awdl-airdrop-mode.sh"      "$BIN/awdl-airdrop-mode"
install -m 644 "$HERE/awdl-airdrop-lan.pf"       "$ETC/awdl-airdrop-lan.pf"

if [ ! -f "$ETC/awdl-airdrop.conf" ]; then
  cat > "$ETC/awdl-airdrop.conf" <<'CONF'
# 对端设备的 Bonjour 名字，优先使用（在本机可用 ping <名字> 验证）
HOST=ipad.local
# 固定地址兜底，可留空
ADDR=
CONF
  echo "created $ETC/awdl-airdrop.conf"
fi

cat > "$DAEMON" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>$BIN/awdl-airdrop-autoswitch</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
</dict>
</plist>
PLIST

chown root:wheel "$DAEMON"
chmod 644 "$DAEMON"

launchctl bootout "system/$LABEL" 2>/dev/null || true
launchctl bootstrap system "$DAEMON"

sleep 3
echo "--- daemon ---"
launchctl print "system/$LABEL" 2>/dev/null | grep -E "state|pid" | head -3
echo "--- log ---"
tail -5 /var/log/awdl-airdrop.log 2>/dev/null || echo "(no log yet)"
echo "--- rules ---"
pfctl -a airdrop-awdl -sr 2>/dev/null
echo "--- pf ---"
pfctl -s info 2>/dev/null | head -2
