# awdl-airdrop — 按网段自动选择 AirDrop 传输接口

macOS 的隔空投送在 `awdl0`（AWDL 专用接口）和普通 Wi-Fi 接口（如 `en2`）之间自动选路。
在某些黑苹果 / itlwm 环境下，`awdl0` 上的数据面会周期性停住；而普通 Wi-Fi 接口完全正常。
这个工具用 pf 规则把 AirDrop 的流量引导到更合适的那条路上，并且按“对端是否在同一网段”自动切换。

## 实测数据（Intel AC 9560 / macOS 26 / 同一台 iPad）

| 路径 | 数据量 | 耗时 | 速率 | RTT | 重传 |
|---|---|---|---|---|---|
| awdl0 + QUIC（默认选择） | 21.4 MB | 301.6 s | 70 KB/s | 10.4 s | 0 |
| awdl0 + QUIC（另一信道） | 9.1 MB | 83.4 s | 109 KB/s | 104 ms | 0 |
| awdl0 + TCP 8770 | 181 MB | 70.9 s | 2.56 MB/s | 30 ms | 0.12% |
| en2 + QUIC（同一 AP） | 180 MB | 17.2 s | **10.9 MB/s** | 6 ms | 0 |

停顿期间驱动发送队列为空（`TxQueued = 0`，`TxDataAgeMS` 持续累加到 18 秒），
停顿间隔呈 4/7/12/18/36 秒的指数退避形态，属于 QUIC 的 PTO 退避，
不是发送队列饥饿，也不是射频丢包。因此把数据面从 `awdl0` 挪到 `en2` 能直接消除停顿。

## 两个模式

- **lan**：封掉 `awdl0` 上除 mDNS(5353) 外的全部出向 UDP，AirDrop 改用 `en2`。适用于两台设备在同一个 Wi-Fi。
- **awdl**：清空规则，回到原生行为，走 `awdl0`。适用于两台设备不在同一网络（此时只有 AWDL 可用）。

守护进程每 10 秒检查一次：解析对端的 mDNS 名字（默认 `ipad.local`），
如果解析出的地址与本机 Wi-Fi 接口在同一网段就选 `lan`，否则选 `awdl`。
判定不依赖 ICMP，对端休眠不会误切；切到 `awdl` 需要连续两次判定（约 20 秒）以抑制抖动。

## 安装

需要 root：

```sh
sudo sh install.sh
```

安装内容：

```
/usr/local/bin/awdl-airdrop-mode          手动切换
/usr/local/bin/awdl-airdrop-autoswitch    守护脚本
/usr/local/etc/awdl-airdrop.conf          对端地址配置
/usr/local/etc/awdl-airdrop-lan.pf        lan 模式规则
/Library/LaunchDaemons/local.awdl-airdrop.autoswitch.plist
```

## 使用

```sh
awdl-airdrop-mode status    # 看当前规则和 pf 状态
awdl-airdrop-mode lan       # 立即切到 en2
awdl-airdrop-mode awdl      # 立即回到原生 AWDL
```

自动切换的状态可以随时查看：

```sh
cat /tmp/awdl-airdrop.state
tail -f /var/log/awdl-airdrop.log
```

## 配置

`/usr/local/etc/awdl-airdrop.conf`：

```sh
HOST=ipad.local        # 对端的 Bonjour 名字（优先使用）
ADDR=192.168.1.20      # 固定地址兜底（可选）
```

对端改名后（设置 → 通用 → 关于本机 → 名称）只需要改 `HOST=`，不用重装。

## 卸载

```sh
sudo launchctl bootout system/local.awdl-airdrop.autoswitch
sudo rm -f /Library/LaunchDaemons/local.awdl-airdrop.autoswitch.plist \
           /usr/local/bin/awdl-airdrop-mode \
           /usr/local/bin/awdl-airdrop-autoswitch \
           /usr/local/etc/awdl-airdrop.conf \
           /usr/local/etc/awdl-airdrop-lan.pf
sudo pfctl -a airdrop-awdl -f /dev/null
```

## 注意

- 这是系统层的工作流，不是驱动改动。它改变的是 AirDrop 走哪个接口，不改变 AWDL 本身的能力。
- 封掉 `awdl0` 的 UDP 之后，AirDrop **不会**回退到 TCP 8770：如果同时把对端的局域网路径也封掉，传输会完全无法建立。所以只封 `awdl0`、保留局域网。
- 两台设备不在同一网络时，本工具不会让 AWDL 变快，只是让 AWDL 保持可用。
- pf 规则在重启后需要重新载入；守护进程随系统启动会自动处理。
