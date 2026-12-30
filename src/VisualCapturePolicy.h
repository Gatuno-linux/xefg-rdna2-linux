#pragma once
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Pure cross-platform policy and non-blocking bounded ring state machine for opt-in visual capture
// (Round 10 Step A.2). Zero Win32/D3D12 dependencies so Linux CI unit tests exercise the exact logic
// under ASan/UBSan.

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <string>
#include <string_view>

namespace VisualCapturePolicy
{
	inline constexpr uint32_t kDefaultMaxFrames = 16u;
	inline constexpr uint32_t kMaxAllowedFrames = 64u;
	inline constexpr uint32_t kDefaultSlots = 4u;
	inline constexpr uint32_t kMinSlots = 2u;
	inline constexpr uint32_t kMaxSlots = 12u;

	enum class FrameKind : uint8_t
	{
		RealPostHud = 0,
		RealPreHud = 1,
		GenPreHud = 2,
		GenPostHud = 3,
		SkipCopy = 4,
		InputDepth = 5,
		InputMvecs = 6,
	};

	inline constexpr const char* FrameKindName(FrameKind k) noexcept
	{
		switch (k)
		{
		case FrameKind::RealPostHud: return "real_post_hud";
		case FrameKind::RealPreHud:  return "real_pre_hud";
		case FrameKind::GenPreHud:   return "gen_pre_hud";
		case FrameKind::GenPostHud:  return "gen_post_hud";
		case FrameKind::SkipCopy:    return "skip_copy";
		case FrameKind::InputDepth:  return "input_depth";
		case FrameKind::InputMvecs:  return "input_mvecs";
		default:                     return "unknown";
		}
	}

	enum class HudStage : uint8_t
	{
		PreHud = 0,
		PostHud = 1,
		NativeCombined = 2,
		NotApplicable = 3,
	};

	inline constexpr const char* HudStageName(HudStage s) noexcept
	{
		switch (s)
		{
		case HudStage::PreHud:         return "pre_hud";
		case HudStage::PostHud:        return "post_hud";
		case HudStage::NativeCombined: return "native_combined";
		case HudStage::NotApplicable:  return "not_applicable";
		default:                       return "unknown";
		}
	}

	enum class DropReason : uint8_t
	{
		RingBusy = 0,
		BudgetReached = 1,
		UnsupportedFormat = 2,
		AllocFailed = 3,
		ResizeOrContextChange = 4,
		Shutdown = 5,
		IncompleteOnTeardown = 6,
	};

	enum class SlotState : uint8_t
	{
		Free = 0,
		Recorded = 1,
		ReadyToWrite = 2,
		Writing = 3,
	};

	struct Config
	{
		bool enabled = false;
		uint32_t maxFrames = kDefaultMaxFrames;
		uint32_t slotCount = kDefaultSlots;
		uint32_t skipRealFrames = 0u;
		bool captureInputs = true;
		std::string outputDir;
		std::string scene = "unnamed";
		uint32_t pairGap = 0u; // Real frames to omit between two-frame capture bursts.
	};

	struct DropCounters
	{
		uint64_t ringBusy = 0u;
		uint64_t budgetReached = 0u;
		uint64_t unsupportedFormat = 0u;
		uint64_t allocFailed = 0u;
		uint64_t resizeOrContextChange = 0u;
		uint64_t shutdown = 0u;
		uint64_t incompleteOnTeardown = 0u;

		uint64_t Total() const noexcept
		{
			return ringBusy + budgetReached + unsupportedFormat + allocFailed +
				resizeOrContextChange + shutdown + incompleteOnTeardown;
		}
	};

