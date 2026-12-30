// SPDX-License-Identifier: GPL-3.0-or-later
//
// Linux unit tests for Round 10 Step A.1 & A.2:
//   - PairInvalidPolicy exact reason bitmask discrimination (including reset=0 + camera_cut vs reset=1)
//   - EvalDiag::Tracker missing_pair per-cause counters & breakdown formatting for 2x and 3x
//   - VisualCapturePolicy::RingController non-blocking ring, saturation drops, budget, resize, context switch,
//     unsupported format, allocation failure, shutdown teardown drops, HDR/FP16 metadata and JSONL fields.

#include "EvalDiagnosticsPolicy.h"
#include "FgResetPolicy.h"
#include "VisualCapturePolicy.h"

#include <cstdio>
#include <string>

namespace
{
int gChecks = 0;
int gFailed = 0;

#define CHECK(expr) do { \
	++gChecks; \
	if (!(expr)) { \
		++gFailed; \
		std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
	} \
} while (0)
} // namespace

int main()
{
    {
        using namespace VisualCapturePolicy;
        CHECK(ClampSlots(0) == 4);
        CHECK(ClampSlots(17) == 12);
        for (unsigned cap : {8u,12u}) {
            RingController r;
            Config cfg{};
            cfg.enabled=true; cfg.outputDir="mock"; cfg.slotCount=cap;
            r.Arm(cfg);
            for (int cycle=0; cycle<256; ++cycle) {
                for (unsigned j=0; j<12; ++j)
                    CHECK((r.TryAcquireSlot(28u)>=0)==(j<cap));
                CHECK(r.PollReady([](unsigned){return false;})==0);
                CHECK(r.PollReady([](unsigned){return true;})==cap);
                for(unsigned j=0;j<cap;++j) {
                    auto idx=r.TakeNextReady();
                    CHECK(idx>=0);
                    r.ReleaseSlot(idx,true);
                }
                CHECK(r.InFlightCount()==0);
            }
            CHECK(r.Drops().ringBusy==(12-cap)*256);
        }
    }
	{
        using namespace VisualCapturePolicy;
        Config cfg{};
        cfg.enabled = true;
        cfg.outputDir = "test";
        cfg.skipRealFrames = 1;
        cfg.maxFrames = 5;
        cfg.pairGap = 3;
        RingController ring{};
        ring.Arm(cfg);
        for (int i=0;i<15;++i)
            CHECK(ring.BeginRealFrameWindow() == (i==1 || i==2 || i==6 || i==7 || i==11));
        cfg.pairGap = 0;
        ring.Arm(cfg);
        for (int i=0;i<8;++i)
            CHECK(ring.BeginRealFrameWindow() == (i>=1 && i<=5));
    }
    // 1. PairInvalidPolicy discrimination (never collapses causes)
	{
		using namespace PairInvalidPolicy;
		CHECK(ComputeMask(true, true, 0u, false, false) == 0u);
		CHECK(FormatReasons(0u) == "none");

		// Synthetic control: reset=0, camera_cut active
		const uint32_t camOnly = ComputeMask(true, true, FgResetPolicy::kCameraCut, false, false);
		CHECK(camOnly == kCameraCut);
		CHECK(FormatReasons(camOnly) == "camera_cut");

		// Short-circuit vs real combined causes
		const uint32_t resetAndPause = ComputeMask(true, true,
			FgResetPolicy::kGameReset | FgResetPolicy::kLongPause, false, false);
		CHECK(resetAndPause == (kGameReset | kLongPause));
		CHECK(FormatReasons(resetAndPause) == "game_reset,long_pause");

		const uint32_t allFail = ComputeMask(false, false,
			FgResetPolicy::kSubrect | FgResetPolicy::kGhostBuster, true, true);
		CHECK((allFail & kNotCaptured) != 0u);
		CHECK((allFail & kNoPrevious) != 0u);
		CHECK((allFail & kSubrect) != 0u);
		CHECK((allFail & kGhostBuster) != 0u);
		CHECK((allFail & kUiCooldown) != 0u);
		CHECK((allFail & kHudlessMismatch) != 0u);
		CHECK((allFail & kGameReset) == 0u);
	}

	// 2. EvalDiag::Tracker per-cause missing_pair accounting for 2x and 3x
	{
		EvalDiag::Tracker t{};
		// 3x: one real frame with 2 subframes failing due to game_reset
		t.RecordOutcome(EvalDiag::EvalOutcome::MissingPair, true);
		t.RecordMissingPairReason(PairInvalidPolicy::kGameReset);
		t.RecordOutcome(EvalDiag::EvalOutcome::MissingPair, false);
		t.RecordMissingPairReason(PairInvalidPolicy::kGameReset);
		// One subframe failing due to camera_cut only (reset=0)
		t.RecordOutcome(EvalDiag::EvalOutcome::MissingPair, true);
		t.RecordMissingPairReason(PairInvalidPolicy::kCameraCut);
		// Unclassified
		t.RecordOutcome(EvalDiag::EvalOutcome::MissingPair, false);
		t.RecordMissingPairReason(0u);

		CHECK(t.MissingPairCount() == 4u);
		CHECK(t.MissingPairReasonCount(2u) == 2u); // game_reset
		CHECK(t.MissingPairReasonCount(5u) == 1u); // camera_cut
		CHECK(t.MissingPairUnclassifiedCount() == 1u);
		const std::string line = t.FormatMissingPairBreakdown("D3D12", "release");
		CHECK(line.find("eval_missing_pair [D3D12/release] total=4") != std::string::npos);
		CHECK(line.find("game_reset=2") != std::string::npos);
		CHECK(line.find("camera_cut=1") != std::string::npos);
		CHECK(line.find("unclassified=1") != std::string::npos);
		// Summary line stays backward compatible
		CHECK(t.FormatSummary("D3D12", "periodic").find("missing_pair=4") != std::string::npos);
	}

	// 3. VisualCapturePolicy default OFF & format metadata preservation
	{
		using namespace VisualCapturePolicy;
		RingController ring{};
		Config offCfg{};
		ring.Arm(offCfg);
		CHECK(!ring.IsActive());
		CHECK(!ring.BeginRealFrameWindow());
		CHECK(ring.TryAcquireSlot(28u) == -1);
		CHECK(ring.Drops().shutdown == 1u);

		CHECK(BytesPerPixel(28u) == 4u);  // R8G8B8A8_UNORM
		CHECK(BytesPerPixel(24u) == 4u);  // R10G10B10A2_UNORM (HDR10)
		CHECK(BytesPerPixel(10u) == 8u);  // R16G16B16A16_FLOAT (FP16)
		CHECK(BytesPerPixel(41u) == 4u);  // R32_FLOAT (depth)
		CHECK(BytesPerPixel(34u) == 4u);  // R16G16_FLOAT (mvecs)
		CHECK(BytesPerPixel(999u) == 0u); // unknown
		CHECK(std::string(ClassifyColorspace(24u)) == "hdr10_pq");
		CHECK(std::string(ClassifyColorspace(10u)) == "hdr_scrgb_fp16");
		CHECK(std::string(ClassifyColorspace(28u)) == "sdr_unorm");
	}

	// 4. Non-blocking ring saturation, polling, budget, skip window
	{
		using namespace VisualCapturePolicy;
		RingController ring{};
		Config cfg{};
		cfg.enabled = true;
		cfg.outputDir = "/tmp/cap";
		cfg.maxFrames = 2u;
		cfg.slotCount = 2u;
		cfg.skipRealFrames = 1u;
		ring.Arm(cfg);
		CHECK(ring.IsActive());
		CHECK(!ring.BeginRealFrameWindow()); // skipped warmup frame
		CHECK(ring.BeginRealFrameWindow());  // frame 1 in window
		CHECK(ring.BeginRealFrameWindow());  // frame 2 in window
		CHECK(!ring.BeginRealFrameWindow()); // budget exhausted
		CHECK(ring.IsBudgetDone());
		CHECK(ring.Drops().budgetReached == 1u);

		const int32_t s0 = ring.TryAcquireSlot(28u);
		const int32_t s1 = ring.TryAcquireSlot(10u); // FP16 allowed
		CHECK(s0 == 0 && s1 == 1);
		CHECK(ring.TryAcquireSlot(28u) == -1);       // ring full -> non-blocking drop
		CHECK(ring.Drops().ringBusy == 1u);
		CHECK(ring.TryAcquireSlot(999u) == -1);      // unsupported format
		CHECK(ring.Drops().unsupportedFormat == 1u);

		// Complete slot 1 only
		CHECK(ring.PollReady([](uint32_t i) { return i == 1u; }) == 1u);
		CHECK(ring.TakeNextReady() == 1);
		CHECK(ring.GetSlotState(1u) == SlotState::Writing);
		ring.ReleaseSlot(1u, true);
		CHECK(ring.GetSlotState(1u) == SlotState::Free);
		CHECK(ring.RecordsWritten() == 1u);

		// Abort on alloc failure
		const int32_t s2 = ring.TryAcquireSlot(24u);
		CHECK(s2 == 1);
		ring.AbortAcquire(s2, DropReason::AllocFailed);
		CHECK(ring.GetSlotState(1u) == SlotState::Free);
		CHECK(ring.Drops().allocFailed == 1u);

		// Resize drops Recorded slot 0, leaves Free slot 1 alone
		CHECK(ring.OnResizeOrContextChange() == 1u);
		CHECK(ring.Drops().resizeOrContextChange == 1u);
		CHECK(ring.ResizeEvents() == 1u);
		CHECK(ring.Generation() == 2u);
		CHECK(ring.InFlightCount() == 0u);

		// Enqueue one slot and shut down while still in flight
		CHECK(ring.TryAcquireSlot(28u) == 0);
		CHECK(ring.OnShutdown() == 1u);
		CHECK(!ring.IsActive());
		CHECK(ring.Drops().incompleteOnTeardown == 1u);
	}

	// 5. JSONL record & summary contain required traceability fields
	{
		using namespace VisualCapturePolicy;
		RingController ring{};
		Config cfg{};
		cfg.enabled = true;
		cfg.outputDir = "/tmp/cap";
		ring.Arm(cfg);

		CaptureMetadata m{};
		m.realFrameSeq = 12u;
		m.evalSeq = 25u;
		m.frameKind = FrameKind::GenPostHud;
		m.frameIndex = 2u;
		m.effectiveCount = 2u;
		m.multiplier = 3u;
		m.phase = 2u;
		m.hudStage = HudStage::NativeCombined;
		m.profile = "rdna2_hybrid7";
		m.executedW32Mask = 0x1C238u;
		m.officialHybrid7Executed = true;
		m.buildId = "a49395349936";
		m.cmdListType = "COMPUTE";
		m.colorspace = "hdr_scrgb_fp16";
		m.width = 2560u;
		m.height = 1440u;
		m.dxgiFormat = 10u;
		m.bytesPerPixel = 8u;
		m.scene = "hud_motion";
		m.rawFile = "rf00012_ev000025_gen_post_hud_i2_p2.raw";
		m.exposureAvailable = false;

		const std::string line = ring.FormatRecordJsonLine(m);
		CHECK(line.find("\"real_frame_seq\":12") != std::string::npos);
		CHECK(line.find("\"phase\":2") != std::string::npos);
		CHECK(line.find("\"multiplier\":3") != std::string::npos);
		CHECK(line.find("\"hud_stage\":\"native_combined\"") != std::string::npos);
		CHECK(line.find("\"executed_w32_mask\":\"0x0001C238\"") != std::string::npos);
		CHECK(line.find("\"official_hybrid7_executed\":true") != std::string::npos);
		CHECK(line.find("\"colorspace\":\"hdr_scrgb_fp16\"") != std::string::npos);
		CHECK(line.find("\"exposure_available\":false") != std::string::npos);
		CHECK(line.find("\"pair_invalid_reasons\":\"none\"") != std::string::npos);
		CHECK(line.find("\"drops\":") != std::string::npos);
		CHECK(line.back() == '\n');

		const std::string sum = ring.FormatSummaryJson();
		CHECK(sum.find("tier1_native_gap") != std::string::npos);
		CHECK(sum.find("\"drops\":") != std::string::npos);
	}

	std::printf("visual_capture_test: %d checks, %d failed\n", gChecks, gFailed);
	return gFailed == 0 ? 0 : 1;
}
