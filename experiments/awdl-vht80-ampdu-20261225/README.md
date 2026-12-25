# iwm AWDL VHT80 2x2 A-MPDU / LQ experiment (2026-12-25)

Base: `v0.8.0-alpha.2` (`320e624`) + `-itlvht80` (`2df5672`).

## Working baseline

- Opt-in `-itlvht80` with `-itlawdliwmht -itlawdliwm2x2` on 80 MHz association.
- VHT80 2SS MCS9 SGI per-frame rate `0x0400f019`, station flags
  `FAT_EN_80MHZ | MIMO_EN_MIMO2`, HT20 fallback.
- Mac -> iPad 3.25 MB/s (vs 2.39 on alpha.2), iPad -> Mac 4.24 MB/s.
- Wi-Fi stays connected and no firmware fault.

## Ported from LLuptak NekoDrop PR #729 (experimental, not merged)

- `-itlawdliwmba`: ADDBA request on TID 7, ADD_STA enables TID7 on
  `IWM_MONITOR_STA_ID`, queue 17 (`FIRST_AGG_TX_QUEUE + 7`) with aggregate=1.
- `-itlv80lq`: `IWM_LQ_CMD` on the monitor station: VHT80 2SS MCS9 SGI BCC top
  rate `0x0400f019`, 2SS MCS9..4, 1SS MCS7..2, OFDM fallback, `agg_time_limit=4000`,
  `agg_frame_cnt_limit=8` (63 was also tried).
- QoS TID7 conversion for AWDL unicast data, separate `awdlBaSeq` starting at 0,
  BA notification parsing, and aggregation diagnostics.

## Findings (monitor-station attempt)

1. Installing LQ before the first unicast breaks AirDrop discovery (Bonjour).
   Deferring LQ until the first unicast avoids it.
2. LDPC is not the cause of the BA failure (`txed_2_done=0` with or without).
3. The BA session state (`awdlBaAccepted`/`awdlBaAttempts`) survived AWDL
   teardown. On the next session the driver skipped ADDBA, enabled TID7 and
   installed LQ against a session the peer no longer had, causing
   `firmware-sw-error`. Resetting BA state in `iwm_awdl_tx_reset()` removes
   the immediate firmware fault and allows a fresh ADDBA each session.
4. With BA re-negotiated and aggregation running on the monitor station, the
   peer still returned zero-bitmap BA / `txed_2_done=0` for every aggregate:
   - `TxAggBaRuns=162473`, `TxAggBaTxed=1081295`, `TxAggBaAcked=0`
   - `IwmBaNotifAcked=0`, `BitmapLo/Hi=0`, `Txed=5..7`
   - `CoexDataOK=11130` / `CoexDataTx=55019` (~20%)
   - after ~1.08M MPDUs `firmware-sw-error` fires again.
   Only non-aggregated fallback succeeds, which explains the very low speed.
5. LLuptak's working Windows path differs architecturally: dedicated peer
   station (sta_id 3), dedicated aggregate queue 10 (`FIRST_AGG_TX_QUEUE`),
   TID0, LQ bound to the peer station. Our path used the monitor station,
   TID7 and shared queue 17 with AWDL action/group frames.

## Independent peer station migration (works, 2026-12-25)

- Dedicated peer station (sta_id 3, `IWM_STA_LINK`, addr = AWDL sync addr,
  `FAT_EN_80MHZ | MIMO_EN_MIMO2 | MAX_AGG_SIZE_1024K`), LQ bound to sta 3,
  dedicated aggregate queue, QoS TID conversion, private `awdlBaSeq`, and
  peer/queue teardown before monitor station teardown.
- Fixed queue 10 / TID0 failed with `IwmAggQueueResult=16` (EBUSY): the AP
  link owns queue 10 on this router (`ITLAWDLIwmStaAggMask=9696`, bits
  5,6,7,8,10,13).
- Dynamic TID scanning first picked TID6 / queue16: `BaAttempts=10`, peer did
  not answer ADDBA at all. TID0 and TID7 had been accepted within 2 attempts
  in earlier runs, so the scan order is now TID7 -> TID0 -> 6..1.
- Monitor/action/group traffic moved from queue 17 to queue 16, so the
  aggregate session owns **TID7 / queue 17** exclusively.
- Result (`IwmBaAccepted=Yes`, attempt 2, `BaStaApplied=Yes`, result 1,
  `PeerStaCreated=Yes`, `AggQueueEnabled=Yes`, `AggQueueId=17`,
  `BaTidActive=7`, `LqApplied=Yes`, top rate `0x0400f019`):
  - cumulative after a first run: `TxAggBaRuns=6872`, `TxAggBaTxed=53455`,
    `TxAggBaAcked=51519` (96.4%), max 8 per batch, `CoexFaults=0`.
  - 1.28 GB Mac -> iPad transfer timed with 0.5 s `ITLAWDLCoexDataTx` samples:
    active window about 168-170 s, average **7.5-7.6 MB/s** (about 2.3x the
    3.25 MB/s single-frame VHT80 baseline).
  - delta counters for that transfer: 143,238 aggregate batches, 1,074,540
    aggregate MPDUs, 1,044,246 BA-acked (97.2%), average 7.5 MPDUs/batch,
    observed max 16; `CoexDataTx=1,099,807 / OK=1,099,478` (99.99%),
    `CoexFaults=0`, en0 active.
- Note: the monitor-station zero-bitmap result above is superseded for the
  peer-station + queue 17/TID7 path; aggregation is confirmed working there.

## Aggregation limit sweep (1.28 GB Mac -> iPad)