	struct CaptureMetadata
	{
		uint64_t realFrameSeq = 0u;
		uint64_t evalSeq = 0u;
		FrameKind frameKind = FrameKind::RealPostHud;
		uint32_t frameIndex = 0u;
		uint32_t effectiveCount = 1u;
		uint32_t multiplier = 2u;
		uint32_t phase = 0u;
		float interpolationTime = 0.0f;
		HudStage hudStage = HudStage::NotApplicable;
		int32_t hudTier = 0;
		uint32_t uiMode = 0u;
		bool pairValid = false;
		bool resetFlag = false;
		uint32_t resetMask = 0u;
		std::string resetReasons = "none";
		uint32_t pairInvalidMask = 0u;
		std::string pairInvalidReasons = "none";
		std::string profile = "unknown";
		uint32_t executedW32Mask = 0u;
		bool officialHybrid7Executed = false;
		std::string buildId = "unknown";
		std::string cmdListType = "unknown";
		uint64_t cmdListPtr = 0u;
		uint64_t resourcePtr = 0u;
		uint64_t signalRecordingId = 0u;
		uint64_t monotonicNs = 0u;
		double elapsedMs = 0.0;
		uint32_t width = 0u;
		uint32_t height = 0u;
		uint32_t dxgiFormat = 0u;
		uint32_t rowPitch = 0u;
		uint32_t bytesPerPixel = 0u;
		std::string colorspace = "unknown";
		std::string scene = "unnamed";
		std::array<float, 3> cameraPos{};
		std::array<float, 3> cameraFwd{};
		float cameraFov = 0.0f;
		std::array<float, 2> jitter{};
		std::array<float, 2> mvScale{ 1.0f, 1.0f };
		std::array<float, 16> viewMatrix{};
		std::array<float, 16> projMatrix{};
		bool exposureAvailable = false;
		std::string rawFile;
	};

	inline uint32_t ClampMaxFrames(uint32_t n) noexcept
	{
		return std::clamp(n == 0u ? kDefaultMaxFrames : n, 1u, kMaxAllowedFrames);
	}

	inline uint32_t ClampSlots(uint32_t n) noexcept
	{
		return std::clamp(n == 0u ? kDefaultSlots : n, kMinSlots, kMaxSlots);
	}

	// DXGI_FORMAT numeric values (kept pure here to avoid Win32 header dependency).
	inline uint32_t BytesPerPixel(uint32_t dxgiFormat) noexcept
	{
		switch (dxgiFormat)
		{
		case 2:  // R32G32B32A32_FLOAT
			return 16u;
		case 10: // R16G16B16A16_FLOAT
		case 11: // R16G16B16A16_UNORM
		case 16: // R32G32_FLOAT
			return 8u;
		case 24: // R10G10B10A2_UNORM
		case 28: // R8G8B8A8_UNORM
		case 29: // R8G8B8A8_UNORM_SRGB
		case 34: // R16G16_FLOAT
		case 41: // R32_FLOAT
		case 40: // D32_FLOAT
		case 39: // R32_TYPELESS
		case 45: // D24_UNORM_S8_UINT
		case 87: // B8G8R8A8_UNORM
		case 91: // B8G8R8A8_UNORM_SRGB
			return 4u;
		case 54: // R16_FLOAT
		case 55: // D16_UNORM
		case 53: // R16_TYPELESS
			return 2u;
		case 61: // R8_UNORM
		case 62: // R8_UINT
			return 1u;
		default:
			return 0u;
		}
	}

	inline const char* ClassifyColorspace(uint32_t dxgiFormat) noexcept
	{
		switch (dxgiFormat)
		{
		case 28: // R8G8B8A8_UNORM
		case 87: // B8G8R8A8_UNORM
			return "sdr_unorm";
		case 29: // R8G8B8A8_UNORM_SRGB
		case 91: // B8G8R8A8_UNORM_SRGB
			return "sdr_srgb";
		case 24: // R10G10B10A2_UNORM
			return "hdr10_pq";
		case 10: // R16G16B16A16_FLOAT
			return "hdr_scrgb_fp16";
		case 41: // R32_FLOAT
		case 40: // D32_FLOAT
		case 54: // R16_FLOAT
		case 55: // D16_UNORM
			return "linear_depth";
		case 34: // R16G16_FLOAT
		case 16: // R32G32_FLOAT
			return "linear_mvecs";
		default:
			return "unknown";
		}
	}

	inline std::string EscapeJsonString(std::string_view sv)
	{
		std::string out;
		out.reserve(sv.size() + 4u);
		for (char c : sv)
		{
			switch (c)
			{
			case '\\': out += "\\\\"; break;
			case '"':  out += "\\\""; break;
			case '\n': out += "\\n"; break;
			case '\r': out += "\\r"; break;
			case '\t': out += "\\t"; break;
			default:
				if (static_cast<unsigned char>(c) >= 0x20u)
					out.push_back(c);
				break;
			}
		}
		return out;
	}

