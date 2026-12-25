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

## Findings

1. Installing LQ before the first unicast breaks AirDrop discovery (Bonjour).
   Deferring LQ until the first unicast avoids it.
2. LDPC is not the cause of the BA failure (`txed_2_done=0` with or without).
3. The BA session state (`awdlBaAccepted`/`awdlBaAttempts`) survived AWDL
   teardown. On the next session the driver skipped ADDBA, enabled TID7 and
   installed LQ against a session the peer no longer had, causing
   `firmware-sw-error`. Resetting BA state in `iwm_awdl_tx_reset()` removes
   the immediate firmware fault and allows a fresh ADDBA each session.
4. With BA re-negotiated and aggregation running, the peer still returns
   zero-bitmap BA / `txed_2_done=0` for every aggregate:
   - `TxAggBaRuns=162473`, `TxAggBaTxed=1081295`, `TxAggBaAcked=0`
   - `IwmBaNotifAcked=0`, `BitmapLo/Hi=0`, `Txed=5..7`
   - `CoexDataOK=11130` / `CoexDataTx=55019` (~20%)
   - after ~1.08M MPDUs `firmware-sw-error` fires again.
   Only non-aggregated fallback succeeds, which explains the very low speed.
5. LLuptak's working Windows path differs architecturally: dedicated peer
   station (sta_id 3), dedicated aggregate queue 10 (`FIRST_AGG_TX_QUEUE`),
   TID0, LQ bound to the peer station. Our path uses the monitor station,
   TID7 and shares queue 17 with AWDL action/group frames.

## Current status

- Rolled back EFI to the VHT80 single-frame baseline (`0372de56...`), boot-args
  `-itlvht80` only. Firmware/AirDrop are stable at baseline speed.
- Next step: port the peer-station + queue 10 + TID0 architecture; keep the
  monitor station/queue 17 only for AWDL action/group traffic.
