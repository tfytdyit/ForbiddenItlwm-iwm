# iwm_sta_probe — stage-1 STA context probe notes (AC 9560 / 8086:A370)

Built on NekoDrop v3.6.3 `iwmradio` (before PR #729), so it will need a light rebase onto `feat/iwm-ampdu`.

## What it does

Adds a separate `BSS_STA` MAC context alongside the existing monitor/aux path and tries an open-system AUTH + ASSOC_REQ:

1. open-system AUTH (seq=1)
2. ASSOC_REQ (SSID + legacy supported rates)
3. waits for AUTH resp / ASSOC_RESP and prints status + association ID

Out of scope: WPA2 4-way handshake, keys, TAP/data TX/RX, scanning. Target AP BSSID is passed on the command line. The PoC is cross-compiled as a PE32+ `iwm_sta_probe.exe` but **has not been run on real hardware yet**.

## Command sequence (hal_iwm reference)

1. **PHY context MODIFY**
   - `IWM_PHY_CONTEXT_CMD`: `phy_id=0`, target channel / width.
   - Reuse the existing `send_phy_ctxt`; reference `mac80211.cpp:3128-3137` in `hal_iwm`.

2. **MAC context ADD — BSS_STA**
   - `IWM_MAC_CONTEXT_CMD`: `mac_type=IWM_FW_MAC_TYPE_BSS_STA(5)`, `node_addr=local STA MAC`, `bssid_addr=AP BSSID`, EDCA for 4 ACs, `qos_flags=UPDATE_EDCA`, `filter_flags=ACCEPT_GRP|IN_BEACON` while not associated.
   - Do not fill `mac_data_sta.dtim/bi/assoc_id` before association.
   - Reference: `mac80211.cpp:2838-2940`, `2967-3030`.

3. **BINDING ADD**
   - `IWM_BINDING_CONTEXT_CMD`: MAC0 -> PHY0; LMAC chosen by 2.4/5 GHz band.
   - Reuse the existing `send_binding`; reference `mac80211.cpp:3201`.

4. **Enable four STA management queues**
   - `SCD_QUEUE_CFG` x4: `sta_id=IWM_STATION_ID(0)`, `qid=5+ac` (5..8), `fifo=BK0/BE1/VI2/VO3`, `tid=IWM_TID_NON_QOS(0)`, `agg=0`.
   - Must be enabled before `ADD_STA`, otherwise 9000 firmware asserts `0x21A0`.
   - Reference: `mac80211.cpp:4379-4393`.

5. **ADD_STA (self)**
   - `IWM_ADD_STA`: `sta_id=0`, `station_type=IWM_STA_LINK(0)` if `IWM_UCODE_TLV_API_STA_TYPE(30)` is present, `mac_id_n_color=ID_AND_COLOR(0,0)`, `addr=AP BSSID`, `tfd_queue_msk=0xF<<5`, `tid_disable_tx=0xFFFF`, `station_flags=FAT_EN_20MHZ|MIMO_EN_SISO`, matching `station_flags_msk`, `add_modify=0`.
   - Reference: `power.cpp:257-380`.

6. **AUTH TX**
   - `IWM_TX_CMD`: `sta_id=0`, `tid_tspec=MAX_TID_COUNT(8)`, `flags=ACK|SEQ_CTL`, `pm_frame_timeout=2`, `life_time=INFINITE`, lowest basic rate (5 GHz OFDM 6M `0x0D`; 2.4 GHz CCK 1M `0x0A|CCK_MSK`) plus antenna bits.
   - Reference: `mac80211.cpp:1756-2028`, `1967-1977`, `1992-1993`, `2025-2026`.

7. **ASSOC_REQ TX**
   - Same TX path, `pm_frame_timeout=3`; body: Capability (2) + Listen Interval (2) + SSID IE + Supported Rates IE (1/2/5.5/11/6/9/12/18 Mbps).

## Code changes in the PoC

- `iwmreg.h`: add `IWM_DQA_MIN_MGMT_QUEUE=5`, `IWM_DQA_NUM_MGMT_QUEUES=4`, `IWM_STA_LINK=0`, `IWM_TID_NON_QOS=0`, `IWM_FW_MAC_TYPE_BSS_STA=5`.
- `iwm.h`: add 4 STA ring slots and `sta_start(...)` / `sta_send_mgmt(...)`.
- `iwm.cpp`: allocate 4 additional 8-page contiguous DMA rings (qid 5..8), register them in the FH CBBC table, extend `enable_txq` ring selection, reset them in `stop_device`, add STA context commands and management frame submission.
- `iwm_sta_probe.cpp`: argument parsing + AUTH/ASSOC state machine.
- `handle_rx_slot`: TX completions for qid 5..8 are not reclaimed yet (PoC sends only two frames); stage 2 needs ring recycling/status accounting.

## Untested assumptions

- Whether the 9560 iwm-9000-46 firmware advertises `IWM_UCODE_TLV_API_STA_TYPE`; code falls back to leaving `station_type` at 0.
- `ADD_STA.addr` is set to AP BSSID (matching `hal_iwm`), though some firmware may expect the local address.
- After ASSOC_RESP, the reference driver sends a MAC context MODIFY with `assoc=1` and DTIM/BI/AID; this PoC exits before that.
- ASSOC_REQ carries only legacy rates (no HT/VHT capabilities), so an AP that requires 11n/ac association may reject it.
- Width is reported as 20 MHz in station flags; `--width 40/80` only changes the PHY context.
- Management ring TX completion is not reclaimed yet; keep retries low.
- Binding currently matches the monitor path; stage 3 needs a separate MAC id/PHY slot for coexistence with the AWDL listener.

## Notes

The full patch (relative to v3.6.3) is available — ask if useful and I can rebase it onto `feat/iwm-ampdu` first.