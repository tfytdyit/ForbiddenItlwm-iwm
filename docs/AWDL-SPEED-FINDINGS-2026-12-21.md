# AWDL TX speed on Intel AC 9560 (iwm backend) — findings, 2026-12-21

Hardware: Lenovo Legion Y7000 2019, Intel Wireless-AC 9560 (2×2 802.11ac), macOS 26.7 (Tahoe), ForbiddenItlwm on the native iwm backend, AWDL station on 5 GHz.

All numbers below are from AirDrop transfers of the same 158 MB file (Mac → iPad) unless noted. QUIC figures come from `log show --predicate 'process == "sharingd"'`, driver counters from `ioreg -l -w0`.

## TL;DR

- The 2.2–2.6 MB/s plateau is **not** airtime, not the aggregate cap and not the driver. It is **sharingd's QUIC pacing: about 2,150 packets/s, one QUIC packet per 802.11 MPDU, average ~1,160–1,190 B (PMTU 1,484 B is not filled)**.
- Evidence:
  1. PHY is HT MCS7 2SS 20 MHz LGI = **130 Mbps**, and only ~28–30 % of the airtime is used.
  2. The TX queue is empty on most driver ticks; ~8.5-frame bursts arrive every ~4 ms — matching the QUIC packet rate, not the 12-MPDU cap.
  3. A raw UDP blast on `awdl0` pushed **15,167 frames through the driver in 1 s** (27,831 pkt/s offered, ring filled, 10,841 dropped, 0 faults): the stack/driver can feed ≥ 15,000 frames/s.
- S32 (`agg_time_limit` 4 → 8 ms) was a no-op: 2.20 MB/s, average run 5.32 / max 9 (S31: 5.39 / 12). Reverted to S31.
- Reverse direction (iPad → Mac) ran at **4.81 MB/s** — also ~30 % of PHY; there the limit looks like RTT 411 ms + 6 % out-of-order.
- Intel rates the 9560 at 1.73 Gbps (2×2 802.11ac, 160 MHz). 14 MB/s payload = 112 Mbps = 86 % of the current 130 Mbps PHY: needs SGI / 20 MHz VHT, 8–12-frame A-MPDUs and a sender that is not capped at 2,150 pkt/s.
- Hazard: after a reverse (iPad → Mac) transfer, the Mac's TX BA session (TID 7) was gone (`BaAccepted=No`, `BaBlock=1`, `BaAttempts` stuck at 9); a retry dropped to 0.35 MB/s and the next one crashed the firmware (`firmware-sw-error`, `TxReady=No`, en2 deauth, random MAC) → reboot.

## Stages S29–S32 (local commits, not pushed)

| Stage | Commit | Change | Result |
|---|---|---|---|
| S21 (baseline) | `0eed710` | agg limit 8 / time 4 ms / th 8 | 2.61 MB/s, 90 % BA ACK |
| S29 | `90293a9` | agg_frame_cnt_limit 8 → 12 | 2.65 MB/s (same as S21 within noise) |
| S30 | `aca28ec` | answer the peer's ADDBA request (TID 3) from the tick, accept it | ACK 88.7 % but no RX BA in firmware → 1.33 MB/s |
| S31 | `f6770e7` | set up the firmware RX BA session for the peer ADDBA (remove on peer DELBA) | 2.61 / 2.50 / 2.48 MB/s; aggregate share 24.0 %; avg 5.39, max 12; 88.8 % ACK |
| S32 | `0f3fe45` | agg_time_limit 4 ms → 8 ms only | 2.20 MB/s; avg 5.32, max 9; 89.8 % ACK; **no effect → reverted** |

Current EFI kext is S31 (md5 `2165d1294f94002bda4fdd5d258ceb65`). The S32 binary (md5 `4af25373777475a8f9e662ed80a8e194`) is kept only as a backup.

## S31 baseline in numbers (transfer 125429D7, 158,593,084 B / 63.94 s)

- QUIC: 136,430 packets over 63.94 s → ~2,130 pkt/s, mean ~1,160 B; rtt 27 ms, retrans 0, out-of-order 789 B.
- Driver TX: `TxAggBaRuns` +6,104, Txed 32,908, Acked 29,222 (88.8 %), ZeroAcked 673 → 24.0 % of the frames went through A-MPDUs, the rest single.
- Rate: `TxLastAggRunRate = 49423 = 0xC10F` → HT MCS7, 2 SS, 20 MHz, LGI = **130 Mbps**.
- `ItlwmAWDLTxDepthBins` = 95,640 / 16,244 / 30,283 / 40,786 / 21,779 / 13,992 / 7,076 / 3,852 / 4,346 (233,998 total): bin 0 = empty-queue pops (95,640); bins 1–8 = 138,358 frames sent. 16,244 busy ticks, 8.5 frames per busy tick → the driver is fed ~2,150 frames/s in ~8.5-frame bursts about every 4 ms — the same number as the QUIC packet rate.
- Airtime: ~28–30 % of 130 Mbps → the link is idle roughly 70 % of the time.
- Aggregate runs average 5.39 against a 12-MPDU cap: the 4 ms tick timer ends the run, not the cap.

## Raw UDP blast on awdl0 (1 s, 22:32) — how much the stack can feed

1,200 B UDP datagrams to the iPad's AWDL link-local address (`fe80::ec90:86ff:feef:6bf6%awdl0`, nDP neighbor `ee:90:86:ef:6b:f6`) at 27,831 pkt/s for 1 s:

