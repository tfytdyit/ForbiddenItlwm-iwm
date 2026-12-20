"""Exercise production iwm teardown and completion with mocked firmware and ring state."""

from pathlib import Path
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
source = (root / "itlwm/hal_iwm/mac80211.cpp").read_text()


def body(name):
    start = source.index("{", source.index("\n" + name + "("))
    end = start + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


program = r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <initializer_list>
#include <vector>

enum { IWM_TX_RING_COUNT = 256, kIwmAwdlTxQueue = 2, kIwmAwdlActionQueue = 9, IWM_MONITOR_STA_ID = 2,
       IWM_MAX_TID_COUNT = 8, kAwdlBaTid = 7, IWM_SCD_CFG_DISABLE_QUEUE = 0, IWM_SCD_QUEUE_CFG = 29,
       IWM_REMOVE_STA = 25, IWM_TX_STATUS_SUCCESS = 1, IWM_TX_STATUS_DIRECT_DONE = 2,
       IWM_TX_STATUS_MSK = 0xff, Flush = 1, Reset = 3,
       RATE_MCS_HT_MSK = 1 << 8, RATE_MCS_CCK_MSK = 1 << 9, RATE_MCS_VHT_MSK = 1 << 26,
       RATE_HT_MCS_INDEX_MSK = 0x3f, RATE_LEGACY_RATE_MSK = 0xff,
       IWL_RATE_6M_PLCP = 13, IWL_RATE_9M_PLCP = 15, IWL_RATE_12M_PLCP = 5, IWL_RATE_18M_PLCP = 7,
       IWL_RATE_24M_PLCP = 9, IWL_RATE_36M_PLCP = 11, IWL_RATE_48M_PLCP = 1, IWL_RATE_54M_PLCP = 3 };
struct iwm_scd_txq_cfg_cmd { uint8_t scd_queue, enable, sta_id, tid; };
struct iwm_rm_sta_cmd { uint8_t sta_id; };
struct iwm_tx_data { bool m = false; uint16_t fc = 0; };
struct iwm_tx_ring {
    int qid = kIwmAwdlTxQueue, cur = 0, tail = 0, queued = 0;
    iwm_tx_data data[IWM_TX_RING_COUNT];
};
struct iwm_softc { int sc_generation = 1; iwm_tx_ring txq[10]; };
struct iwm_agg_tx_status { uint16_t status; };
struct iwm_tx_resp { unsigned ssn; iwm_agg_tx_status status; uint32_t initial_rate = 0; uint16_t wireless_media_time = 0; };
static bool ieee80211_is_data(uint16_t fc) { return (fc & 0x0c) == 0x08; }
static uint32_t iwm_get_scd_ssn(iwm_tx_resp *response) { return response->ssn; }
static unsigned IWM_AGG_SSN_TO_TXQ_IDX(unsigned ssn) { return ssn & 255; }
static iwm_agg_tx_status *iwl_mvm_get_agg_status(iwm_softc *, iwm_tx_resp *response) { return &response->status; }
static uint16_t le16toh(uint16_t value) { return value; }
static uint32_t le32toh(uint32_t value) { return value; }
static uint64_t iwmAwdlTxUptimeUS() { return 101; }