	inline std::string FormatFloatArray(const float* vals, size_t n)
	{
		std::string out;
		out.push_back('[');
		char buf[32]{};
		for (size_t i = 0; i < n; ++i)
		{
			if (i > 0u)
				out.push_back(',');
			std::snprintf(buf, sizeof(buf), "%.6g", static_cast<double>(vals[i]));
			out.append(buf);
		}
		out.push_back(']');
		return out;
	}

	// Non-blocking bounded ring state machine (zero allocations on the hot path after Arm).
	class RingController
	{
	public:
		void Arm(const Config& cfg) noexcept
		{
			active_ = cfg.enabled && !cfg.outputDir.empty();
			budgetDone_ = false;
			maxFrames_ = ClampMaxFrames(cfg.maxFrames);
			slotCount_ = ClampSlots(cfg.slotCount);
			skipRealFrames_ = cfg.skipRealFrames;
			pairGap_ = std::min(cfg.pairGap, 240u);
			realFramesSeen_ = 0u;
			realFramesCaptured_ = 0u;
			recordsEnqueued_ = 0u;
			recordsWritten_ = 0u;
			skipEventsLogged_ = 0u;
			resizeEvents_ = 0u;
			failureEvents_ = 0u;
			drops_ = {};
			states_.fill(SlotState::Free);
			slotGen_.fill(0u);
			generation_ = 1u;
		}

		bool IsActive() const noexcept { return active_; }
		bool IsBudgetDone() const noexcept { return budgetDone_; }
		uint32_t SlotCount() const noexcept { return slotCount_; }
		uint32_t MaxFrames() const noexcept { return maxFrames_; }
		uint64_t Generation() const noexcept { return generation_; }
		uint64_t RealFramesCaptured() const noexcept { return realFramesCaptured_; }
		uint64_t RecordsEnqueued() const noexcept { return recordsEnqueued_; }
		uint64_t RecordsWritten() const noexcept { return recordsWritten_; }
		uint64_t SkipEventsLogged() const noexcept { return skipEventsLogged_; }
		uint64_t ResizeEvents() const noexcept { return resizeEvents_; }
		uint64_t FailureEvents() const noexcept { return failureEvents_; }
		const DropCounters& Drops() const noexcept { return drops_; }

		void RecordDrop(DropReason reason) noexcept
		{
			switch (reason)
			{
			case DropReason::RingBusy:              ++drops_.ringBusy; break;
			case DropReason::BudgetReached:         ++drops_.budgetReached; break;
			case DropReason::UnsupportedFormat:     ++drops_.unsupportedFormat; break;
			case DropReason::AllocFailed:           ++drops_.allocFailed; break;
			case DropReason::ResizeOrContextChange: ++drops_.resizeOrContextChange; break;
			case DropReason::Shutdown:              ++drops_.shutdown; break;
			case DropReason::IncompleteOnTeardown:  ++drops_.incompleteOnTeardown; break;
			}
		}

		// Optional gaps keep adjacent real frames together. Never wait for readback.
		bool BeginRealFrameWindow() noexcept
		{
			if (!active_ || budgetDone_)
				return false;
			const uint64_t idx = realFramesSeen_++;
			if (idx < skipRealFrames_)
				return false;
			if (realFramesCaptured_ >= maxFrames_)
			{
				budgetDone_ = true;
				RecordDrop(DropReason::BudgetReached);
				return false;
			}
			if (pairGap_ && (idx - skipRealFrames_) % (2u + pairGap_) >= 2u)
				return false;
			++realFramesCaptured_;
			return true;
		}

		void NoteSkipEvent() noexcept { ++skipEventsLogged_; }

		// Attempts to acquire a Free slot without blocking. Returns -1 and records a drop if unavailable.
		int32_t TryAcquireSlot(uint32_t dxgiFormat) noexcept
		{
			if (!active_)
			{
				RecordDrop(DropReason::Shutdown);
				return -1;
			}
			if (BytesPerPixel(dxgiFormat) == 0u)
			{
				RecordDrop(DropReason::UnsupportedFormat);
				return -1;
			}
			for (uint32_t i = 0u; i < slotCount_; ++i)
			{
				if (states_[i] == SlotState::Free)
				{
					states_[i] = SlotState::Recorded;
					slotGen_[i] = generation_;
					++recordsEnqueued_;
					return static_cast<int32_t>(i);
				}
			}
			RecordDrop(DropReason::RingBusy);
			return -1;
		}

