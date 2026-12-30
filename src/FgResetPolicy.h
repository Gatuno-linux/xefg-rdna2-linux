#pragma once
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Pure diagnostic policy for fg_reset reason bitmask formatting and consecutive-frame coalescing (v17r62).

#include <cstdint>
#include <string>

namespace FgResetPolicy
{
	inline constexpr uint32_t kGameReset       = 1u << 0;
	inline constexpr uint32_t kLongPause       = 1u << 1;
	inline constexpr uint32_t kSubrect         = 1u << 2;
	inline constexpr uint32_t kCameraCut       = 1u << 3;
	inline constexpr uint32_t kGhostBuster     = 1u << 4;
	inline constexpr uint32_t kUiCooldown      = 1u << 5;
	inline constexpr uint32_t kHudlessMismatch = 1u << 6;

	inline std::string FormatReasons(uint32_t mask)
	{
		std::string out;
		const auto append = [&](uint32_t bit, const char* name) {
			if ((mask & bit) != 0u)
			{
				if (!out.empty())
					out.push_back(',');
				out.append(name);
			}
		};
		append(kGameReset, "game_reset");
		append(kLongPause, "long_pause");
		append(kSubrect, "subrect");
		append(kCameraCut, "camera_cut");
		append(kGhostBuster, "ghostbuster");
		append(kUiCooldown, "ui_cooldown");
		append(kHudlessMismatch, "hudless_mismatch");
		return out;
	}

	inline constexpr uint32_t kGameResetStormThreshold = 30u;

	// Detects games that hold DLSSG.Reset=1 continuously (> kGameResetStormThreshold real frames).
	// Once latched for the current storm, ignores DLSSG.Reset while letting internal safety detectors
	// (camera_cut, ghostbuster, long_pause, subrect, ui_cooldown, hudless_mismatch) continue running.
	struct GameResetStormResult
	{
		bool effectiveGameReset = false;
		bool stormActive = false;
		bool justEnteredStorm = false;
		uint32_t consecutiveFrames = 0u;
	};

	struct GameResetStormDetector
	{
		uint32_t consecutiveResetFrames = 0u;
		bool stormActive = false;
		bool stormLogged = false;

		GameResetStormResult Observe(bool rawGameReset, bool userIgnoreGameReset) noexcept
		{
			GameResetStormResult r{};
			if (userIgnoreGameReset || !rawGameReset)
			{
				consecutiveResetFrames = 0u;
				stormActive = false;
				return r;
			}
			if (consecutiveResetFrames < 0xFFFFFFFFu)
				++consecutiveResetFrames;
			r.consecutiveFrames = consecutiveResetFrames;
			if (consecutiveResetFrames > kGameResetStormThreshold)
			{
				r.effectiveGameReset = false;
				r.stormActive = true;
				stormActive = true;
				if (!stormLogged)
				{
					stormLogged = true;
					r.justEnteredStorm = true;
				}
				return r;
			}
			r.effectiveGameReset = true;
			return r;
		}

		void Reset() noexcept
		{
			consecutiveResetFrames = 0u;
			stormActive = false;
			stormLogged = false;
		}
	};

	// Coalesces consecutive reset frames with the exact same reason set into one log line,
	// emitting a new log line only when starting a new reset streak or when the active reason set changes.
	// v17r64: Also logs non-zero reasonMask even when pairValid stayed true (continuous non-dropping resets).
	struct Tracker
	{
		bool inResetStreak = false;
		uint32_t lastReasonMask = 0u;

		void Reset() noexcept
		{
			inResetStreak = false;
			lastReasonMask = 0u;
		}

		bool Observe(bool pairValid, uint32_t reasonMask) noexcept
		{
			if (reasonMask == 0u)
			{
				if (pairValid)
				{
					inResetStreak = false;
					lastReasonMask = 0u;
				}
				return false;
			}
			if (!inResetStreak || reasonMask != lastReasonMask)
			{
				inResetStreak = true;
				lastReasonMask = reasonMask;
				return true;
			}
			return false;
		}
	};
} // namespace FgResetPolicy

// Pure diagnostic policy discriminating every reason why FrameGenerator::Context::pairValid is false
// without altering any reset decision or forcing invalid pairs.
namespace PairInvalidPolicy
{
	inline constexpr uint32_t kNotCaptured       = 1u << 0;
	inline constexpr uint32_t kNoPrevious        = 1u << 1;
	inline constexpr uint32_t kGameReset         = 1u << 2;
	inline constexpr uint32_t kLongPause         = 1u << 3;
	inline constexpr uint32_t kSubrect           = 1u << 4;
	inline constexpr uint32_t kCameraCut         = 1u << 5;
	inline constexpr uint32_t kGhostBuster       = 1u << 6;
	inline constexpr uint32_t kUiCooldown        = 1u << 7;
	inline constexpr uint32_t kHudlessMismatch   = 1u << 8;
	inline constexpr uint32_t kInterpDisabled    = 1u << 9;
	inline constexpr uint32_t kContextRefresh    = 1u << 10;
	inline constexpr uint32_t kVramClampedReclaim = 1u << 11;
	inline constexpr uint32_t kExecFailure       = 1u << 12;

	inline constexpr uint32_t kReasonBitCount = 13u;

	inline constexpr const char* ReasonName(uint32_t bitIndex) noexcept
	{
		switch (bitIndex)
		{
		case 0u:  return "not_captured";
		case 1u:  return "no_previous";
		case 2u:  return "game_reset";
		case 3u:  return "long_pause";
		case 4u:  return "subrect";
		case 5u:  return "camera_cut";
		case 6u:  return "ghostbuster";
		case 7u:  return "ui_cooldown";
		case 8u:  return "hudless_mismatch";
		case 9u:  return "interp_disabled";
		case 10u: return "context_refresh";
		case 11u: return "vram_clamped_reclaim";
		case 12u: return "exec_failure";
		default:  return "unknown";
		}
	}

	inline constexpr uint32_t ComputeMask(bool captured, bool prevValid, uint32_t resetMask,
		bool inUiCooldown, bool hudlessMismatch) noexcept
	{
		uint32_t mask = 0u;
		if (!captured)
			mask |= kNotCaptured;
		if (!prevValid)
			mask |= kNoPrevious;
		if ((resetMask & FgResetPolicy::kGameReset) != 0u)
			mask |= kGameReset;
		if ((resetMask & FgResetPolicy::kLongPause) != 0u)
			mask |= kLongPause;
		if ((resetMask & FgResetPolicy::kSubrect) != 0u)
			mask |= kSubrect;
		if ((resetMask & FgResetPolicy::kCameraCut) != 0u)
			mask |= kCameraCut;
		if ((resetMask & FgResetPolicy::kGhostBuster) != 0u)
			mask |= kGhostBuster;
		if (inUiCooldown || (resetMask & FgResetPolicy::kUiCooldown) != 0u)
			mask |= kUiCooldown;
		if (hudlessMismatch || (resetMask & FgResetPolicy::kHudlessMismatch) != 0u)
			mask |= kHudlessMismatch;
		return mask;
	}

	inline std::string FormatReasons(uint32_t mask)
	{
		if (mask == 0u)
			return "none";
		std::string out;
		for (uint32_t i = 0u; i < kReasonBitCount; ++i)
		{
			if ((mask & (1u << i)) != 0u)
			{
				if (!out.empty())
					out.push_back(',');
				out.append(ReasonName(i));
			}
		}
		return out.empty() ? std::string("unknown") : out;
	}
} // namespace PairInvalidPolicy