class ItlIwm {
public:
    bool awdlBlocked = false, dmaDetaching = false, awdlBaEnabled = false;
    unsigned awdlEpoch = 1;
    unsigned errorAt = 0, staleAt = 0, blockedAt = 0;
    unsigned freed = 0, resetSlots = 0;
    std::vector<int> commands;
    struct {
        bool ready = true, halted = false;
        int generation = 1;
        uint64_t lastProgress = 0, lastSync = 0, lastData = 0;
        uint32_t lastStatus = 0, noStatus = 0, ok = 0, failed = 0, dataOK = 0, dataFailed = 0;
        uint32_t aggRuns = 0, aggFrames = 0, aggMax = 0;
        uint32_t lastDataRate = 0, lastAggRunRate = 0;
        uint32_t aggRateHt = 0, aggRateLegacy = 0, aggRateVht = 0, aggRateOther = 0;
        uint32_t sglCount = 0;
        uint32_t sglHtSiso = 0, sglHtMimo = 0, sglHtMcs7 = 0, sglHtMcs15 = 0, sglHtOther = 0;
        uint32_t sglVht = 0, sglLegacy = 0, sglLegacyOther = 0;
        uint32_t sglLegacy6 = 0, sglLegacy9 = 0, sglLegacy12 = 0, sglLegacy18 = 0;
        uint32_t sglLegacy24 = 0, sglLegacy36 = 0, sglLegacy48 = 0, sglLegacy54 = 0;
        uint32_t sglMediaUS = 0, aggMediaUS = 0;
        uint32_t aggBaLastStaId = 0, aggBaLastTid = 0, aggBaLastFlow = 0, aggBaLastReducedTxp = 0;
    } awdlTx;
    uint64_t awdlLastCompleteUS = 0, awdlBaHoldUntilUS = 123;
    unsigned awdlDataSeq = 0, awdlActionSeq = 0;
    uint16_t awdlBaStartSeq = 0;
    bool awdlBaAccepted = false, awdlBaStaApplied = false, awdlBaDelbaPending = false, awdlBaTokenMatched = false;
    uint32_t awdlLqSent = 0;
    int awdlLqResult = 0;
    int iwm_awdl_tx_teardown(iwm_softc *);
    void iwm_awdl_tx_reset();
    void iwm_awdl_tx_complete(iwm_softc *, iwm_tx_resp *, uint8_t);
    void iwm_awdl_action_tx_complete(iwm_softc *, iwm_tx_resp *);
    int command(iwm_softc *sc, int kind) {
        commands.push_back(kind);
        if (staleAt == commands.size()) {
            ++awdlEpoch;
            ++sc->sc_generation;
        }
        if (blockedAt == commands.size())
            awdlBlocked = true;
        return errorAt == commands.size() ? EIO : 0;
    }
    int iwm_flush_tx_path(iwm_softc *sc, unsigned mask) {
        assert(mask == ((1U << kIwmAwdlTxQueue) | (1U << kIwmAwdlActionQueue)));
        return command(sc, Flush);
    }
    int iwm_send_cmd_pdu(iwm_softc *sc, int kind, int, unsigned length, void *data) {
        if (kind == IWM_SCD_QUEUE_CFG) {
            auto *cfg = static_cast<iwm_scd_txq_cfg_cmd *>(data);
            assert(length == sizeof(*cfg) && cfg->sta_id == IWM_MONITOR_STA_ID &&
                   cfg->enable == IWM_SCD_CFG_DISABLE_QUEUE);
            assert((cfg->scd_queue == kIwmAwdlTxQueue &&
                    cfg->tid == (awdlBaEnabled ? kAwdlBaTid : IWM_MAX_TID_COUNT)) ||
                   (cfg->scd_queue == kIwmAwdlActionQueue && cfg->tid == IWM_MAX_TID_COUNT));
        } else {
            auto *sta = static_cast<iwm_rm_sta_cmd *>(data);
            assert(kind == IWM_REMOVE_STA && length == sizeof(*sta) && sta->sta_id == IWM_MONITOR_STA_ID);
        }
        return command(sc, kind);
    }
    void iwm_reset_tx_ring(iwm_softc *sc, iwm_tx_ring *ring) {
        assert(ring == &sc->txq[kIwmAwdlTxQueue] || ring == &sc->txq[kIwmAwdlActionQueue]);
        assert(command(sc, Reset) == 0);
    }
    void iwm_reset_sched(iwm_softc *, int qid, int, uint8_t sta) {
        assert((qid == kIwmAwdlTxQueue || qid == kIwmAwdlActionQueue) && sta == IWM_MONITOR_STA_ID);
        ++resetSlots;
    }
    void iwm_txd_done(iwm_softc *, iwm_tx_data *entry) {
        assert(entry->m);
        entry->m = false;
        ++freed;
    }
};
'''
program += "static bool iwm_txq_advance_valid(const iwm_tx_ring *ring, int idx)\n" + body("iwm_txq_advance_valid")
program += "\nint ItlIwm::iwm_awdl_tx_teardown(iwm_softc *sc)\n" + body("iwm_awdl_tx_teardown")
program += "\nvoid ItlIwm::iwm_awdl_tx_reset()\n" + body("iwm_awdl_tx_reset")
program += ("\nvoid ItlIwm::iwm_awdl_tx_complete(iwm_softc *sc, iwm_tx_resp *response, uint8_t index)\n"
            + body("iwm_awdl_tx_complete"))
program += ("\nvoid ItlIwm::iwm_awdl_action_tx_complete(iwm_softc *sc, iwm_tx_resp *response)\n"
            + body("iwm_awdl_action_tx_complete"))
program += r'''

