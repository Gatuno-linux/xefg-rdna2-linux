// SPDX-License-Identifier: GPL-3.0-or-later
//
// Linux unit tests for src/Timing/AbPolicy.h (v17r56a):
//   - dlssg_to_xefg_ab.txt parsing (directives, malformed lines, unknown keys, route=bridge restart-only, <2 sets)
//   - ABBA round ordering
//   - Pair-boundary discipline (never switches mid-pair across frames 1..N)
//   - Delay, warmup, not_ready handling, and end-of-round CSV flush
//   - 16-real-frame ring SlotIndex / StampIndex bounds & collision freedom
//   - WriteBufferImmediate stamp verification vs ring-distance fallback
//   - Summary & passes CSV formatting

#include "Timing/AbPolicy.h"

#include <algorithm>
#include <array>
#include <cstdio>
#include <set>
#include <sstream>
#include <string>
#include <vector>

static int gChecks = 0;
static int gFailures = 0;

#define CHECK(expr) do { \
	++gChecks; \
	if (!(expr)) { \
		++gFailures; \
		std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
	} \
} while (0)

namespace
{
using namespace xefg_ab;

// Models the production order at frameIndex == 1: NextState -> optional round close ->
// ledger OnPair -> BeginRealFrame harvests seq%16 (16 pairs later) -> tag the current slot.
struct SimSlot
{
	bool used{ false };
	uint64_t realFrameId{ 0u };
	uint32_t roundIndex{ 0u };
	uint32_t epoch{ 0u };
	uint32_t setId{ 0u };
	bool counting{ false };
	bool complete{ true };
	double ms{ 0.0 };
	uint32_t passOverflow{ 0u };
};

struct AbSim
{
	AbConfig cfg;
	AbState st;
	AbRoundLedger ledger;
	std::array<SimSlot, kRingRealFrames> ring{};
	uint64_t seq{ 0u };
	std::vector<AbRoundOutput> outputs;
	std::vector<double> roundMs;
	uint32_t flushes{ 0u };
	int32_t disabledSet{ -1 };

	void Start(const char* text, int32_t disable = -1, std::vector<double> msByRound = { 10.0 })
	{
		cfg = ParseAbConfig(text);
		st.Init(cfg);
		ledger.Init(cfg);
		disabledSet = disable;
		roundMs = std::move(msByRound);
	}

	void Deliver(const SimSlot& slot)
	{
		if (!slot.used)
			return;
		CompletedFrameSample s{};
		s.realFrameId = slot.realFrameId;
		s.roundIndex = slot.roundIndex;
		s.epoch = slot.epoch;
		s.setId = slot.setId;
		s.frameCount = 1u;
		s.counting = slot.counting;
		s.complete = slot.complete;
		s.passOverflow = slot.passOverflow;
		if (slot.complete)
		{
			s.realFrameMs = slot.ms;
			s.genFrameCount = 1u;
			s.genFrameMs[0] = slot.ms;
		}
		ledger.OnSample(s);
	}

	void Collect()
	{
		AbRoundOutput out{};
		while (ledger.PopFinalized(out))
			outputs.push_back(std::move(out));
	}

	bool Tick(bool forceLost = false)
	{
		const uint32_t nextIdx = st.schedule[st.schedulePos];
		const bool unavailable = disabledSet >= 0 && static_cast<uint32_t>(disabledSet) == nextIdx;
		const auto step = NextState(st, cfg, /*isPairStart=*/true, !unavailable);
		const uint32_t pairRound = step.flushCsv ? (st.roundIndex - 1u) : st.roundIndex;
		ledger.OnPair(pairRound, step.activeSetIndex, step.counting, step.setNotReady, unavailable);
		if (step.flushCsv)
		{
			++flushes;
			ledger.CloseRound(pairRound);
		}

		SimSlot& old = ring[seq % kRingRealFrames];
		Deliver(old);
		old = SimSlot{};
		old.used = true;
		old.realFrameId = seq + 1u;
		old.roundIndex = pairRound;
		old.epoch = ledger.Epoch();
		old.setId = step.activeSetIndex;
		old.counting = step.counting;
		old.complete = !forceLost;
		const size_t mi = std::min<size_t>(pairRound, roundMs.empty() ? 0u : roundMs.size() - 1u);
		old.ms = roundMs.empty() ? 0.0 : roundMs[mi];
		++seq;
		Collect();
		return step.flushCsv;
	}

	uint32_t TickUntilFlush(uint32_t maxTicks)
	{
		const uint32_t before = flushes;
		for (uint32_t i = 0u; i < maxTicks && flushes == before; ++i)
			Tick();
		return flushes - before;
	}

	void DrainAll()
	{
		std::vector<uint32_t> order;
		for (uint32_t i = 0u; i < kRingRealFrames; ++i)
			if (ring[i].used)
				order.push_back(i);
		std::sort(order.begin(), order.end(), [&](uint32_t a, uint32_t b) {
			return ring[a].realFrameId < ring[b].realFrameId;
		});
		for (uint32_t i : order)
		{
			Deliver(ring[i]);
			ring[i] = SimSlot{};
		}
		Collect();
	}

	bool DropOldestRingSample(uint32_t roundIndex)
	{
		int best = -1;
		for (uint32_t i = 0u; i < kRingRealFrames; ++i)
		{
			if (!ring[i].used || ring[i].roundIndex != roundIndex)
				continue;
			if (best < 0 || ring[i].realFrameId < ring[best].realFrameId)
				best = static_cast<int>(i);
		}
		if (best < 0)
			return false;
		ring[best] = SimSlot{};
		return true;
	}

	const AbRoundOutput* Find(uint32_t roundIndex) const
	{
		for (const auto& o : outputs)
			if (o.roundIndex == roundIndex)
				return &o;
		return nullptr;
	}
};

uint32_t CountCsvFields(const std::string& csv)
{
	uint32_t fields = 0u;
	uint32_t lines = 0u;
	std::istringstream iss(csv);
	std::string line;
	while (std::getline(iss, line))
	{
		++lines;
		const uint32_t commas = static_cast<uint32_t>(std::count(line.begin(), line.end(), ','));
		if (lines == 1u)
			fields = commas + 1u;
		else if (commas + 1u != fields)
			return 0u;
	}
	return lines >= 2u ? fields : 0u;
}
} // namespace

