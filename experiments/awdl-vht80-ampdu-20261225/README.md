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
- limit 16: about 130-135 s, ~9.5-9.8 MB/s, 13.4 MPDUs/batch, 97.8% BA ack,
  `CoexFaults=0`.
- limit 24: full timer 135.4 s, 9.45 MB/s, 69,374 batches / 980,984 MPDUs
  (14.1 per batch), 959,226 BA-acked (97.8%), `CoexDataTx=961,750 /
  OK=961,443` (99.97%), max 24, `CoexFaults=0`.
- limit 32: 161.3 s, 7.9 MB/s, 115,129 batches / 1,517,744 BA MPDUs,
  BA acked only 1,042,172 (68.7%), 1,566,224 aggregate frames vs 1,051,356
  data Tx (heavy retransmission), `OK/Tx=95.9%`, observed max 59,
  `CoexFaults=0`.
- Conclusion: throughput plateaus at about 9.5 MB/s for limits 16-24; limit 32
  over-aggregates and collapses BA efficiency. Settled on **limit 16**
  (EFI kext `860ac13934a2e026`). Commits: `d5a1640` (32), `368a9e6` (24),
  `9831bff` (back to 16).

## Current status

- Working peer-station version built and installed (limit 16,
  `860ac13934a2e026`), 9.5-9.8 MB/s on a 1.28 GB Mac -> iPad transfer.
- Local commits: `b08c09c` (peer station, dynamic TID, TID7/queue17),
  `004471b` (limit 16), `d5a1640` (limit 32), `368a9e6` (limit 24),
  `9831bff` (settle back to limit 16).