		void AbortAcquire(int32_t slot, DropReason reason) noexcept
		{
			if (slot >= 0 && static_cast<uint32_t>(slot) < slotCount_ && states_[slot] == SlotState::Recorded)
			{
				states_[slot] = SlotState::Free;
				if (recordsEnqueued_ > 0u)
					--recordsEnqueued_;
			}
			RecordDrop(reason);
		}

		SlotState GetSlotState(uint32_t slot) const noexcept
		{
			return slot < slotCount_ ? states_[slot] : SlotState::Free;
		}

		// Promotes any Recorded slot whose GPU signal reports complete to ReadyToWrite.
		template <typename CompleteFn>
		uint32_t PollReady(CompleteFn&& isComplete) noexcept
		{
			uint32_t promoted = 0u;
			for (uint32_t i = 0u; i < slotCount_; ++i)
			{
				if (states_[i] == SlotState::Recorded && isComplete(i))
				{
					states_[i] = SlotState::ReadyToWrite;
					++promoted;
				}
			}
			return promoted;
		}

		int32_t TakeNextReady() noexcept
		{
			for (uint32_t i = 0u; i < slotCount_; ++i)
			{
				if (states_[i] == SlotState::ReadyToWrite)
				{
					states_[i] = SlotState::Writing;
					return static_cast<int32_t>(i);
				}
			}
			return -1;
		}

		void ReleaseSlot(uint32_t slot, bool wroteOk) noexcept
		{
			if (slot >= slotCount_)
				return;
			if (wroteOk)
				++recordsWritten_;
			else
				++failureEvents_;
			states_[slot] = SlotState::Free;
		}

		// Invalidates all Recorded/ReadyToWrite slots on resize or context recreation (leaves Writing intact for worker).
		uint32_t OnResizeOrContextChange() noexcept
		{
			++resizeEvents_;
			++generation_;
			uint32_t dropped = 0u;
			for (uint32_t i = 0u; i < slotCount_; ++i)
			{
				if (states_[i] == SlotState::Recorded || states_[i] == SlotState::ReadyToWrite)
				{
					states_[i] = SlotState::Free;
					RecordDrop(DropReason::ResizeOrContextChange);
					++dropped;
				}
			}
			return dropped;
		}

		void OnFailure(DropReason reason = DropReason::AllocFailed) noexcept
		{
			++failureEvents_;
			RecordDrop(reason);
		}

		uint32_t OnShutdown() noexcept
		{
			active_ = false;
			uint32_t incomplete = 0u;
			for (uint32_t i = 0u; i < slotCount_; ++i)
			{
				if (states_[i] != SlotState::Free)
				{
					states_[i] = SlotState::Free;
					RecordDrop(DropReason::IncompleteOnTeardown);
					++incomplete;
				}
			}
			return incomplete;
		}

		uint32_t InFlightCount() const noexcept
		{
			uint32_t n = 0u;
			for (uint32_t i = 0u; i < slotCount_; ++i)
			{
				if (states_[i] != SlotState::Free)
					++n;
			}
			return n;
		}