- `TxAccepted` +15,167; `TxDropped` +10,841 (ring full); `TxQueued` topped at 192 (= TxWindowLimit); `Faults` 0.
- **The driver/stack can supply ≥ 15,000 frames/s.** The ~2,150 pkt/s cap sits above the driver, in sharingd's QUIC pacing.
- Clean-up: frames to an unlistened port are never ACKed; the driver drained them as failures at ~46 frames/s. `TxQueued=0`, DataTx 141,681 = 152,522 − 10,841, Faults 0 — no side effects, system clean.

## S32 — the tick timer is dead as a knob

- 22:30:26–22:31:41, transfer 66083484: 2,204,668 B/s = **2.20 MB/s**, 71.947 s, 136,948 packets → 1,903 pkt/s, rtt 27 ms, retrans 0, out-of-order 4,552 B.
- avg run 5.32 (S31 5.39), max 9 (S31 12), Acked 34,234 (89.8 %), ZeroAcked 767, aggregate share 27.8 %.
- Depth bins 47,754 / 16,736 / 31,854 / 43,009 / 23,487 / 15,329 / 6,940 / 0 / 0 → 16,736 busy ticks, 8.21 frames/tick, ~223 bursts/s.
- Doubling the collection window changed nothing; S22's 4.56 MB/s (limit 16 + 8 ms) was not reproduced and S22 had crashed the firmware afterwards.
- BA churn during S32: BaAnsSeen 105, BaRxAddOK 32, BaRxRemoved 31, DelbaRx 16, DelbaTx 21, BaAttempts 22, BaAnswers 22, BaAccepted=Yes at the end, Faults 0.

## Reverse direction (iPad → Mac): 4.81 MB/s

- 337,258,146 B, 233,713 packets → 3,339 pkt/s, mean 1,443 B (PMTU 1,484: filled), rtt 0.411 s, retrans 0, out-of-order 20,201,888 B (6 %).
- Also ~30 % of PHY. Limit there: 411 ms rtt plus 6 % out-of-order (both shrink the QUIC congestion window), half-duplex sharing with the infrastructure link on channel 149 (80 MHz), and AWDL slot hopping (1 of 16 slots per channel visit).

## Incident: TX BA lost → firmware-sw-error (22:03–22:10)

- Right after the reverse transfer the Mac's TX BA for TID 7 was gone: DelbaLastReason=1, BaAccepted=No, BaBlock=1, BaAttempts stopped at 9 → the next send collapsed to 0.35 MB/s.
- 22:07 resend: `ITLAWDLCoexFaults=1`, FaultReason=`firmware-sw-error`, Stage=`firmware-fault-disabled`, LastError=5, TxReady=No; en2 lost association with a random MAC → reboot required.
- After reboot: S31 works again — 2.48 MB/s (158,593,084 B / 63.94 s, rtt 27 ms, retrans 0, out-of-order 789 B), aggregate share 24.0 %, avg 5.39, max 12, Acked 88.8 %, ZeroAcked 673.
- Open: BA re-establishment after a reverse transfer; and aggregate runs beyond ~12 MPDUs / long collection windows crash the 9560 firmware (S22).

## Rate ladder — what 14 MB/s would need

| Mode (2 SS) | PHY |
|---|---|
| HT MCS7 20 MHz LGI (today) | 130 Mbps |
| HT MCS7 20 MHz SGI | 144.4 Mbps |
| VHT MCS8/9 20 MHz SGI | 192.5 Mbps |
| VHT 40 MHz | 433.3 Mbps |
| VHT 80 MHz | 866.7 Mbps |
| VHT 160 MHz | 1.73 Gbps |

Intel's ratings for the AC 9560: 1.73 Gbps at 160 MHz, 866.7 at 80 MHz, 192.5 at 20 MHz VHT (SGI).

14 MB/s payload = 112 Mbps = **86 % of today's 130 Mbps PHY** — unreachable at 30 % airtime; it needs 70–85 % airtime. A 1,190 B average frame also leaves ~20 % on the table versus the 1,484 B PMTU.

## Planned next steps

0. Baseline: parallel multi-file AirDrop (more than one QUIC stream), reverse-direction baseline, one unit for everything (bytes/s, pkt/s × frame length, airtime share).
1. PHY: S33 short guard interval (bit 13) → 144.4 Mbps; S34 20 MHz VHT MCS8/9 → 192.5 Mbps; driver-side packing so A-MPDUs are 8–12 frames; cleaner channel.
2. Sender: tick 2 ms → 1 ms to cut rtt; zero out RX reordering / watch RX BA DELBA churn; watch in-flight bytes (pkt/s × rtt: now ~54 packets, target ~270); check ECN.
3. Acceptance: every step has to complete a 158 MB AirDrop at 70–85 % airtime and ~10,000 QUIC pkt/s.

## Files

- EFI kext: reverted to S31 (md5 `2165d1294f94002bda4fdd5d258ceb65`).
- Commits S24–S32 exist only on the Mac (branch `awdl-s29`, HEAD `0f3fe45`); GitHub `awdl-speed` is still at S23 (`9927494`). This document is the first part of the S24–S32 work that is on GitHub.
- Full local log (Chinese): `AWDL-提速进展-20261220.md` §30–§34.