int main() {
    {
        ItlIwm driver;
        iwm_softc sc;
        assert(driver.iwm_awdl_tx_teardown(&sc) == 0);
        assert((driver.commands == std::vector<int>{Flush, IWM_SCD_QUEUE_CFG, IWM_SCD_QUEUE_CFG,
                                                    IWM_REMOVE_STA, Reset, Reset}));
        assert(!driver.awdlTx.ready && driver.awdlTx.generation == -1 && driver.awdlBaHoldUntilUS == 0);
        assert(driver.iwm_awdl_tx_teardown(&sc) == 0 && driver.commands.size() == 6);
    }
    for (unsigned step = 1; step <= 4; ++step) {
        for (unsigned mode = 0; mode < 3; ++mode) {
            ItlIwm driver;
            iwm_softc sc;
            if (mode == 0) driver.errorAt = step;
            if (mode == 1) driver.staleAt = step;
            if (mode == 2) driver.blockedAt = step;
            assert(driver.iwm_awdl_tx_teardown(&sc) == (mode == 0 ? EIO : ECANCELED));
            assert(driver.commands.size() == step && !driver.awdlTx.ready);
        }
    }
    {
        ItlIwm driver;
        iwm_softc sc;
        auto &ring = sc.txq[kIwmAwdlTxQueue];
        ring.tail = 254;
        ring.cur = 2;
        ring.queued = 4;
        for (unsigned slot : {254, 255, 0, 1})
            ring.data[slot] = {true, 0x08};
        iwm_tx_resp response{3, {IWM_TX_STATUS_SUCCESS}};
        driver.iwm_awdl_tx_complete(&sc, &response, 0);
        assert(ring.queued == 4 && driver.freed == 0);
        response.ssn = 257;
        driver.iwm_awdl_tx_complete(&sc, &response, 0);
        assert(ring.tail == 1 && ring.queued == 1 && driver.freed == 3 && driver.resetSlots == 3);
        assert(driver.awdlTx.dataOK == 1 && driver.awdlTx.noStatus == 2 && driver.awdlTx.lastProgress == 101);
        driver.iwm_awdl_tx_complete(&sc, &response, 0);
        assert(driver.freed == 3);
        response = {258, {0x86}};
        driver.iwm_awdl_tx_complete(&sc, &response, 1);
        assert(ring.queued == 0 && driver.freed == 4 && driver.awdlTx.dataFailed == 1 && !driver.awdlTx.lastProgress);
    }
    {
        ItlIwm driver;
        iwm_softc sc;
        auto &ring = sc.txq[kIwmAwdlTxQueue];
        ring.data[0] = {true, 0x88};
        ring.data[1] = {true, 0x088};
        ring.queued = 2;
        ring.cur = 2;
        iwm_tx_resp response{1, {IWM_TX_STATUS_SUCCESS}, 0xC10Fu, 180};
        driver.iwm_awdl_tx_complete(&sc, &response, 0);
        assert(driver.awdlTx.sglCount == 1 && driver.awdlTx.sglHtMimo == 1 &&
               driver.awdlTx.sglHtMcs15 == 1 && driver.awdlTx.sglMediaUS == 180);
        response = {2, {IWM_TX_STATUS_SUCCESS}, 0x800Du, 1550};
        driver.iwm_awdl_tx_complete(&sc, &response, 1);
        assert(driver.awdlTx.sglCount == 2 && driver.awdlTx.sglLegacy == 1 &&
               driver.awdlTx.sglLegacy6 == 1 && driver.awdlTx.sglMediaUS == 1730);
        ring.data[2] = {true, 0x88};
        ring.data[3] = {true, 0x88};
        ring.data[4] = {true, 0x88};
        ring.queued = 3;
        ring.cur = 5;
        response = {5, {IWM_TX_STATUS_SUCCESS}, 0xC10Fu, 250};
        driver.iwm_awdl_tx_complete(&sc, &response, 4);
        assert(driver.awdlTx.aggRuns == 1 && driver.awdlTx.aggFrames == 3 &&
               driver.awdlTx.aggMediaUS == 250 && driver.awdlTx.sglCount == 2);
    }
    {
        ItlIwm driver;
        iwm_softc sc;
        auto &ring = sc.txq[kIwmAwdlActionQueue];
        ring.qid = kIwmAwdlActionQueue;
        ring.tail = 255;
        ring.cur = 1;
        ring.queued = 2;
        ring.data[255] = {true, 0xd0};
        ring.data[0] = {true, 0xd0};
        iwm_tx_resp response{256, {IWM_TX_STATUS_SUCCESS}};
        driver.iwm_awdl_action_tx_complete(&sc, &response);
        assert(ring.tail == 0 && ring.queued == 1 && driver.freed == 1 && driver.awdlTx.ok == 1);
        response.ssn = 257;
        driver.iwm_awdl_action_tx_complete(&sc, &response);
        assert(ring.tail == 1 && ring.queued == 0 && driver.freed == 2 && driver.resetSlots == 2);
    }
    puts("iwm AWDL TX queue teardown, generation changes, and ring reclamation: passed (mocked firmware)");
}
'''


with tempfile.TemporaryDirectory(prefix="forbiddenitlwm-iwm-tx-") as directory:
    cpp = Path(directory) / "iwm_tx_lifecycle.cpp"
    exe = Path(directory) / "iwm_tx_lifecycle"
    cpp.write_text(program)
    subprocess.run(["xcrun", "clang++", "-std=c++14", "-fsanitize=address,undefined", str(cpp), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