- limit 8: 168-170 s, 7.5-7.6 MB/s, 7.5 MPDUs/batch, 97.2% BA ack.
- limit 16: about 130-135 s, ~9.5-9.8 MB/s initially; later diagnostic runs
  reached 82.5-89.7 s and **14.3-15.5 MB/s** (see below), 13.5-14.0
  MPDUs/batch, 97.6-97.9% BA ack, `CoexFaults=0`.
- limit 24: full timer 135.4 s, 9.45 MB/s, 69,374 batches / 980,984 MPDUs
  (14.1 per batch), 959,226 BA-acked (97.8%), `CoexDataTx=961,750 /
  OK=961,443` (99.97%), max 24, `CoexFaults=0`.
- limit 32: 161.3 s, 7.9 MB/s, 115,129 batches / 1,517,744 BA MPDUs,
  BA acked only 1,042,172 (68.7%), 1,566,224 aggregate frames vs 1,051,356
  data Tx (heavy retransmission), `OK/Tx=95.9%`, observed max 59,
  `CoexFaults=0`.
- Conclusion: stable peak is **limit 16**; limit 32 over-aggregates and
  collapses BA efficiency. Settled on **limit 16** (`860ac13934a2e026`
  before diagnostics; `531fe5ebc597b4cd` with gap diagnostics).

## TX submit-gap diagnostics (limit 16, agg_time_limit=4000)

- Added ioreg counters `ITLAWDLIwmTxGapCount`, `TxGapAvgUS`, `TxGapMaxUS`,
  `TxGapOver1ms/3ms/5ms`; only counts AWDL unicast data frames >= 500 B and
  ignores idle gaps > 200 ms. Commit `a6abecb`, kext `531fe5ebc597b4cd`.
- 1.28 GB run 1: about 89.7 s -> **14.3 MB/s**.
- 1.28 GB run 2: bulk window about 82.5 s -> **15.5 MB/s** (the later 1-frame
  AirDrop heartbeat every ~20 s is excluded from the bulk window).
- Aggregation: 72k batches, 978k MPDUs, 957k BA-acked (97.9%), average
  13.5-13.95 MPDUs/batch, max 16, `CoexFaults=0`, Tx/OK ~99.99%.
- Gaps: average 85-87 us; >1 ms 3.5%; >3 ms 0.05-0.09%; >5 ms 0.02-0.03%.
  AWDL scheduling gaps are not the main bottleneck; submit cadence is
  mostly QUIC pacing.

## agg_time_limit sweep (limit 16)

- **8000 us** (commit `99fbce2`, kext `1af3ad1653da661d`): 1.28 GB in
  about 86.5 s -> **14.7 MB/s**, avg 13.1 MPDUs/batch, BA 97.2%, gap
  average 91 us. No gain; reverted to 4000 us (commit `b95f9bd`).
- **1000 us** (commit `c2a9b69`, kext `13fa93645c9ebbbb`): 1.28 GB bulk
  window 82.6 s -> **15.5 MB/s**, avg 13.5 MPDUs/batch, BA 97.6%,
  `CoexFaults=0`, `CoexDataFailed=67`. Same as the best 4000 us run;
  no improvement. Restored 4000 us diagnostic kext `531fe5ebc597b4cd`.
- Shorter/longer aggregation wait did not change QUIC pacing or burst rate.

## awdl0 MTU attempt

- `awdl0` MTU is 1484. `ifconfig awdl0 mtu 2048` (as root) returns
  `ioctl (set mtu): Invalid argument`; MTU stays 1484. This is enforced by
  the Apple AWDL/IO80211 layer and cannot be raised from the iwm driver.

## AirDrop QUIC packet capture

- Captured 40,000 packets with `tcpdump -i awdl0 -s 128` (5.4 MB pcap).
- Data flow is UDP/QUIC: `fe80::a0db:...:59760 -> fe80::fc70:...:50746`;
  37,494 uplink packets, 51,437,721 bytes in 3.92 s -> **13.12 MB/s**.
- Packet size: 34,204 of 37,494 packets are **1433 bytes**, close to the
  1484-byte awdl0 MTU.
- Uplink is bursty: 4.83 packets/burst average, median 5, max 39;
  intra-burst spacing 0-1 us; inter-burst spacing median 282 us, mean
  501 us, p90 595 us; 1.4% of gaps > 1 ms, 0.17% > 3 ms, 0.06% > 10 ms
  (max 77 ms).
- Reverse ACK flow: 2,416 small packets (38-43 B), about one ACK per
  23 uplink packets (~33 KB); ACK interval median 1.23 ms; last uplink
  packet to ACK median 252 us, p90 1.53 ms.
- Conclusion: AirDrop's QUIC burst pacing/window is the primary limiter,
  not AWDL scheduling gaps or PHY. A-MSDU can only trim airtime overhead
  and is lower priority; reducing AP 5 GHz channel contention is the next
  cheap check.

## Current status

- Working peer-station version: limit 16 + dynamic TID -> TID7 / queue 17,
  `agg_time_limit=4000`, gap diagnostics, kext `531fe5ebc597b4cd`.
- Best measured 1.28 GB Mac -> iPad: **82.5-82.6 s, ~15.5 MB/s** with
  97.6-97.9% BA ACK, avg 13.5-14 MPDUs/batch, max 16, `CoexFaults=0`.
- Commits: `b08c09c` (peer station, dynamic TID, TID7/queue17), `004471b`
  (limit 16), `d5a1640` (32), `368a9e6` (24), `9831bff` (back to 16),
  `a6abecb` (gap diagnostics), `99fbce2` (8000 us), `b95f9bd` (revert 4000),
  `c2a9b69` (1000 us, reverted on device).
- Remaining candidates: reduce AP 5 GHz contention; A-MSDU (low expected
  gain given QUIC pacing).