		std::string FormatRecordJsonLine(const CaptureMetadata& m) const
		{
			char head[1536]{};
			const int written = std::snprintf(head, sizeof(head),
				"{\"real_frame_seq\":%llu,\"eval_seq\":%llu,\"frame_kind\":\"%s\","
				"\"frame_index\":%u,\"effective_count\":%u,\"multiplier\":%u,\"phase\":%u,"
				"\"interpolation_time\":%.6g,\"hud_stage\":\"%s\",\"hud_tier\":%d,\"ui_mode\":%u,"
				"\"pair_valid\":%s,\"reset_flag\":%s,\"reset_mask\":%u,\"reset_reasons\":\"%s\","
				"\"pair_invalid_mask\":%u,\"pair_invalid_reasons\":\"%s\","
				"\"profile\":\"%s\",\"executed_w32_mask\":\"0x%08X\",\"official_hybrid7_executed\":%s,"
				"\"build_id\":\"%s\",\"cmd_list_type\":\"%s\",\"cmd_list_ptr\":\"0x%llX\","
				"\"resource_ptr\":\"0x%llX\",\"signal_recording_id\":%llu,"
				"\"monotonic_ns\":%llu,\"elapsed_ms\":%.3f,"
				"\"width\":%u,\"height\":%u,\"dxgi_format\":%u,\"row_pitch\":%u,\"bytes_per_pixel\":%u,"
				"\"colorspace\":\"%s\",\"scene\":\"%s\",",
				static_cast<unsigned long long>(m.realFrameSeq),
				static_cast<unsigned long long>(m.evalSeq),
				FrameKindName(m.frameKind),
				m.frameIndex, m.effectiveCount, m.multiplier, m.phase,
				static_cast<double>(m.interpolationTime),
				HudStageName(m.hudStage), m.hudTier, m.uiMode,
				m.pairValid ? "true" : "false",
				m.resetFlag ? "true" : "false",
				m.resetMask, EscapeJsonString(m.resetReasons).c_str(),
				m.pairInvalidMask, EscapeJsonString(m.pairInvalidReasons).c_str(),
				EscapeJsonString(m.profile).c_str(),
				m.executedW32Mask,
				m.officialHybrid7Executed ? "true" : "false",
				EscapeJsonString(m.buildId).c_str(),
				EscapeJsonString(m.cmdListType).c_str(),
				static_cast<unsigned long long>(m.cmdListPtr),
				static_cast<unsigned long long>(m.resourcePtr),
				static_cast<unsigned long long>(m.signalRecordingId),
				static_cast<unsigned long long>(m.monotonicNs),
				m.elapsedMs,
				m.width, m.height, m.dxgiFormat, m.rowPitch, m.bytesPerPixel,
				EscapeJsonString(m.colorspace).c_str(),
				EscapeJsonString(m.scene).c_str());

			std::string out;
			if (written > 0 && static_cast<size_t>(written) < sizeof(head))
				out.assign(head, static_cast<size_t>(written));
			else if (written > 0)
			{
				out.resize(static_cast<size_t>(written));
				std::snprintf(out.data(), out.size() + 1u,
					"{\"real_frame_seq\":%llu,\"eval_seq\":%llu,\"frame_kind\":\"%s\","
					"\"frame_index\":%u,\"effective_count\":%u,\"multiplier\":%u,\"phase\":%u,"
					"\"interpolation_time\":%.6g,\"hud_stage\":\"%s\",\"hud_tier\":%d,\"ui_mode\":%u,"
					"\"pair_valid\":%s,\"reset_flag\":%s,\"reset_mask\":%u,\"reset_reasons\":\"%s\","
					"\"pair_invalid_mask\":%u,\"pair_invalid_reasons\":\"%s\","
					"\"profile\":\"%s\",\"executed_w32_mask\":\"0x%08X\",\"official_hybrid7_executed\":%s,"
					"\"build_id\":\"%s\",\"cmd_list_type\":\"%s\",\"cmd_list_ptr\":\"0x%llX\","
					"\"resource_ptr\":\"0x%llX\",\"signal_recording_id\":%llu,"
					"\"monotonic_ns\":%llu,\"elapsed_ms\":%.3f,"
					"\"width\":%u,\"height\":%u,\"dxgi_format\":%u,\"row_pitch\":%u,\"bytes_per_pixel\":%u,"
					"\"colorspace\":\"%s\",\"scene\":\"%s\",",
					static_cast<unsigned long long>(m.realFrameSeq),
					static_cast<unsigned long long>(m.evalSeq),
					FrameKindName(m.frameKind),
					m.frameIndex, m.effectiveCount, m.multiplier, m.phase,
					static_cast<double>(m.interpolationTime),
					HudStageName(m.hudStage), m.hudTier, m.uiMode,
					m.pairValid ? "true" : "false",
					m.resetFlag ? "true" : "false",
					m.resetMask, EscapeJsonString(m.resetReasons).c_str(),
					m.pairInvalidMask, EscapeJsonString(m.pairInvalidReasons).c_str(),
					EscapeJsonString(m.profile).c_str(),
					m.executedW32Mask,
					m.officialHybrid7Executed ? "true" : "false",
					EscapeJsonString(m.buildId).c_str(),
					EscapeJsonString(m.cmdListType).c_str(),
					static_cast<unsigned long long>(m.cmdListPtr),
					static_cast<unsigned long long>(m.resourcePtr),
					static_cast<unsigned long long>(m.signalRecordingId),
					static_cast<unsigned long long>(m.monotonicNs),
					m.elapsedMs,
					m.width, m.height, m.dxgiFormat, m.rowPitch, m.bytesPerPixel,
					EscapeJsonString(m.colorspace).c_str(),
					EscapeJsonString(m.scene).c_str());
			}
			out += "\"camera_pos\":" + FormatFloatArray(m.cameraPos.data(), 3u);
			out += ",\"camera_fwd\":" + FormatFloatArray(m.cameraFwd.data(), 3u);
			char fovBuf[48]{};
			std::snprintf(fovBuf, sizeof(fovBuf), ",\"camera_fov\":%.6g", static_cast<double>(m.cameraFov));
			out += fovBuf;
			out += ",\"jitter\":" + FormatFloatArray(m.jitter.data(), 2u);
			out += ",\"mv_scale\":" + FormatFloatArray(m.mvScale.data(), 2u);
			out += ",\"view_matrix\":" + FormatFloatArray(m.viewMatrix.data(), 16u);
			out += ",\"proj_matrix\":" + FormatFloatArray(m.projMatrix.data(), 16u);
			out += ",\"exposure_available\":";
			out += (m.exposureAvailable ? "true" : "false");
			out += ",\"raw_file\":\"" + EscapeJsonString(m.rawFile) + "\"";
			out += ",\"drops\":" + FormatDropsJson();
			out += "}\n";
			return out;
		}