int main()
{
	using namespace xefg_ab;

	// 1. Valid config with directives, comments, hot sets, and a restart-only bridge set
	{
		const std::string txt =
			"# comment line\n"
			"frames=120 warmup=24 passes=0 delay=60\n"
			"stock: route=stock,chain=0\n"
			"native_chain: route=native,chain=1\n"
			"dot4: route=dot4,chain=0\n"
			"vk_bridge: route=bridge,chain=0\n";
		const auto cfg = ParseAbConfig(txt);
		CHECK(cfg.valid);
		CHECK(cfg.frames == 120u);
		CHECK(cfg.warmup == 24u);
		CHECK(cfg.delay == 60u);
		CHECK(!cfg.passes);
		CHECK(cfg.parseErrors == 0u);
		CHECK(cfg.hotSets.size() == 3u);
		CHECK(cfg.hotSets[0].name == "stock" && cfg.hotSets[0].route == AbRoute::Stock && !cfg.hotSets[0].chain);
		CHECK(cfg.hotSets[1].name == "native_chain" && cfg.hotSets[1].route == AbRoute::Native && cfg.hotSets[1].chain);
		CHECK(cfg.hotSets[2].name == "dot4" && cfg.hotSets[2].route == AbRoute::Dot4 && !cfg.hotSets[2].chain);
		CHECK(cfg.skippedRestartOnly.size() == 1u && cfg.skippedRestartOnly[0] == "vk_bridge");
	}

	// 2. Parse errors, unknown keys, malformed lines, and <2 hot sets -> invalid
	{
		const std::string badTxt =
			"frames=10 bogus_dir=5 badtoken\n"
			"only_one: route=native,chain=1\n"
			"bad_key: route=dot4,mystery=1\n"
			"bad_route: route=magic\n"
			"empty_body:\n"
			"bridge_only: route=bridge\n";
		const auto cfg = ParseAbConfig(badTxt);
		CHECK(!cfg.valid);
		CHECK(cfg.hotSets.size() == 1u);
		CHECK(cfg.skippedRestartOnly.size() == 1u);
		CHECK(cfg.parseErrors >= 5u);
		CHECK(!cfg.warnings.empty());
	}

	// 3. ABBA ordering
	{
		const auto o2 = BuildAbbaOrder(2u);
		CHECK(o2.size() == 4u && o2[0] == 0u && o2[1] == 1u && o2[2] == 1u && o2[3] == 0u);
		const auto o3 = BuildAbbaOrder(3u);
		CHECK(o3.size() == 6u && o3[0] == 0u && o3[1] == 1u && o3[2] == 2u && o3[3] == 2u && o3[4] == 1u && o3[5] == 0u);
	}

	// 4. Pair-boundary discipline, delay, warmup, ABBA round progression, and flushCsv
	{
		const auto cfg = ParseAbConfig(
			"frames=3 warmup=2 delay=2\n"
			"a: route=stock,chain=0\n"
			"b: route=native,chain=1\n");
		CHECK(cfg.valid);
		AbState st{};
		st.Init(cfg);

		// Delay: 2 real frames (not counting)
		for (int i = 0; i < 2; ++i)
		{
			const auto r1 = NextState(st, cfg, /*isPairStart=*/true, true);
			CHECK(!r1.counting && !r1.flushCsv && r1.activeSetIndex == 0u);
			// Mid-pair frames 2 and 3 must NOT advance state or change set
			const auto r2 = NextState(st, cfg, /*isPairStart=*/false, true);
			const auto r3 = NextState(st, cfg, /*isPairStart=*/false, true);
			CHECK(r2.activeSetIndex == r1.activeSetIndex && r2.counting == r1.counting);
			CHECK(r3.activeSetIndex == r1.activeSetIndex && r3.counting == r1.counting);
		}
		CHECK(st.delayRemaining == 0u);

		// 4 slots in ABBA round [0, 1, 1, 0], each has 2 warmup + 3 measured real frames
		const uint32_t expectedSets[4] = { 0u, 1u, 1u, 0u };
		for (int slot = 0; slot < 4; ++slot)
		{
			for (int w = 0; w < 2; ++w)
			{
				const auto rw = NextState(st, cfg, true, true);
				CHECK(!rw.counting && rw.activeSetIndex == expectedSets[slot] && !rw.flushCsv);
				// Mid-pair stays identical
				const auto rm = NextState(st, cfg, false, true);
				CHECK(!rm.counting && rm.activeSetIndex == expectedSets[slot]);
			}
			for (int m = 0; m < 3; ++m)
			{
				const auto rm = NextState(st, cfg, true, true);
				CHECK(rm.counting && rm.activeSetIndex == expectedSets[slot]);
				const bool expectFlush = (slot == 3 && m == 2);
				CHECK(rm.flushCsv == expectFlush);
				// Mid-pair frames 2..3 stay on the exact same set even after slot advanced on frame 1!
				const auto rMid = NextState(st, cfg, false, true);
				CHECK(rMid.activeSetIndex == expectedSets[slot] && rMid.counting);
			}
		}
		CHECK(st.roundIndex == 1u);
		CHECK(st.schedulePos == 0u);
	}

	// 5. Not-ready set handling (e.g. chain still compiling -> not counted, advances after cfg.frames)
	{
		const auto cfg = ParseAbConfig(
			"frames=2 warmup=0 delay=0\n"
			"stock: route=stock,chain=0\n"
			"chain: route=native,chain=1\n");
		AbState st{};
		st.Init(cfg);
		// Slot 0 (set 0) ready: 2 frames
		CHECK(NextState(st, cfg, true, true).counting);
		CHECK(NextState(st, cfg, true, true).counting);
		// Slot 1 (set 1) NOT ready: 2 frames -> never counted, setNotReady=true, then advances to slot 2
		const auto nr1 = NextState(st, cfg, true, false);
		CHECK(!nr1.counting && nr1.setNotReady && nr1.activeSetIndex == 1u);
		const auto nr2 = NextState(st, cfg, true, false);
		CHECK(!nr2.counting && nr2.setNotReady && nr2.activeSetIndex == 1u);
		CHECK(st.schedulePos == 2u);
	}

	// 6. Ring SlotIndex & StampIndex bounds and collision freedom
	{
		std::set<uint32_t> seenQueries;
		std::set<uint32_t> seenStamps;
		for (uint64_t f = 0; f < kRingRealFrames; ++f)
		{
			for (uint32_t e = 0; e < kMaxExecsPerRealFrame; ++e)
			{
				const uint32_t stIdx = StampIndex(f, e);
				CHECK(stIdx < kTotalRingStamps);
				CHECK(seenStamps.insert(stIdx).second);

				const uint32_t q0 = SlotIndex(f, e, -1, false);
				const uint32_t q1 = SlotIndex(f, e, -1, true);
				CHECK(q0 < kTotalRingQueries && q1 == q0 + 1u);
				CHECK(seenQueries.insert(q0).second && seenQueries.insert(q1).second);

				for (uint32_t p = 0; p < kMaxPassesPerExec; ++p)
				{
					const uint32_t pq0 = SlotIndex(f, e, static_cast<int32_t>(p), false);
					const uint32_t pq1 = SlotIndex(f, e, static_cast<int32_t>(p), true);
					CHECK(pq0 < kTotalRingQueries && pq1 == pq0 + 1u);
					CHECK(seenQueries.insert(pq0).second && seenQueries.insert(pq1).second);
				}
			}
		}
		CHECK(seenQueries.size() == kTotalRingQueries);
		CHECK(seenStamps.size() == kTotalRingStamps);
		// Wrap-around matches frame % kRingRealFrames
		CHECK(SlotIndex(17u, 2u, 4, true) == SlotIndex(1u, 2u, 4, true));
		CHECK(StampIndex(19u, 3u) == StampIndex(3u, 3u));
	}

	// 7. WriteBufferImmediate stamp verification vs ring-age fallback
	{
		CHECK(VerifyRingSlotStamp(0u, 0u, true, 100u) == StampCheckResult::Empty);
		CHECK(VerifyRingSlotStamp(42u, 42u, true, 58u) == StampCheckResult::Ready);
		CHECK(VerifyRingSlotStamp(26u, 42u, true, 58u) == StampCheckResult::Stale);
		CHECK(VerifyRingSlotStamp(0u, 42u, true, 58u) == StampCheckResult::Stale);
		// Fallback without WriteBufferImmediate uses kRingRealFrames distance
		CHECK(VerifyRingSlotStamp(0u, 10u, false, 25u) == StampCheckResult::Stale);
		CHECK(VerifyRingSlotStamp(0u, 10u, false, 26u) == StampCheckResult::Ready);
	}

	// 8. CSV formatters
	{
		std::vector<AbSetStats> stats;
		stats.push_back({ "stock", { 2.0, 2.2, 2.4, 2.6, 2.8 }, { 1.0, 1.1, 1.2 }, false, false, 3u });
		stats.push_back({ "native_chain", {}, {}, false, true, 0u });
		stats.push_back({ "native_unavail", {}, {}, true, false, 0u });
		const std::string csv = FormatAbSummaryCsv(stats);
		CHECK(csv.find("set,frames,median_ms,mean_ms,min_ms,p90_ms,gen_median_ms,pass_overflow,status\n") == 0u);
		CHECK(csv.find("stock,5,2.400,2.400,2.000,2.720,1.100,3,partial\n") != std::string::npos);
		CHECK(csv.find("native_chain,0,0.000,0.000,0.000,0.000,0.000,0,not_ready\n") != std::string::npos);
		CHECK(csv.find("native_unavail,0,0.000,0.000,0.000,0.000,0.000,0,unavailable\n") != std::string::npos);

		const std::string pcsv = FormatAbPassesCsv({
			{ "stock", 2u, "cs_4096_deadbeef", 0.4, 2u },
			{ "stock", 1u, "aa016078", 1.5, 3u },
			{ "stock", 1u, "unet_chain", 2.4, 4u },
		});
		const std::string expectedPcsv =
			"set,frame_index,pass,calls,total_ms,mean_ms\n"
			"stock,1,unet_chain,4,2.4000,0.6000\n"
			"stock,1,aa016078,3,1.5000,0.5000\n"
			"stock,2,cs_4096_deadbeef,2,0.4000,0.2000\n";
		CHECK(pcsv == expectedPcsv);
	}

	// 9. v17r56b: parser rejects chain=1 with route=dot4 or route=stock
	{
		const auto cfg = ParseAbConfig(
			"frames=10 warmup=2 delay=0\n"
			"stock: route=stock,chain=0\n"
			"bad_dot4_chain: route=dot4,chain=1\n"
			"bad_stock_chain: route=stock,chain=1\n"
			"good_native_chain: route=native,chain=1\n");
		CHECK(cfg.valid);
		CHECK(cfg.hotSets.size() == 2u);
		CHECK(cfg.hotSets[0].name == "stock");
		CHECK(cfg.hotSets[1].name == "good_native_chain");
		CHECK(cfg.parseErrors == 2u);
	}

	// 10. v17r56b: OnContextReset resets schedule to a fresh round & drops partial slot counts
	{
		const auto cfg = ParseAbConfig(
			"frames=4 warmup=2 delay=3\n"
			"s0: route=stock,chain=0\n"
			"s1: route=native,chain=1\n");
		AbState st{};
		st.Init(cfg);
		for (int i = 0; i < 7; ++i)
			NextState(st, cfg, true, true);
		CHECK(st.delayRemaining == 0u && st.measuredInSlot == 2u);
		st.OnContextReset(cfg);
		CHECK(st.delayRemaining == 3u && st.warmupRemaining == 2u);
		CHECK(st.measuredInSlot == 0u && st.schedulePos == 0u && st.roundIndex == 0u && !st.counting);
	}

	// 11. v17r56b: abRoute / activeSetIndex never changes mid-pair (frames 2..N) even on slot boundary or readiness flip
	{
		const auto cfg = ParseAbConfig(
			"frames=1 warmup=0 delay=0\n"
			"s0: route=stock,chain=0\n"
			"s1: route=native,chain=1\n");
		AbState st{};
		st.Init(cfg);
		// Pair 1 frame 1: selects s0 and advances schedulePos to 1 (s1) for NEXT pair
		const auto p1f1 = NextState(st, cfg, true, true);
		CHECK(p1f1.activeSetIndex == 0u && p1f1.counting && st.schedulePos == 1u);
		// Pair 1 frames 2..5 MUST keep s0 (never switch to s1 mid-pair, even if activeSetReady=false!)
		for (int fi = 2; fi <= 5; ++fi)
		{
			const auto mid = NextState(st, cfg, false, false);
			CHECK(mid.activeSetIndex == 0u && mid.counting && !mid.flushCsv);
		}
		// Pair 2 frame 1: now transitions cleanly to s1
		const auto p2f1 = NextState(st, cfg, true, true);
		CHECK(p2f1.activeSetIndex == 1u && p2f1.counting);
	}

	// 11. v17r57a: flowtime=0|1 parsing on all hot routes & invalid value rejection
	{
		const auto cfg = ParseAbConfig(
			"frames=60 warmup=12 delay=30\n"
			"base: route=native,chain=1,flowtime=0\n"
			"ft_chain: route=native,chain=1,flowtime=1\n"
			"ft_dot4: route=dot4,flowtime=1\n"
			"ft_stock: route=stock,flowtime=1\n"
			"bad_ft: route=native,flowtime=2\n");
		CHECK(cfg.valid);
		CHECK(cfg.parseErrors == 1u);
		CHECK(cfg.hotSets.size() == 4u);
		CHECK(!cfg.hotSets[0].flowTime);
		CHECK(cfg.hotSets[1].flowTime && cfg.hotSets[1].chain);
		CHECK(cfg.hotSets[2].flowTime && cfg.hotSets[2].route == AbRoute::Dot4);
		CHECK(cfg.hotSets[3].flowTime && cfg.hotSets[3].route == AbRoute::Stock);
	}

	// 12. v17r57c: kMaxPassesPerExec == 128 geometry (20,640 queries) & PassNameTable interning + capacity cap
	{
		CHECK(kMaxPassesPerExec == 128u);
		CHECK(kTotalRingQueries == 20640u);
		PassNameTable tbl{};
		const uint16_t i0 = tbl.Intern(0x1122334455667788ull, 47728u, "aa016078");
		const uint16_t i0Dup = tbl.Intern(0x1122334455667788ull, 47728u, "ignored_dup");
		const uint16_t i1 = tbl.Intern(0x0000000100000002ull, 4096u, nullptr);
		const uint16_t i1Dup = tbl.Intern(0x0000000100000002ull, 4096u, nullptr);
		CHECK(i0 == 0u && i0Dup == 0u);
		CHECK(std::string(tbl.NameAt(i0)) == "aa016078");
		CHECK(i1 == 1u && i1Dup == 1u);
		CHECK(std::string(tbl.NameAt(i1)) == "cs_4096_00000003");
		// Fill to capacity (256) and verify overflow returns kInvalidIndex without corrupting existing names
		for (uint32_t k = 2u; k < PassNameTable::kCapacity; ++k)
		{
			const uint16_t idx = tbl.Intern(0xABCDEF0000000000ull + k, 1024u + k, nullptr);
			CHECK(idx == static_cast<uint16_t>(k));
		}
		CHECK(tbl.Intern(0x9999999999999999ull, 9999u, nullptr) == PassNameTable::kInvalidIndex);
		CHECK(tbl.NameAt(PassNameTable::kInvalidIndex) == nullptr);
		CHECK(std::string(tbl.NameAt(0u)) == "aa016078");
		// Simulated passOverflow counting for >128 passes in one Execute
		uint32_t recorded = 0u;
		uint32_t overflow = 0u;
		for (uint32_t d = 0u; d < 140u; ++d)
		{
			if (recorded < kMaxPassesPerExec) ++recorded;
			else ++overflow;
		}
		CHECK(recorded == 128u && overflow == 12u);
	}

	// v17r58k: RDNA 2 hybrid route parser, ResolveLayerVariant, and pair-boundary mask latching.
	{
		// Valid 4-set RDNA 2 A/B config with hyb4 (w32+w64) and hyb3 (w32 only)
		const char* cfgTxt =
			"frames=120 warmup=24 delay=60 passes=0\n"
			"stock: route=stock\n"
			"hyb4: route=hybrid,layers=50f0c205:w32,cb391582:w32,a3c3caa1:w32,748b0baf:w64\n"
			"hyb3: route=hybrid,layers=50f0c205:w32,cb391582:w32,a3c3caa1:w32\n"
			"dot4: route=dot4\n";
		const auto cfg = ParseAbConfig(cfgTxt);
		CHECK(cfg.valid && cfg.parseErrors == 0u);
		CHECK(cfg.hotSets.size() == 4u);
		CHECK(cfg.hotSets[1].name == "hyb4" && cfg.hotSets[1].route == AbRoute::Hybrid);
		const uint32_t idx50 = FindHybridLayerIndex("50f0c205");
		const uint32_t idxCb = FindHybridLayerIndex("cb391582");
		const uint32_t idxA3 = FindHybridLayerIndex("a3c3caa1");
		const uint32_t idx74 = FindHybridLayerIndex("748b0baf");
		const uint32_t idxAa = FindHybridLayerIndex("aa016078");
		CHECK(idx50 == 5u && idxA3 == 6u && idx74 == 10u && idxCb == 11u && idxAa == 1u);
		const uint32_t expectW32 = (1u << (idx50 - 1u)) | (1u << (idxCb - 1u)) | (1u << (idxA3 - 1u));
		const uint32_t expectW64 = (1u << (idx74 - 1u));
		CHECK(cfg.hotSets[1].w32Mask == expectW32 && cfg.hotSets[1].w64Mask == expectW64);
		CHECK(cfg.hotSets[2].w32Mask == expectW32 && cfg.hotSets[2].w64Mask == 0u);

		// Parser error cases: unknown layer, invalid variant, empty list, missing layers=, layers on non-hybrid, chain=1
		uint32_t m32 = 0u, m64 = 0u;
		std::string err;
		CHECK(!ParseHybridLayerList("", m32, m64, err));
		CHECK(!ParseHybridLayerList("   ", m32, m64, err));
		CHECK(!ParseHybridLayerList("deadbeef:w32", m32, m64, err));
		CHECK(!ParseHybridLayerList("50f0c205:w16", m32, m64, err));
		CHECK(!ParseHybridLayerList("50f0c205", m32, m64, err));
		CHECK(!ParseHybridLayerList("50f0c205:w32,", m32, m64, err));
		const auto badCfg = ParseAbConfig(
			"stock: route=stock\n"
			"bad1: route=hybrid\n"
			"bad2: route=hybrid,layers=\n"
			"bad3: route=hybrid,layers=badname:w32\n"
			"bad4: route=hybrid,layers=50f0c205:native\n"
			"bad5: route=dot4,layers=50f0c205:w32\n"
			"bad6: route=hybrid,chain=1,layers=50f0c205:w32\n");
		CHECK(!badCfg.valid);
		CHECK(badCfg.hotSets.size() == 1u);
		CHECK(badCfg.parseErrors >= 6u);

		// ResolveLayerVariant pure tests
		CHECK(ResolveLayerVariant(AbRoute::Stock, idx50, expectW32, expectW64, true, true) == HybridLayerVariant::Stock);
		CHECK(ResolveLayerVariant(AbRoute::Dot4, idxAa, 0u, 0u, true, false) == HybridLayerVariant::W32);
		CHECK(ResolveLayerVariant(AbRoute::Dot4, idxAa, 0u, 0u, false, true) == HybridLayerVariant::Stock);
		CHECK(ResolveLayerVariant(AbRoute::Hybrid, idx50, expectW32, expectW64, true, true) == HybridLayerVariant::W32);
		CHECK(ResolveLayerVariant(AbRoute::Hybrid, idx74, expectW32, expectW64, true, true) == HybridLayerVariant::W64);
		CHECK(ResolveLayerVariant(AbRoute::Hybrid, idx74, expectW32, expectW64, true, false) == HybridLayerVariant::Stock);
		CHECK(ResolveLayerVariant(AbRoute::Hybrid, idxAa, expectW32, expectW64, true, true) == HybridLayerVariant::Stock);
		CHECK(ResolveLayerVariant(AbRoute::Hybrid, 0u, expectW32, expectW64, true, true) == HybridLayerVariant::Stock);
		CHECK(ResolveLayerVariant(AbRoute::Hybrid, 18u, expectW32, expectW64, true, true) == HybridLayerVariant::Stock);

		// Pair-boundary latching: masks only change on isPairStart=true, stay constant across gen frames 2..N
		AbConfig latchCfg = ParseAbConfig(
			"frames=2 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"hyb4: route=hybrid,layers=50f0c205:w32,748b0baf:w64\n");
		CHECK(latchCfg.valid);
		AbState st{};
		st.Init(latchCfg);
		uint32_t latchedW32 = 0xFFFFFFFFu, latchedW64 = 0xFFFFFFFFu;
		// First 2 real frames -> stock (masks 0, 0)
		for (int f = 0; f < 2; ++f)
		{
			const auto s1 = NextState(st, latchCfg, true, true);
			latchedW32 = latchCfg.hotSets[s1.activeSetIndex].w32Mask;
			latchedW64 = latchCfg.hotSets[s1.activeSetIndex].w64Mask;
			CHECK(latchedW32 == 0u && latchedW64 == 0u);
			// Gen frame 2 (isPairStart=false) keeps same set/masks
			const auto s2 = NextState(st, latchCfg, false, true);
			CHECK(s2.activeSetIndex == s1.activeSetIndex);
		}
		// Next real frame switches to hyb4 at pair boundary
		const auto sHyb = NextState(st, latchCfg, true, true);
		latchedW32 = latchCfg.hotSets[sHyb.activeSetIndex].w32Mask;
		latchedW64 = latchCfg.hotSets[sHyb.activeSetIndex].w64Mask;
		CHECK(latchedW32 == (1u << (idx50 - 1u)) && latchedW64 == (1u << (idx74 - 1u)));
		const auto sHybGen2 = NextState(st, latchCfg, false, true);
		CHECK(sHybGen2.activeSetIndex == sHyb.activeSetIndex);
	}

	// 13. Asynchronous round accounting: ring of 16, two rounds with distinct times, last block
	//     still in flight when the schedule wraps. Round 0 must not be written early, must not
	//     lose its final 16 samples, and must not leak into round 1.
	{
		AbSim sim;
		sim.Start("frames=4 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0, 20.0 });
		CHECK(sim.cfg.valid);
		CHECK(sim.TickUntilFlush(64u) == 1u);
		CHECK(sim.outputs.empty()); // last 16 pairs of round 0 are still in the ring
		CHECK(sim.ledger.PendingRounds() >= 1u);

		// Round 1 runs while round 0's final slots are harvested.
		CHECK(sim.TickUntilFlush(64u) == 1u);
		CHECK(sim.outputs.size() == 1u);
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			CHECK(r0->expected == 16u && r0->completed == 16u && r0->discarded == 0u && r0->missing == 0u);
			for (const auto& s : r0->sets)
			{
				CHECK(s.realFrameMs.size() == 8u);
				CHECK(s.expected == 8u && s.discarded == 0u && s.extra == 0u);
				bool allTen = true;
				for (double x : s.realFrameMs) allTen = allTen && (x == 10.0);
				CHECK(allTen);
				CHECK(std::string(AbSetStatus(s)) == "ok");
			}
		}
		// Drain round 1's final slots: it must contain only its own 20 ms samples.
		sim.DrainAll();
		const auto* r1 = sim.Find(1u);
		CHECK(r1 != nullptr);
		if (r1)
		{
			CHECK(r1->expected == 16u && r1->completed == 16u && r1->discarded == 0u && r1->missing == 0u);
			for (const auto& s : r1->sets)
			{
				CHECK(s.realFrameMs.size() == 8u);
				bool allTwenty = true;
				for (double x : s.realFrameMs) allTwenty = allTwenty && (x == 20.0);
				CHECK(allTwenty);
				CHECK(std::string(AbSetStatus(s)) == "ok");
			}
		}
		CHECK(sim.outputs.size() == 2u);
		const std::string csv = FormatAbSummaryCsv(r1 ? r1->sets : std::vector<AbSetStats>{});
		CHECK(csv.find("set,frames,median_ms,mean_ms,min_ms,p90_ms,gen_median_ms,pass_overflow,status\n") == 0u);
		CHECK(CountCsvFields(csv) == 9u);
	}

	// 13b. Pause: no wall clock or busy wait. If the game stops calling pairs after the round
	//      close, nothing expires; the in-flight ring can be harvested when it resumes.
	{
		AbSim sim;
		sim.Start("frames=4 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0 });
		CHECK(sim.TickUntilFlush(64u) == 1u);
		CHECK(sim.outputs.empty());
		sim.DrainAll(); // resume: harvest every slot that was in flight
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0) CHECK(r0->completed == 16u && r0->missing == 0u);
	}

	// 13c. A stale/incomplete timestamp pair is declared discarded, never summed into a
	//      partial real-frame total, and closes the round as partial without missing samples.
	{
		AbSim sim;
		sim.Start("frames=2 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0 });
		sim.Tick(/*forceLost=*/true); // first pair, set 0: incomplete sample
		for (int i = 0; i < 7; ++i) sim.Tick();
		sim.DrainAll();
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			CHECK(r0->expected == 8u && r0->completed == 7u && r0->discarded == 1u && r0->missing == 0u);
			CHECK(r0->incomplete);
			bool anyPartial = false;
			for (const auto& s : r0->sets)
				anyPartial = anyPartial || (std::string(AbSetStatus(s)) == "partial");
			CHECK(anyPartial);
		}
	}

	// 14. One last-block sample is permanently lost: the round is finalized as partial after the
	//     bounded drain deadline, and the missing sample never appears in the next round.
	{
		AbSim sim;
		sim.Start("frames=4 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0, 20.0 });
		CHECK(sim.TickUntilFlush(64u) == 1u);
		CHECK(sim.outputs.empty());
		CHECK(sim.DropOldestRingSample(0u));
		sim.DrainAll();
		CHECK(sim.Find(0u) == nullptr); // one sample still missing: no early finalize
		for (uint32_t i = 0u; i < kAbRoundDrainDeadlinePairs; ++i)
			sim.Tick();
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			CHECK(r0->missing == 1u);
			CHECK(r0->completed == 15u && r0->discarded == 0u);
			CHECK(r0->incomplete);
			bool anyPartial = false;
			for (const auto& s : r0->sets)
				anyPartial = anyPartial || (std::string(AbSetStatus(s)) == "partial");
			CHECK(anyPartial);
		}
		sim.DrainAll();
		const auto* r1 = sim.Find(1u);
		CHECK(r1 != nullptr);
		if (r1)
		{
			CHECK(r1->completed == 16u && r1->missing == 0u);
			for (const auto& s : r1->sets) CHECK(s.realFrameMs.size() == 8u);
		}
	}

	// 15. A sample for an already finalized round is rejected, never appended to the current one.
	{
		AbSim sim;
		sim.Start("frames=4 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0, 20.0 });
		CHECK(sim.TickUntilFlush(64u) == 1u);
		CHECK(sim.TickUntilFlush(64u) == 1u);
		CHECK(sim.Find(0u) != nullptr);
		const size_t before = sim.outputs.size();
		const uint64_t droppedBefore = sim.ledger.DroppedSamples();
		CompletedFrameSample late{};
		late.realFrameId = 1u;
		late.roundIndex = 0u;
		late.epoch = sim.ledger.Epoch();
		late.setId = 0u;
		late.counting = true;
		late.complete = true;
		late.realFrameMs = 99.0;
		sim.ledger.OnSample(late);
		CHECK(sim.ledger.DroppedSamples() == droppedBefore + 1u);
		CHECK(sim.outputs.size() == before);
		sim.DrainAll();
		const auto* r1 = sim.Find(1u);
		CHECK(r1 != nullptr);
		if (r1)
		{
			for (const auto& s : r1->sets)
				for (double x : s.realFrameMs) CHECK(x != 99.0);
		}
	}

	// 16. Context recreation: pending rounds are registered as incomplete, the epoch advances,
	//     and an old-epoch sample cannot enter the new round 0.
	{
		AbSim sim;
		sim.Start("frames=4 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0 });
		for (int i = 0; i < 20; ++i) sim.Tick();
		CHECK(sim.ledger.PendingRounds() > 0u);
		const uint32_t oldEpoch = sim.ledger.Epoch();
		const auto reset = sim.ledger.ResetIncomplete();
		CHECK(reset.pendingRounds > 0u);
		CHECK(reset.expectedSamples > 0u);
		CHECK(sim.ledger.Epoch() == oldEpoch + 1u);
		CompletedFrameSample stale{};
		stale.realFrameId = 5u;
		stale.roundIndex = 0u;
		stale.epoch = oldEpoch;
		stale.setId = 0u;
		stale.counting = true;
		stale.complete = true;
		stale.realFrameMs = 77.0;
		const uint64_t droppedBefore = sim.ledger.DroppedSamples();
		sim.ledger.OnSample(stale);
		CHECK(sim.ledger.DroppedSamples() == droppedBefore + 1u);

		sim.st.OnContextReset(sim.cfg);
		sim.ring = {};
		sim.seq = 0u;
		sim.outputs.clear();
		sim.flushes = 0u;
		sim.roundMs = { 30.0 };
		CHECK(sim.TickUntilFlush(64u) == 1u);
		sim.DrainAll();
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			for (const auto& s : r0->sets)
				for (double x : s.realFrameMs) CHECK(x == 30.0);
		}
	}

	// 17. An unavailable set closes without waiting; its row is unavailable while the other is ok.
	{
		AbSim sim;
		sim.Start("frames=2 warmup=0 delay=0 passes=0\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", 1, { 10.0 });
		CHECK(sim.TickUntilFlush(64u) == 1u);
		sim.DrainAll();
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			CHECK(r0->expected == 4u && r0->completed == 4u && r0->notReadyPairs == 4u && r0->missing == 0u);
			CHECK(r0->sets.size() == 2u);
			CHECK(std::string(AbSetStatus(r0->sets[0])) == "ok");
			CHECK(std::string(AbSetStatus(r0->sets[1])) == "unavailable");
			CHECK(r0->sets[0].realFrameMs.size() == 4u);
			CHECK(r0->sets[1].realFrameMs.empty());
		}
	}

	// 18. Pass overflow is preserved in the nine-column summary; frame/sample counts stay exact.
	{
		AbSim sim;
		sim.Start("frames=2 warmup=0 delay=0 passes=1\n"
			"stock: route=stock\n"
			"dot4: route=dot4\n", -1, { 10.0 });
		sim.Tick();
		sim.ring[(sim.seq - 1u) % kRingRealFrames].passOverflow = 2u;
		for (int i = 0; i < 7; ++i) sim.Tick();
		sim.DrainAll();
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			uint64_t overflow = 0u;
			for (const auto& s : r0->sets) overflow += s.passOverflow;
			CHECK(overflow == 2u);
			CHECK(r0->completed == 8u && r0->missing == 0u);
			CHECK(FormatAbSummaryCsv(r0->sets).find(",2,partial") != std::string::npos);
		}
	}

	// 19. Full profile: 3 sets x 2 ABBA slots x 240 pairs = 480 samples per set and 1,440 per
	//     round, including the last set, with the 16-deep async ring. Second round stays isolated.
	{
		AbSim sim;
		sim.Start("frames=240 warmup=60 delay=300 passes=0\n"
			"stock: route=stock\n"
			"wave32: route=dot4\n"
			"wave64: route=hybrid,layers=aa016078:w64\n", -1, { 10.0, 20.0 });
		CHECK(sim.cfg.valid);
		CHECK(sim.TickUntilFlush(3000u) == 1u);
		CHECK(sim.outputs.empty());
		sim.DrainAll();
		const auto* r0 = sim.Find(0u);
		CHECK(r0 != nullptr);
		if (r0)
		{
			CHECK(r0->expected == 1440u && r0->completed == 1440u && r0->missing == 0u && r0->discarded == 0u);
			CHECK(r0->sets.size() == 3u);
			for (const auto& s : r0->sets)
			{
				CHECK(s.realFrameMs.size() == 480u);
				CHECK(s.expected == 480u);
				CHECK(std::string(AbSetStatus(s)) == "ok");
			}
			CHECK(r0->sets[2].name == "wave64" && r0->sets[2].realFrameMs.size() == 480u);
			CHECK(CountCsvFields(FormatAbSummaryCsv(r0->sets)) == 9u);
		}
		CHECK(sim.TickUntilFlush(2500u) == 1u);
		sim.DrainAll();
		const auto* r1 = sim.Find(1u);
		CHECK(r1 != nullptr);
		if (r1)
		{
			CHECK(r1->expected == 1440u && r1->completed == 1440u && r1->missing == 0u);
			for (const auto& s : r1->sets)
			{
				CHECK(s.realFrameMs.size() == 480u);
				bool allTwenty = true;
				for (double x : s.realFrameMs) allTwenty = allTwenty && (x == 20.0);
				CHECK(allTwenty);
			}
		}
		CHECK(sim.outputs.size() == 2u);
	}

	// 20. Atomic write success requires every stage; the summary keeps exactly nine columns.
	{
		AbWriteStatus ok{ true, true, true, true, true };
		CHECK(AbWriteSucceeded(ok));
		for (int bit = 0; bit < 5; ++bit)
		{
			AbWriteStatus bad = ok;
			if (bit == 0) bad.opened = false;
			if (bit == 1) bad.wroteAll = false;
			if (bit == 2) bad.flushed = false;
			if (bit == 3) bad.closed = false;
			if (bit == 4) bad.renamed = false;
			CHECK(!AbWriteSucceeded(bad));
		}
		const std::vector<AbSetStats> one = {
			{ "stock", { 1.0, 2.0 }, { 1.0, 2.0 }, false, false, 0u, 2u, 0u, 0u }
		};
		CHECK(CountCsvFields(FormatAbSummaryCsv(one)) == 9u);
		const std::string headerOnly = FormatAbSummaryCsv({});
		CHECK(std::count(headerOnly.begin(), headerOnly.end(), ',') == 8);
		const AbSetStats notReadyWithData{ "nr", { 1.0 }, {}, false, true, 0u, 1u, 0u, 0u };
		CHECK(std::string(AbSetStatus(notReadyWithData)) == "partial");
	}

	// 21. Profiler/A-B off: the ledger is inert, produces nothing and appends no sample.
	{
		AbRoundLedger off;
		CHECK(!off.IsEnabled());
		off.OnPair(0u, 0u, true, false, false);
		CompletedFrameSample s{};
		s.roundIndex = 0u;
		s.counting = true;
		s.complete = true;
		s.realFrameMs = 1.0;
		off.OnSample(s);
		off.CloseRound(0u);
		AbRoundOutput out{};
		CHECK(!off.PopFinalized(out));
	}

	// 22. RC3 official Hybrid7 profile policy: exact mask, strict Navi 21 1002:73A5 gating,
	//     and guaranteed fallback to Stock (never full DOT4) on any failure.
	{
		uint32_t parsedW32 = 0u, parsedW64 = 0u;
		std::string err;
		CHECK(ParseHybridLayerList(kRdna2OfficialHybrid7Mask, parsedW32, parsedW64, err));
		CHECK(parsedW32 == kRdna2OfficialHybrid7W32Mask);
		CHECK(parsedW64 == 0u);

		auto makeValidNavi21 = []() {
			Rdna2ProfileInput in{};
			in.profileEnv = "hybrid7";
			in.hybridEnv = kRdna2OfficialHybrid7Mask;
			in.dot4OptIn = true;
			in.isAmd = true;
			in.isRdna2 = true;
			in.vendorId = 0x1002u;
			in.deviceId = 0x73A5u;
			in.probeSource = "vkd3d_physical_device";
			in.dxgiSpoofed = true;
			in.probeAmbiguous = false;
			in.sm66Supported = true;
			in.checkLoadedShaders = true;
			in.loadedW32Mask = kRdna2OfficialHybrid7W32Mask;
			return in;
		};

		auto assertStockFallback = [](const Rdna2ProfileDecision& d, std::string_view expectedReason) {
			CHECK(d.effectiveRoute == Rdna2EffectiveRoute::Stock);
			CHECK(d.effectiveProfileName == "stock");
			CHECK(d.fallbackReason == expectedReason);
			CHECK(!d.allowDot4OptIn);
			CHECK(!d.hybridActive);
			CHECK(!d.officialHybrid7);
			CHECK(d.w32Mask == 0u);
			CHECK(d.w64Mask == 0u);
		};

		// Positive: RX 6950 XT (1002:73A5) with trusted sources (including DXGI-spoofed NVIDIA)
		for (const char* src : { "dxcore", "d3dkmt_device_ids", "vkd3d_physical_device" })
		{
			auto in = makeValidNavi21();
			in.probeSource = src;
			const auto d = ResolveRdna2Profile(in);
			CHECK(d.effectiveRoute == Rdna2EffectiveRoute::Hybrid7);
			CHECK(d.effectiveProfileName == "hybrid7");
			CHECK(d.fallbackReason == "none");
			CHECK(d.allowDot4OptIn);
			CHECK(d.hybridActive);
			CHECK(d.officialHybrid7);
			CHECK(d.w32Mask == kRdna2OfficialHybrid7W32Mask);
			CHECK(d.w64Mask == 0u);
		}
		for (auto src : {"dxgi_getdesc1", "enum_display_devices"})
		{
			auto in = makeValidNavi21();
			in.dxgiSpoofed = false;
			in.probeSource = src;
			assertStockFallback(ResolveRdna2Profile(in), "identity_uncertain");
		}
		const auto officialBits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(true));
		for (unsigned i = 0; i < 17; ++i)
		{
			const auto bit = 1u << i;
			CHECK(ExecutableRdna2State(officialBits, bit) ==
				((bit & kRdna2OfficialHybrid7W32Mask) ? 0u : officialBits));
			CHECK(ExecutableRdna2State(0, bit) == 0u);
		}
		Rdna2PairLatch failureLatch;
		CHECK(failureLatch.CaptureForExecute(1u, 1u, 2u, officialBits).officialHybrid7);
		const auto failedBits = ExecutableRdna2State(officialBits, 1u << 3u);
		CHECK(failureLatch.CaptureForExecute(1u, 2u, 2u, failedBits).officialHybrid7);
		CHECK(!failureLatch.CaptureForExecute(1u, 1u, 2u, failedBits).hybridActive);
		auto manual = MakeRdna2UiRuntimeState(true);
		manual.officialHybrid7 = false;
		CHECK(ExecutableRdna2State(PackRdna2RuntimeState(manual), ~0u) == PackRdna2RuntimeState(manual));
		// Positive: corroborated DXGI and display IDs
		{
			auto in = makeValidNavi21();
			in.probeSource = "dxgi_display_match";
			in.dxgiSpoofed = false;
			const auto d = ResolveRdna2Profile(in);
			CHECK(d.effectiveRoute == Rdna2EffectiveRoute::Hybrid7);
			CHECK(d.officialHybrid7);
		}
		// Positive: profile-only env without explicit XEFG_RDNA2_HYBRID
		{
			auto in = makeValidNavi21();
			in.hybridEnv = "";
			const auto d = ResolveRdna2Profile(in);
			CHECK(d.effectiveRoute == Rdna2EffectiveRoute::Hybrid7);
			CHECK(d.w32Mask == kRdna2OfficialHybrid7W32Mask);
		}

		// Positive: listed RX 6000 adapters select automatic Hybrid7 on the WMMA path under Wine/Proton.
		// Both the automatic "hybrid7" request and the explicit "hybrid7-experimental" alias are accepted.
		CHECK(!Rdna2UsedDot4(0, 0)); // Stock, even with 28 intercepted dispatches
		CHECK(Rdna2UsedDot4(12, 0));
		CHECK(Rdna2UsedDot4(0, 1));
		CHECK(Rdna2UsedDot4(1, 1));
		for (uint32_t id : {0x73AFu, 0x73BFu, 0x73DFu, 0x73E0u, 0x73EFu, 0x73FFu, 0x7424u, 0x743Fu})
		{
			auto in = makeValidNavi21();
			in.deviceId = id;
			in.wineOrProton = true;
			for (const char* profile : {"hybrid7", "hybrid7-experimental"})
			{
				in.profileEnv = profile;
				for (const auto mask : {kRdna2OfficialHybrid7Mask, std::string_view{}})
				{
					in.hybridEnv = mask;
					in.dot4OptIn = !mask.empty();
					const auto d = ResolveRdna2Profile(in);
					CHECK(d.requestedProfile == profile);
					CHECK(d.effectiveRoute == Rdna2EffectiveRoute::Hybrid7);
					CHECK(d.effectiveProfileName == "hybrid7");
					CHECK(d.fallbackReason == "none");
					CHECK(d.officialHybrid7 && d.hybridActive && d.allowDot4OptIn);
					CHECK(d.w32Mask == kRdna2OfficialHybrid7W32Mask && !d.w64Mask);
				}
			}
			in.profileEnv = "stock";
			assertStockFallback(ResolveRdna2Profile(in), "profile_stock");
			auto autoIn = makeValidNavi21();
			autoIn.deviceId = id;
			autoIn.wineOrProton = true;
			autoIn.profileEnv = "hybrid7";
			auto bad = autoIn;
			bad.wineOrProton = false;
			assertStockFallback(ResolveRdna2Profile(bad), "experimental_requires_wine");
			bad = autoIn; bad.isUma = true;
			assertStockFallback(ResolveRdna2Profile(bad), "experimental_requires_discrete");
			bad = autoIn; bad.probeAmbiguous = true;
			assertStockFallback(ResolveRdna2Profile(bad), "identity_ambiguous");
			bad = autoIn; bad.probeSource = "dxgi_getdesc1";
			assertStockFallback(ResolveRdna2Profile(bad), "identity_uncertain");
			bad = autoIn; bad.dot4EnvOff = true;
			for (const auto profile : {"hybrid7", "hybrid7-experimental"})
			{
				bad.profileEnv = profile;
				assertStockFallback(ResolveRdna2Profile(bad), "rdna2_dot4_env_off");
			}
			bad = autoIn; bad.dot4Split = true;
			assertStockFallback(ResolveRdna2Profile(bad), "incompatible_dot4_mode");
			bad = autoIn; bad.dot4Wave64 = true;
			assertStockFallback(ResolveRdna2Profile(bad), "incompatible_dot4_mode");
			bad = autoIn; bad.sm66Supported = false;
			assertStockFallback(ResolveRdna2Profile(bad), "sm_6_6_unsupported");
			for (const auto profile : {"hybrid7", "hybrid7-experimental"})
			{
				bad = autoIn; bad.profileEnv = profile; bad.checkLoadedShaders = false;
				assertStockFallback(ResolveRdna2Profile(bad), "shader_inventory_unknown");
				bad = autoIn; bad.profileEnv = profile; bad.hybridEnv = "efbe3788:w32";
				assertStockFallback(ResolveRdna2Profile(bad), "mask_mismatch");
				for (unsigned bit = 0; bit < 17; ++bit)
				{
					if (!(kRdna2OfficialHybrid7W32Mask & (1u << bit))) continue;
					bad = autoIn; bad.profileEnv = profile; bad.loadedW32Mask &= ~(1u << bit);
					assertStockFallback(ResolveRdna2Profile(bad), "missing_required_shaders");
				}
			}
		}
		// Reference GPU keeps DOT4=0 fallback across all profile spellings.
		{
			auto bad = makeValidNavi21();
			bad.dot4EnvOff = true;
			for (const auto profile : {"", "hybrid7", "hybrid7-experimental"})
			{
				bad.profileEnv = profile;
				assertStockFallback(ResolveRdna2Profile(bad), "rdna2_dot4_env_off");
			}
		}
		for (uint32_t id : {0x73A1u, 0x73A3u, 0x73E3u, 0x73CEu, 0x7422u, 0x164Eu, 0x163Fu, 0x744Cu, 0xFFFFu})
		{
			for (const char* profile : {"hybrid7", "hybrid7-experimental"})
			{
				auto in = makeValidNavi21();
				in.deviceId = id;
				in.profileEnv = profile;
				in.wineOrProton = true;
				assertStockFallback(ResolveRdna2Profile(in), "device_not_validated");
			}
		}
		{
			auto in = makeValidNavi21();
			in.profileEnv = "hybrid7";
			CHECK(ResolveRdna2Profile(in).officialHybrid7);
			in.vendorId = 0x10de;
			in.deviceId = 0x73BF;
			in.wineOrProton = true;
			assertStockFallback(ResolveRdna2Profile(in), "device_not_validated");
		}
		// Negative: RDNA 3 (0x744C) and RDNA 4 (0x7550)
		for (uint32_t dev : { 0x744Cu, 0x7550u })
		{
			auto in = makeValidNavi21();
			in.isRdna2 = false;
			in.deviceId = dev;
			assertStockFallback(ResolveRdna2Profile(in), "arch_not_rdna2");
		}
		// Negative: NVIDIA and Intel
		{
			auto in = makeValidNavi21();
			in.isAmd = false;
			in.isRdna2 = false;
			in.vendorId = 0x10DEu;
			in.deviceId = 0x2684u;
			assertStockFallback(ResolveRdna2Profile(in), "not_amd");
		}
		{
			auto in = makeValidNavi21();
			in.isAmd = false;
			in.isRdna2 = false;
			in.vendorId = 0x8086u;
			in.deviceId = 0x56A0u;
			assertStockFallback(ResolveRdna2Profile(in), "not_amd");
		}
		// Negative: uncertain or spoofed-unverified identity
		{
			auto in = makeValidNavi21();
			in.deviceId = 0u;
			assertStockFallback(ResolveRdna2Profile(in), "identity_uncertain");
		}
		for (const char* badSrc : { "none", "d3dkmt_umd", "" })
		{
			auto in = makeValidNavi21();
			in.probeSource = badSrc;
			assertStockFallback(ResolveRdna2Profile(in), "identity_uncertain");
		}
		{
			auto in = makeValidNavi21();
			in.probeSource = "dxgi_getdesc1";
			in.dxgiSpoofed = true;
			assertStockFallback(ResolveRdna2Profile(in), "identity_uncertain");
		}
		// Negative: ambiguous multi-GPU enum_display_devices
		{
			auto in = makeValidNavi21();
			in.probeAmbiguous = true;
			assertStockFallback(ResolveRdna2Profile(in), "identity_ambiguous");
		}
		// Negative: invalid mask syntax and mismatched mask (e.g. Hybrid6 or w64)
		{
			auto in = makeValidNavi21();
			in.hybridEnv = "not_a_layer:w32";
			const auto d = ResolveRdna2Profile(in);
			assertStockFallback(d, "invalid_mask");
			CHECK(!d.parseError.empty());
		}
		{
			auto in = makeValidNavi21();
			in.hybridEnv = "efbe3788:w32,50f0c205:w32,748b0baf:w32,55e5d6b9:w32,34517926:w32,3453044:w32";
			assertStockFallback(ResolveRdna2Profile(in), "mask_mismatch");
		}
		// Negative: missing any of the 7 required Wave32 shaders (e.g. a3c3caa1 missing)
		{
			auto in = makeValidNavi21();
			in.loadedW32Mask = kRdna2OfficialHybrid7W32Mask & ~(1u << 5u);
			assertStockFallback(ResolveRdna2Profile(in), "missing_required_shaders");
		}
		// Negative: SM 6.6 unsupported, incompatible dot4 mode, explicit DOT4=0
		{
			auto in = makeValidNavi21();
			in.sm66Supported = false;
			assertStockFallback(ResolveRdna2Profile(in), "sm_6_6_unsupported");
		}
		{
			auto in = makeValidNavi21();
			in.dot4Wave64 = true;
			assertStockFallback(ResolveRdna2Profile(in), "incompatible_dot4_mode");
		}
		{
			auto in = makeValidNavi21();
			in.dot4EnvOff = true;
			assertStockFallback(ResolveRdna2Profile(in), "rdna2_dot4_env_off");
		}
		// Explicit profile=stock or unknown profile -> Stock (even if dot4OptIn=true)
		{
			auto in = makeValidNavi21();
			in.profileEnv = "stock";
			assertStockFallback(ResolveRdna2Profile(in), "profile_stock");
		}
		{
			auto in = makeValidNavi21();
			in.profileEnv = "hybrid6";
			assertStockFallback(ResolveRdna2Profile(in), "unknown_profile");
		}
		// Legacy compatibility when XEFG_RDNA2_PROFILE is unset
		{
			Rdna2ProfileInput in{};
			in.isAmd = true;
			in.isRdna2 = true;
			in.vendorId = 0x1002u;
			in.deviceId = 0x73DFu;
			const auto dDefault = ResolveRdna2Profile(in);
			CHECK(dDefault.effectiveRoute == Rdna2EffectiveRoute::Stock);
			CHECK(!dDefault.allowDot4OptIn && !dDefault.hybridActive);

			in.dot4OptIn = true;
			in.hybridEnv = "efbe3788:w32";
			const auto dManual = ResolveRdna2Profile(in);
			CHECK(dManual.effectiveRoute == Rdna2EffectiveRoute::HybridManual);
			CHECK(dManual.hybridActive && !dManual.officialHybrid7);
			CHECK(dManual.w32Mask == (1u << 3u));
		}
		// RC7 A2/A3: atomic packed runtime state prevents torn DOT4 transitions & preserves externalControl
		{
			const auto onSt = MakeRdna2UiRuntimeState(true);
			const auto onUnpacked = UnpackRdna2RuntimeState(PackRdna2RuntimeState(onSt));
			CHECK(onUnpacked.dot4OptIn && onUnpacked.hybridActive && onUnpacked.officialHybrid7);
			CHECK(!onUnpacked.externalControl);
			CHECK(onUnpacked.w32Mask == kRdna2OfficialHybrid7W32Mask && onUnpacked.w64Mask == 0u);

			const auto offSt = MakeRdna2UiRuntimeState(false);
			const auto offUnpacked = UnpackRdna2RuntimeState(PackRdna2RuntimeState(offSt));
			CHECK(!offUnpacked.dot4OptIn && !offUnpacked.hybridActive && !offUnpacked.officialHybrid7);
			CHECK(!offUnpacked.externalControl);
			CHECK(offUnpacked.w32Mask == 0u && offUnpacked.w64Mask == 0u);

			Rdna2RuntimeState extSt{};
			extSt.dot4OptIn = false;
			extSt.hybridActive = false;
			extSt.officialHybrid7 = false;
			extSt.externalControl = true;
			const auto extUnpacked = UnpackRdna2RuntimeState(PackRdna2RuntimeState(extSt));
			CHECK(extUnpacked.externalControl && !extUnpacked.dot4OptIn && !extUnpacked.hybridActive);
		}
		// RC8 A2: 1-based pair-boundary latch across 2x/3x/4x, mid-pair toggles, and interleaved contexts
		{
			const uint64_t h7Bits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(true));
			const uint64_t stockBits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(false));
			Rdna2PairLatch latch{};
			const uintptr_t ctxA = 0x1000u;
			const uintptr_t ctxB = 0x2000u;

			// 4x pair on ctxA starts with Hybrid7 at frameIndex=1; mid-pair toggle to Stock MUST NOT leak into frames 2 and 3
			const auto a1 = latch.CaptureForExecute(ctxA, 1u, h7Bits);
			CHECK(a1.hybridActive && a1.dot4OptIn && a1.w32Mask == kRdna2OfficialHybrid7W32Mask);
			const auto a2 = latch.CaptureForExecute(ctxA, 2u, stockBits);
			CHECK(a2.hybridActive && a2.dot4OptIn && a2.w32Mask == kRdna2OfficialHybrid7W32Mask);
			const auto a3 = latch.CaptureForExecute(ctxA, 3u, stockBits);
			CHECK(a3.hybridActive && a3.dot4OptIn && a3.w32Mask == kRdna2OfficialHybrid7W32Mask);

			// Interleaved ctxB starting a new pair at frameIndex=1 immediately picks up Stock
			const auto b1 = latch.CaptureForExecute(ctxB, 1u, stockBits);
			CHECK(!b1.hybridActive && !b1.dot4OptIn && b1.w32Mask == 0u);

			// Next pair on ctxA (frameIndex=1) now transitions cleanly to Stock, and mid-pair toggle back to H7 stays Stock on frame 2
			const auto aNext1 = latch.CaptureForExecute(ctxA, 1u, stockBits);
			CHECK(!aNext1.hybridActive && !aNext1.dot4OptIn && aNext1.w32Mask == 0u);
			const auto aNext2 = latch.CaptureForExecute(ctxA, 2u, h7Bits);
			CHECK(!aNext2.hybridActive && !aNext2.dot4OptIn && aNext2.w32Mask == 0u);

			// 2x pair on ctxA (frameIndex=1) transitions back to Hybrid7 immediately on the next pair
			const auto a2x = latch.CaptureForExecute(ctxA, 1u, h7Bits);
			CHECK(a2x.hybridActive && a2x.dot4OptIn && a2x.w32Mask == kRdna2OfficialHybrid7W32Mask);
		}
		// RC9 A2: 9 contexts (Codex RC8 repro) no longer evict an in-pair context; transition flag is reported once
		{
			const uint64_t h7Bits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(true));
			const uint64_t stockBits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(false));
			Rdna2PairLatch latch{};
			bool changed = false;
			const auto a1 = latch.CaptureForExecute(0x1000u, 1u, 2u, h7Bits, &changed);
			CHECK(a1.hybridActive && changed);
			// 8 other contexts start pairs while ctxA is mid-pair; with 8 slots one of them used to evict ctxA.
			for (uintptr_t ctx = 0x2000u; ctx < 0x2800u; ctx += 0x100u)
			{
				changed = false;
				const auto b = latch.CaptureForExecute(ctx, 1u, 2u, stockBits, &changed);
				CHECK(!b.hybridActive);
			}
			// Published state switched to Stock mid-pair, yet ctxA frame 2 keeps its latched Hybrid7.
			changed = false;
			const auto a2 = latch.CaptureForExecute(0x1000u, 2u, 2u, stockBits, &changed);
			CHECK(a2.hybridActive && a2.dot4OptIn && a2.w32Mask == kRdna2OfficialHybrid7W32Mask);
			CHECK(!changed);
			// Next pair on ctxA latches the new Stock state and reports the transition.
			changed = false;
			const auto aNext = latch.CaptureForExecute(0x1000u, 1u, 1u, stockBits, &changed);
			CHECK(!aNext.hybridActive && changed);
			CHECK(!aNext.dot4OptIn && aNext.w32Mask == 0u);
		}
		// RC10 P1: frameCount completes a pair, per-batch single calls complete it, inactive slots are evicted first,
		// Forget removes a destroyed context, and a new context reports its initial latched state once.
		{
			const uint64_t h7Bits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(true));
			const uint64_t stockBits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(false));
			Rdna2PairLatch latch{};
			bool changed = false;
			const auto a1 = latch.CaptureForExecute(0x1000u, 1u, 2u, h7Bits, &changed);
			CHECK(a1.hybridActive && changed);
			changed = true;
			const auto a2 = latch.CaptureForExecute(0x1000u, 2u, 2u, stockBits, &changed);
			CHECK(a2.hybridActive && !changed);
			changed = false;
			const auto b1 = latch.CaptureForExecute(0x2000u, 1u, 2u, h7Bits, &changed);
			CHECK(b1.hybridActive && changed); // new context reports even with the same published bits
			changed = true;
			const auto b2 = latch.CaptureForExecute(0x2000u, 2u, 2u, stockBits, &changed);
			CHECK(b2.hybridActive && !changed);

			// Destroyed context drops its slot and starts fresh on the next Execute.
			latch.Forget(0x1000u);
			latch.Forget(0xDEADBEEFu);
			changed = false;
			const auto aAfterForget = latch.CaptureForExecute(0x1000u, 2u, 2u, stockBits, &changed);
			CHECK(!aAfterForget.hybridActive && changed);
		}
		{
			const uint64_t h7Bits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(true));
			const uint64_t stockBits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(false));
			Rdna2PairLatch latch{};
			bool changed = false;
			const auto first = latch.CaptureForExecute(0x1000u, 1u, 2u, h7Bits, &changed);
			CHECK(first.hybridActive && changed);
			for (uintptr_t ctx = 0x2000u; ctx < 0x2000u + 31u * 0x100u; ctx += 0x100u)
			{
				changed = false;
				const auto v = latch.CaptureForExecute(ctx, 1u, 2u, stockBits, &changed);
				CHECK(!v.hybridActive && changed);
			}
			// Complete the first pair with frame 2: its slot becomes inactive while preserving Hybrid7.
			changed = true;
			const auto first2 = latch.CaptureForExecute(0x1000u, 2u, 2u, stockBits, &changed);
			CHECK(first2.hybridActive && !changed);
			// 33rd context must evict the inactive slot, not any in-pair context.
			changed = false;
			const auto extra = latch.CaptureForExecute(0x9000u, 1u, 2u, stockBits, &changed);
			CHECK(!extra.hybridActive && changed);
			changed = false;
			const auto firstFresh = latch.CaptureForExecute(0x1000u, 2u, 2u, stockBits, &changed);
			CHECK(!firstFresh.hybridActive && changed);
		}
		{
			const uint64_t h7Bits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(true));
			const uint64_t stockBits = PackRdna2RuntimeState(MakeRdna2UiRuntimeState(false));
			Rdna2PairLatch latch{};
			bool changed = false;
			// Per-batch single call (frameIndex=1, params.frameCount=0 -> completesPair=true) marks the pair inactive.
			const auto target = latch.CaptureForExecute(0x1000u, 1u, 2u, h7Bits, &changed, true);
			CHECK(target.hybridActive && changed);
			for (uintptr_t ctx = 0x2000u; ctx < 0x2000u + 31u * 0x100u; ctx += 0x100u)
				latch.CaptureForExecute(ctx, 1u, 2u, stockBits);
			latch.CaptureForExecute(0x9000u, 1u, 2u, stockBits);
			changed = false;
			const auto fresh = latch.CaptureForExecute(0x1000u, 2u, 2u, stockBits, &changed);
			CHECK(!fresh.hybridActive && changed);
		}
		// RC9 B2: malformed manual mask with explicit DOT4 must fail closed to Stock, never full DOT4.
		{
			Rdna2ProfileInput in{};
			in.isAmd = true;
			in.isRdna2 = true;
			in.vendorId = 0x1002u;
			in.deviceId = 0x73DFu;
			in.dot4OptIn = true;
			in.hybridEnv = "not_a_layer:w32";
			const auto d = ResolveRdna2Profile(in);
			CHECK(d.effectiveRoute == Rdna2EffectiveRoute::Stock);
			CHECK(d.effectiveProfileName == "stock");
			CHECK(d.fallbackReason == "invalid_manual_mask");
			CHECK(!d.allowDot4OptIn && !d.hybridActive && !d.officialHybrid7);
			CHECK(!d.parseError.empty());

			in.hybridEnv = "efbe3788:w32,invalid_entry";
			const auto d2 = ResolveRdna2Profile(in);
			CHECK(d2.effectiveRoute == Rdna2EffectiveRoute::Stock);
			CHECK(d2.fallbackReason == "invalid_manual_mask");
			CHECK(!d2.allowDot4OptIn);

			in.hybridEnv = "__invalid_env__";
			const auto d3 = ResolveRdna2Profile(in);
			CHECK(d3.effectiveRoute == Rdna2EffectiveRoute::Stock);
			CHECK(d3.fallbackReason == "invalid_manual_mask");
			CHECK(!d3.allowDot4OptIn);
		}
	}

	std::printf("ab_policy_test: %d checks, %d failed\n", gChecks, gFailures);
	return gFailures ? 1 : 0;
}