		std::string FormatDropsJson() const
		{
			char buf[256]{};
			std::snprintf(buf, sizeof(buf),
				"{\"ring_busy\":%llu,\"budget_reached\":%llu,\"unsupported_format\":%llu,"
				"\"alloc_failed\":%llu,\"resize_or_context\":%llu,\"shutdown\":%llu,"
				"\"incomplete_on_teardown\":%llu,\"total\":%llu}",
				static_cast<unsigned long long>(drops_.ringBusy),
				static_cast<unsigned long long>(drops_.budgetReached),
				static_cast<unsigned long long>(drops_.unsupportedFormat),
				static_cast<unsigned long long>(drops_.allocFailed),
				static_cast<unsigned long long>(drops_.resizeOrContextChange),
				static_cast<unsigned long long>(drops_.shutdown),
				static_cast<unsigned long long>(drops_.incompleteOnTeardown),
				static_cast<unsigned long long>(drops_.Total()));
			return buf;
		}

		std::string FormatSummaryJson() const
		{
			char buf[1024]{};
			std::snprintf(buf, sizeof(buf),
				"{\"active\":%s,\"budget_done\":%s,\"max_frames\":%u,\"slot_count\":%u,"
				"\"real_frames_seen\":%llu,\"real_frames_captured\":%llu,"
				"\"records_enqueued\":%llu,\"records_written\":%llu,"
				"\"skip_events\":%llu,\"resize_events\":%llu,\"failure_events\":%llu,"
				"\"tier1_native_gap\":\"libxess_fg composes HUD inside XeFG::Execute; no separate generated pre-HUD texture exists in Tier 1 Native\","
				"\"drops\":%s}\n",
				active_ ? "true" : "false",
				budgetDone_ ? "true" : "false",
				maxFrames_, slotCount_,
				static_cast<unsigned long long>(realFramesSeen_),
				static_cast<unsigned long long>(realFramesCaptured_),
				static_cast<unsigned long long>(recordsEnqueued_),
				static_cast<unsigned long long>(recordsWritten_),
				static_cast<unsigned long long>(skipEventsLogged_),
				static_cast<unsigned long long>(resizeEvents_),
				static_cast<unsigned long long>(failureEvents_),
				FormatDropsJson().c_str());
			return buf;
		}

	private:
		bool active_ = false;
		bool budgetDone_ = false;
		uint32_t maxFrames_ = kDefaultMaxFrames;
		uint32_t slotCount_ = kDefaultSlots;
		uint32_t skipRealFrames_ = 0u;
		uint32_t pairGap_ = 0u;
		uint64_t realFramesSeen_ = 0u;
		uint64_t realFramesCaptured_ = 0u;
		uint64_t recordsEnqueued_ = 0u;
		uint64_t recordsWritten_ = 0u;
		uint64_t skipEventsLogged_ = 0u;
		uint64_t resizeEvents_ = 0u;
		uint64_t failureEvents_ = 0u;
		uint64_t generation_ = 0u;
		DropCounters drops_{};
		std::array<SlotState, kMaxSlots> states_{};
		std::array<uint64_t, kMaxSlots> slotGen_{};
	};
} // namespace VisualCapturePolicy
