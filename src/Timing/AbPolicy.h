#pragma once
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Pure cross-platform in-game A/B configuration parser, ABBA pair-boundary state machine,
// 16-real-frame timestamp ring indexing + WriteBufferImmediate stamp verification, and
// CSV output formatters (v17r56a). Zero Win32/D3D12 dependencies so Linux CI exercises it directly.

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace xefg_ab
{

// ---- Ring timestamp geometry (16 real frames x up to 5 executes/frame (6x) x 128 passes/execute) ----
// 16 * 5 * (2 + 2 * 128) = 20,640 timestamp queries (~165 KB readback buffer).
inline constexpr uint32_t kRingRealFrames = 16u;
inline constexpr uint32_t kMaxExecsPerRealFrame = 5u;
inline constexpr uint32_t kMaxPassesPerExec = 128u;
inline constexpr uint32_t kQueriesPerExec = 2u + 2u * kMaxPassesPerExec; // [0,1]=exec, [2+2p, 3+2p]=pass p
inline constexpr uint32_t kQueriesPerRealFrame = kMaxExecsPerRealFrame * kQueriesPerExec;
inline constexpr uint32_t kTotalRingQueries = kRingRealFrames * kQueriesPerRealFrame;
inline constexpr uint32_t kTotalRingStamps = kRingRealFrames * kMaxExecsPerRealFrame;

// ---- Completed sample identity (pure, no D3D12 dependency) ----
// A sample belongs to the real-frame pair that emitted it, the A/B set that was latched for
// that pair, and the round that was open when the pair was emitted. The round/epoch identity
// is what keeps an asynchronously harvested sample from drifting into a later round after a
// schedule wrap or a context recreation.
struct CompletedPassSample
{
	const char* name{ nullptr };
	uint32_t frameIndex{ 1u }; // 1-based generated frame index (execIdx + 1)
	double ms{ 0.0 };
};

struct CompletedFrameSample
{
	static constexpr uint32_t kMaxCompletedPasses = kMaxExecsPerRealFrame * kMaxPassesPerExec;

	uint64_t realFrameId{ 0u };
	uint32_t roundIndex{ 0u }; // A/B round that emitted this pair
	uint32_t epoch{ 0u };      // A/B ledger epoch (context generation)
	uint32_t setId{ 0u };
	uint32_t frameCount{ 1u };
	bool counting{ false };
	bool complete{ false };    // every expected Execute/time span was verified
	uint32_t discardedExecs{ 0u };
	double realFrameMs{ 0.0 };
	uint32_t genFrameCount{ 0u };
	std::array<double, kMaxExecsPerRealFrame> genFrameMs{};
	uint32_t passCount{ 0u };
	uint32_t passOverflow{ 0u };
	std::array<CompletedPassSample, kMaxCompletedPasses> passes{};
};

inline constexpr uint32_t SlotIndex(uint64_t realFrameId, uint32_t execIdx, int32_t passIdx, bool isEnd,
                                    uint32_t maxPasses = kMaxPassesPerExec) noexcept
{
	const uint32_t ringSlot = static_cast<uint32_t>(realFrameId % kRingRealFrames);
	const uint32_t queriesPerExec = 2u + 2u * maxPasses;
	const uint32_t queriesPerFrame = kMaxExecsPerRealFrame * queriesPerExec;
	const uint32_t base = ringSlot * queriesPerFrame + execIdx * queriesPerExec;
	if (passIdx < 0)
		return base + (isEnd ? 1u : 0u);
	return base + 2u + static_cast<uint32_t>(passIdx) * 2u + (isEnd ? 1u : 0u);
}

inline constexpr uint32_t StampIndex(uint64_t realFrameId, uint32_t execIdx) noexcept
{
	const uint32_t ringSlot = static_cast<uint32_t>(realFrameId % kRingRealFrames);
	return ringSlot * kMaxExecsPerRealFrame + execIdx;
}

enum class StampCheckResult : uint8_t
{
	Empty = 0, // Slot was never written
	Ready = 1, // GPU completed and wrote the matching frame stamp (or ring distance elapsed in fallback)
	Stale = 2, // GPU has not yet written the expected stamp -> drop sample and increment stale counter
};

// Validates whether a ring readback slot is safe to consume:
// - With ID3D12GraphicsCommandList2::WriteBufferImmediate: checks exact 32-bit low stamp match against expectedRealFrameId.
// - Fallback (no CommandList2): requires currentRealFrameId >= expectedRealFrameId + kRingRealFrames.
inline constexpr StampCheckResult VerifyRingSlotStamp(
	uint32_t observedStamp,
	uint64_t expectedRealFrameId,
	bool hasWriteBufferImmediate,
	uint64_t currentRealFrameId) noexcept
{
	if (expectedRealFrameId == 0u)
		return StampCheckResult::Empty;
	if (hasWriteBufferImmediate)
	{
		const uint32_t expectedLow = static_cast<uint32_t>(expectedRealFrameId & 0xFFFFFFFFull);
		return (observedStamp == expectedLow) ? StampCheckResult::Ready : StampCheckResult::Stale;
	}
	return (currentRealFrameId >= expectedRealFrameId + kRingRealFrames)
		? StampCheckResult::Ready
		: StampCheckResult::Stale;
}

// ---- A/B configuration & route enum ----
enum class AbRoute : uint8_t
{
	Stock = 0,  // Stock XeFG D3D12 DXIL (no WMMA/dot4 override)
	Dot4 = 1,   // D3D12 DP4a / dot4 override
	Native = 2, // D3D12 native WMMA (amd_driver_ext)
	Bridge = 3, // D3D12->Vulkan bridge (restart-only, cannot hot-swap)
	Hybrid = 4, // Per-layer RDNA 2 hybrid (stock / w32 / w64 via bitmasks)
};

inline constexpr const char* AbRouteName(AbRoute r) noexcept
{
	switch (r)
	{
	case AbRoute::Stock:  return "stock";
	case AbRoute::Dot4:   return "dot4";
	case AbRoute::Native: return "native";
	case AbRoute::Bridge: return "bridge";
	case AbRoute::Hybrid: return "hybrid";
	default: return "unknown";
	}
}

// v17r58k: Per-layer variant selection for RDNA 2 hybrid route (and A/B route=hybrid).
enum class HybridLayerVariant : uint8_t
{
	Stock = 0,
	W32   = 1,
	W64   = 2,
};

// Exact 17 program names matching xefg_cuda::kLayers (1-based index 1..17, bit = 1u << (idx - 1)).
inline constexpr std::array<std::string_view, 17> kHybridLayerPrograms = {
	"aa016078", "198d6bf8", "dcd8becf", "efbe3788", "50f0c205", "a3c3caa1",
	"9481d452", "06e97933", "3ed03daf", "748b0baf", "cb391582", "fc1b8a04",
	"3459485",  "3452733",  "55e5d6b9", "34517926", "3453044",
};

// Snapshot optional PSO requirements once per recording. A/B always wins over
// the persistent hybrid mask, including when an A/B set explicitly uses stock.
struct ExtraPsoPlan {
    bool hotDot4;
    uint32_t wave64Mask;
    constexpr bool needsWave64(uint32_t layer) const noexcept {
        return layer && layer <= kHybridLayerPrograms.size() &&
               (wave64Mask & (1u << (layer - 1u))) != 0;
    }
};
inline constexpr ExtraPsoPlan PlanExtraPsos(bool ab, AbRoute route, uint32_t ab64,
                                            bool native, uint32_t persistent64) noexcept {
    return {ab && route == AbRoute::Dot4 && native,
            ab ? (route == AbRoute::Hybrid ? ab64 : 0u) : persistent64};
}

inline constexpr uint32_t FindHybridLayerIndex(std::string_view program) noexcept
{
	for (size_t i = 0; i < kHybridLayerPrograms.size(); ++i)
	{
		if (kHybridLayerPrograms[i] == program)
			return static_cast<uint32_t>(i + 1u);
	}
	return 0u;
}

// Pure per-layer variant resolver for HookDispatch (v17r58k).
inline constexpr HybridLayerVariant ResolveLayerVariant(
	AbRoute route,
	uint32_t layerIdx,
	uint32_t w32Mask,
	uint32_t w64Mask,
	bool hasW32Pso,
	bool hasW64Pso) noexcept
{
	if (route == AbRoute::Stock)
		return HybridLayerVariant::Stock;
	if (route == AbRoute::Dot4)
		return hasW32Pso ? HybridLayerVariant::W32 : HybridLayerVariant::Stock;
	if (route == AbRoute::Hybrid)
	{
		if (layerIdx < 1u || layerIdx > kHybridLayerPrograms.size())
			return HybridLayerVariant::Stock;
		const uint32_t bit = 1u << (layerIdx - 1u);
		if ((w64Mask & bit) != 0u && hasW64Pso)
			return HybridLayerVariant::W64;
		if ((w32Mask & bit) != 0u && hasW32Pso)
			return HybridLayerVariant::W32;
		return HybridLayerVariant::Stock;
	}
	return HybridLayerVariant::Stock;
}

struct AbSet
{
	std::string name;
	AbRoute route{ AbRoute::Native };
	bool chain{ false };
	// Requires matching flow PSOs. The measured Model 16 graph reuses flow across
	// a batch and did not expose the Dp4aModel retiming shader set.
	bool flowTime{ false };
	bool restartOnly{ false };
	uint32_t w32Mask{ 0u };
	uint32_t w64Mask{ 0u };
};

struct AbConfig
{
	uint32_t frames{ 120u };
	uint32_t warmup{ 24u };
	uint32_t delay{ 60u };
	bool passes{ false };
	std::vector<AbSet> hotSets;
	std::vector<std::string> skippedRestartOnly;
	std::vector<std::string> warnings;
	uint32_t parseErrors{ 0u };
	bool valid{ false };
};

inline std::string TrimAscii(std::string_view sv)
{
	size_t b = 0;
	while (b < sv.size() && (sv[b] == ' ' || sv[b] == '\t' || sv[b] == '\r' || sv[b] == '\n'))
		++b;
	size_t e = sv.size();
	while (e > b && (sv[e - 1] == ' ' || sv[e - 1] == '\t' || sv[e - 1] == '\r' || sv[e - 1] == '\n'))
		--e;
	return std::string(sv.substr(b, e - b));
}

inline bool ParseBool01(std::string_view v, bool& out) noexcept
{
	if (v == "1" || v == "true" || v == "on") { out = true; return true; }
	if (v == "0" || v == "false" || v == "off") { out = false; return true; }
	return false;
}

inline bool ParseU32Strict(std::string_view v, uint32_t& out) noexcept
{
	if (v.empty()) return false;
	uint64_t acc = 0;
	for (char c : v)
	{
		if (c < '0' || c > '9') return false;
		acc = acc * 10u + static_cast<uint64_t>(c - '0');
		if (acc > 0xFFFFFFFFull) return false;
	}
	out = static_cast<uint32_t>(acc);
	return true;
}

// Parses "prog1:w32,prog2:w64,..." into 32-bit layer masks (bit = 1u << (layerIdx - 1)).
// Rejects empty list, unknown layer names, or variants other than w32/w64.
inline bool ParseHybridLayerList(std::string_view text, uint32_t& w32Mask, uint32_t& w64Mask, std::string& errorOut)
{
	w32Mask = 0u;
	w64Mask = 0u;
	errorOut.clear();
	const std::string trimmed = TrimAscii(text);
	if (trimmed.empty())
	{
		errorOut = "empty hybrid layer list";
		return false;
	}
	size_t pos = 0;
	while (pos <= trimmed.size())
	{
		const size_t comma = trimmed.find(',', pos);
		const std::string tok = TrimAscii(comma == std::string::npos
			? std::string_view(trimmed).substr(pos)
			: std::string_view(trimmed).substr(pos, comma - pos));
		if (tok.empty())
		{
			errorOut = "empty entry in hybrid layer list";
			return false;
		}
		const size_t colon = tok.find(':');
		if (colon == std::string::npos || colon == 0u || colon + 1u >= tok.size() || tok.find(':', colon + 1u) != std::string::npos)
		{
			errorOut = "malformed hybrid layer entry '" + tok + "' (expected <program>:<w32|w64>)";
			return false;
		}
		const std::string prog = TrimAscii(std::string_view(tok).substr(0, colon));
		const std::string var = TrimAscii(std::string_view(tok).substr(colon + 1u));
		const uint32_t layerIdx = FindHybridLayerIndex(prog);
		if (layerIdx == 0u)
		{
			errorOut = "unknown layer '" + prog + "' in hybrid layer list";
			return false;
		}
		const uint32_t bit = 1u << (layerIdx - 1u);
		if (var == "w32")
		{
			w32Mask |= bit;
			w64Mask &= ~bit;
		}
		else if (var == "w64")
		{
			w64Mask |= bit;
			w32Mask &= ~bit;
		}
		else
		{
			errorOut = "invalid variant '" + var + "' for layer '" + prog + "' (expected w32 or w64)";
			return false;
		}
		if (comma == std::string::npos)
			break;
		pos = comma + 1u;
	}
	if (w32Mask == 0u && w64Mask == 0u)
	{
		errorOut = "empty hybrid layer list";
		return false;
	}
	return true;
}

// Fixed seven-layer mask shared by the reference and experimental RX 6000 routes.
inline constexpr std::string_view kRdna2OfficialHybrid7Mask =
	"efbe3788:w32,50f0c205:w32,a3c3caa1:w32,748b0baf:w32,55e5d6b9:w32,34517926:w32,3453044:w32";
inline constexpr uint32_t kRdna2OfficialHybrid7VendorId = 0x1002u;
inline constexpr uint32_t kRdna2OfficialHybrid7DeviceId = 0x73A5u;
// Bit positions match kHybridLayerPrograms (1-based indices 4, 5, 6, 10, 15, 16, 17).
inline constexpr uint32_t kRdna2OfficialHybrid7W32Mask =
	(1u << 3u) | (1u << 4u) | (1u << 5u) | (1u << 9u) | (1u << 14u) | (1u << 15u) | (1u << 16u);

// AMD consumer PCI IDs from libdrm amdgpu.ids. Do not use the entire gfx103x
// range: it also contains professional adapters, virtual devices and APUs.
inline constexpr std::array<uint32_t, 8> kExperimentalRx6000Ids{
	0x73AFu, 0x73BFu, // Navi 21
	0x73DFu,          // Navi 22
	0x73E0u, 0x73EFu, 0x73FFu, // Navi 23
	0x7424u, 0x743Fu  // Navi 24
};

inline constexpr bool IsExperimentalRx6000(uint32_t vendor, uint32_t device) noexcept
{
	if (vendor != kRdna2OfficialHybrid7VendorId)
		return false;
	for (const auto id : kExperimentalRx6000Ids)
		if (id == device)
			return true;
	return false;
}

enum class Rdna2EffectiveRoute : uint8_t
{
	Stock = 0,
	Dot4 = 1,
	HybridManual = 2,
	Hybrid7 = 3,
};

// Stock dispatches also pass through the hook. Only replacement shaders count here.
constexpr bool Rdna2UsedDot4(uint32_t wave32Dispatches, uint32_t wave64Dispatches) noexcept
{
	return wave32Dispatches != 0 || wave64Dispatches != 0;
}

struct Rdna2ProfileInput
{
	std::string_view profileEnv;     // XEFG_RDNA2_PROFILE ("" = legacy/unset, "hybrid7", "stock")
	std::string_view hybridEnv;      // XEFG_RDNA2_HYBRID
	bool dot4OptIn{ false };         // XEFG_RDNA2_DOT4=1
	bool dot4EnvOff{ false };        // XEFG_RDNA2_DOT4=0
	bool isAmd{ false };
	bool isRdna2{ false };
	uint32_t vendorId{ 0u };
	uint32_t deviceId{ 0u };
	std::string_view probeSource;    // "dxcore", "d3dkmt_device_ids", "enum_display_devices", "dxgi_getdesc1", "d3dkmt_umd", "none"
	bool dxgiSpoofed{ false };
	bool probeAmbiguous{ false };
	bool sm66Supported{ true };
	bool dot4Split{ false };
	bool dot4Wave64{ false };
	bool wineOrProton{ false };
	bool isUma{ false };
	bool checkLoadedShaders{ false };
	uint32_t loadedW32Mask{ 0u };
};

struct Rdna2ProfileDecision
{
	std::string requestedProfile;
	Rdna2EffectiveRoute effectiveRoute{ Rdna2EffectiveRoute::Stock };
	std::string effectiveProfileName{ "stock" };
	std::string fallbackReason{ "none" };
	bool allowDot4OptIn{ false };
	bool hybridActive{ false };
	bool officialHybrid7{ false };
	uint32_t w32Mask{ 0u };
	uint32_t w64Mask{ 0u };
	std::string parseError;
};

inline std::string ToLowerAscii(std::string_view sv)
{
	std::string out;
	out.reserve(sv.size());
	for (char c : sv)
	{
		if (c >= 'A' && c <= 'Z')
			out.push_back(static_cast<char>(c - 'A' + 'a'));
		else
			out.push_back(c);
	}
	return out;
}

inline bool IsTrustedRdna2AdapterIdentity(
	uint32_t vendorId,
	uint32_t deviceId,
	std::string_view probeSource,
	bool dxgiSpoofed,
	bool probeAmbiguous) noexcept
{
	if (vendorId == 0u || deviceId == 0u || probeAmbiguous)
		return false;
	if (probeSource == "dxcore" || probeSource == "d3dkmt_device_ids")
		return true;
	if (probeSource == "vkd3d_physical_device")
		return true;
	if (probeSource == "dxgi_display_match")
		return !dxgiSpoofed;
	return false;
}

inline Rdna2ProfileDecision ResolveRdna2Profile(const Rdna2ProfileInput& in)
{
	Rdna2ProfileDecision out{};
	const std::string profile = ToLowerAscii(TrimAscii(in.profileEnv));
	const std::string hybridTrimmed = TrimAscii(in.hybridEnv);

	// Legacy mode (XEFG_RDNA2_PROFILE unset/empty): preserve existing manual XEFG_RDNA2_DOT4 / XEFG_RDNA2_HYBRID semantics.
	if (profile.empty())
	{
		out.requestedProfile = hybridTrimmed.empty() ? (in.dot4OptIn ? "dot4" : "default") : "hybrid_manual";
		if (!in.isRdna2)
		{
			out.effectiveRoute = Rdna2EffectiveRoute::Stock;
			out.effectiveProfileName = "stock";
			out.fallbackReason = "none";
			return out;
		}
		if (in.dot4EnvOff)
		{
			out.effectiveRoute = Rdna2EffectiveRoute::Stock;
			out.effectiveProfileName = "stock";
			out.fallbackReason = "rdna2_dot4_env_off";
			return out;
		}
		out.allowDot4OptIn = in.dot4OptIn;
		if (!hybridTrimmed.empty())
		{
			uint32_t w32 = 0u, w64 = 0u;
			std::string err;
			if (ParseHybridLayerList(hybridTrimmed, w32, w64, err))
			{
				out.effectiveRoute = Rdna2EffectiveRoute::HybridManual;
				out.effectiveProfileName = "hybrid_manual";
				out.hybridActive = true;
				out.w32Mask = w32;
				out.w64Mask = w64;
				return out;
			}
			// Fail closed: an explicit but malformed manual mask must never promote to full DOT4.
			out.parseError = err;
			out.fallbackReason = "invalid_manual_mask";
			out.allowDot4OptIn = false;
			out.effectiveRoute = Rdna2EffectiveRoute::Stock;
			out.effectiveProfileName = "stock";
			return out;
		}
		out.effectiveRoute = in.dot4OptIn ? Rdna2EffectiveRoute::Dot4 : Rdna2EffectiveRoute::Stock;
		out.effectiveProfileName = in.dot4OptIn ? "dot4" : "stock";
		return out;
	}

	out.requestedProfile = profile;

	// Official explicit stock profile: always Stock (never full DOT4).
	if (profile == "stock")
	{
		out.effectiveRoute = Rdna2EffectiveRoute::Stock;
		out.effectiveProfileName = "stock";
		out.fallbackReason = "profile_stock";
		return out;
	}

	// Unknown official profile name: safe fallback to Stock (never full DOT4).
	const bool experimental = profile == "hybrid7-experimental";
	if (profile != "hybrid7" && !experimental)
	{
		out.effectiveRoute = Rdna2EffectiveRoute::Stock;
		out.effectiveProfileName = "stock";
		out.fallbackReason = "unknown_profile";
		return out;
	}

	// Hybrid7 profile: automatic on the reference GPU and eligible RX 6000 adapters under Wine/Proton.
	// Any failure falls back strictly to Stock (never full DOT4).
	auto failToStock = [&](const char* reason) -> Rdna2ProfileDecision {
		out.effectiveRoute = Rdna2EffectiveRoute::Stock;
		out.effectiveProfileName = "stock";
		out.fallbackReason = reason;
		out.allowDot4OptIn = false;
		out.hybridActive = false;
		out.officialHybrid7 = false;
		out.w32Mask = 0u;
		out.w64Mask = 0u;
		return out;
	};

	if (!in.isAmd)
		return failToStock("not_amd");
	if (in.vendorId == 0u || in.deviceId == 0u)
		return failToStock("identity_uncertain");
	if (in.probeAmbiguous)
		return failToStock("identity_ambiguous");
	if (!IsTrustedRdna2AdapterIdentity(in.vendorId, in.deviceId, in.probeSource, in.dxgiSpoofed, in.probeAmbiguous))
		return failToStock("identity_uncertain");
	if (!in.isRdna2)
		return failToStock("arch_not_rdna2");
	const bool referenceDevice = in.vendorId == kRdna2OfficialHybrid7VendorId &&
		in.deviceId == kRdna2OfficialHybrid7DeviceId;
	if (!referenceDevice)
	{
		if (!IsExperimentalRx6000(in.vendorId, in.deviceId))
			return failToStock("device_not_validated");
		if (!in.wineOrProton)
			return failToStock("experimental_requires_wine");
		if (in.isUma)
			return failToStock("experimental_requires_discrete");
	}
	if (in.dot4EnvOff)
		return failToStock("rdna2_dot4_env_off");
	if (!in.sm66Supported)
		return failToStock("sm_6_6_unsupported");
	if (in.dot4Split || in.dot4Wave64)
		return failToStock("incompatible_dot4_mode");

	if (!hybridTrimmed.empty())
	{
		uint32_t parsedW32 = 0u, parsedW64 = 0u;
		std::string err;
		if (!ParseHybridLayerList(hybridTrimmed, parsedW32, parsedW64, err))
		{
			out.parseError = err;
			return failToStock("invalid_mask");
		}
		if (parsedW32 != kRdna2OfficialHybrid7W32Mask || parsedW64 != 0u)
			return failToStock("mask_mismatch");
	}

	if ((experimental || !referenceDevice) && !in.checkLoadedShaders)
		return failToStock("shader_inventory_unknown");
	if (in.checkLoadedShaders &&
		(in.loadedW32Mask & kRdna2OfficialHybrid7W32Mask) != kRdna2OfficialHybrid7W32Mask)
	{
		return failToStock("missing_required_shaders");
	}

	out.effectiveRoute = Rdna2EffectiveRoute::Hybrid7;
	out.effectiveProfileName = "hybrid7";
	out.fallbackReason = "none";
	out.allowDot4OptIn = true;
	out.hybridActive = true;
	out.officialHybrid7 = true;
	out.w32Mask = kRdna2OfficialHybrid7W32Mask;
	out.w64Mask = 0u;
	return out;
}

// Atomic-packable RDNA 2 runtime route state (prevents torn transitions across separate atomics).
struct Rdna2RuntimeState
{
	uint32_t w32Mask{ 0u };
	uint32_t w64Mask{ 0u };
	bool dot4OptIn{ false };
	bool hybridActive{ false };
	bool officialHybrid7{ false };
	bool externalControl{ false };
};

inline constexpr uint32_t kRdna2LayerMaskBits = 0x1FFFFu; // 17 layers

inline constexpr uint64_t PackRdna2RuntimeState(const Rdna2RuntimeState& st) noexcept
{
	const uint64_t w32 = static_cast<uint64_t>(st.w32Mask & kRdna2LayerMaskBits);
	const uint64_t w64 = static_cast<uint64_t>(st.w64Mask & kRdna2LayerMaskBits);
	uint64_t bits = w32 | (w64 << 17u);
	if (st.dot4OptIn)       bits |= (1ull << 34u);
	if (st.hybridActive)    bits |= (1ull << 35u);
	if (st.officialHybrid7) bits |= (1ull << 36u);
	if (st.externalControl) bits |= (1ull << 37u);
	return bits;
}

inline constexpr Rdna2RuntimeState UnpackRdna2RuntimeState(uint64_t bits) noexcept
{
	Rdna2RuntimeState st{};
	st.w32Mask = static_cast<uint32_t>(bits & kRdna2LayerMaskBits);
	st.w64Mask = static_cast<uint32_t>((bits >> 17u) & kRdna2LayerMaskBits);
	st.dot4OptIn = ((bits >> 34u) & 1ull) != 0ull;
	st.hybridActive = ((bits >> 35u) & 1ull) != 0ull;
	st.officialHybrid7 = ((bits >> 36u) & 1ull) != 0ull;
	st.externalControl = ((bits >> 37u) & 1ull) != 0ull;
	return st;
}

inline constexpr Rdna2RuntimeState MakeRdna2UiRuntimeState(bool enableHybrid7) noexcept
{
	Rdna2RuntimeState st{};
	if (enableHybrid7)
	{
		st.w32Mask = kRdna2OfficialHybrid7W32Mask;
		st.w64Mask = 0u;
		st.dot4OptIn = true;
		st.hybridActive = true;
		st.officialHybrid7 = true;
		st.externalControl = false;
	}
	return st;
}

// A failed required PSO invalidates the official set, never a manual mask or A/B route.
inline constexpr uint64_t ExecutableRdna2State(uint64_t bits, uint32_t unavailable) noexcept
{
	const auto state = UnpackRdna2RuntimeState(bits);
	if (!state.officialHybrid7 || !(unavailable & kRdna2OfficialHybrid7W32Mask))
		return bits;
	Rdna2RuntimeState stock{};
	stock.externalControl = state.externalControl;
	return PackRdna2RuntimeState(stock);
}

// Per-context pair-boundary latch for RDNA 2 runtime state.
// FrameGenerator / XeFgHost pass 1-based frameIndex (1..frameCount); frameIndex <= 1 starts a new pair
// and latches the latest atomically-published state, while frameIndex > 1 reuses that context's latched state.
// Completed pairs are kept as inactive slots; allocation reuses inactive slots before evicting an in-pair one.
// A new context slot always reports its first latched state (diagnostics); existing slots report only transitions.
class Rdna2PairLatch
{
public:
	static constexpr size_t kMaxContexts = 32u;

	void Reset() noexcept
	{
		count_ = 0u;
		clock_ = 0u;
		for (auto& e : entries_)
			e = Entry{};
	}

	// Drops a destroyed context so its slot can be reused immediately and cannot keep a stale in-pair state.
	void Forget(uintptr_t contextKey) noexcept
	{
		for (size_t i = 0; i < count_; ++i)
		{
			if (entries_[i].valid && entries_[i].key == contextKey)
			{
				const size_t last = count_ - 1u;
				if (i != last)
					entries_[i] = entries_[last];
				entries_[last] = Entry{};
				--count_;
				return;
			}
		}
	}

	Rdna2RuntimeState CaptureForExecute(uintptr_t contextKey, uint32_t frameIndex, uint32_t frameCount,
	                                    uint64_t publishedBits, bool* stateChangedOut = nullptr,
	                                    bool completesPair = false) noexcept
	{
		++clock_;
		Entry* slot = Find(contextKey);
		const bool isNewPair = (frameIndex <= 1u);
		bool stateChanged = false;
		if (!slot)
		{
			slot = Alloc(contextKey);
			slot->latchedBits = publishedBits;
			slot->lastUsed = clock_;
			stateChanged = true;
		}
		else
		{
			slot->lastUsed = clock_;
			if (isNewPair)
			{
				stateChanged = (slot->latchedBits != publishedBits);
				slot->latchedBits = publishedBits;
			}
		}
		if (frameCount > 0u)
			slot->inPair = !(completesPair || frameIndex >= frameCount);
		else if (isNewPair)
			slot->inPair = true;
		if (stateChangedOut)
			*stateChangedOut = stateChanged;
		return UnpackRdna2RuntimeState(slot->latchedBits);
	}

	// Compatibility overload for callers without a frame count: entries stay in-pair until the next pair starts.
	Rdna2RuntimeState CaptureForExecute(uintptr_t contextKey, uint32_t frameIndex, uint64_t publishedBits) noexcept
	{
		return CaptureForExecute(contextKey, frameIndex, 0u, publishedBits, nullptr);
	}

private:
	struct Entry
	{
		uintptr_t key{ 0u };
		uint64_t latchedBits{ 0u };
		uint64_t lastUsed{ 0u };
		bool valid{ false };
		bool inPair{ true };
	};

	Entry* Find(uintptr_t key) noexcept
	{
		for (size_t i = 0; i < count_; ++i)
		{
			if (entries_[i].valid && entries_[i].key == key)
				return &entries_[i];
		}
		return nullptr;
	}

	Entry* Alloc(uintptr_t key) noexcept
	{
		if (count_ < kMaxContexts)
		{
			Entry& e = entries_[count_++];
			e = Entry{};
			e.key = key;
			e.lastUsed = clock_;
			e.valid = true;
			return &e;
		}
		size_t victim = kMaxContexts;
		for (size_t i = 0; i < kMaxContexts; ++i)
		{
			if (entries_[i].valid && !entries_[i].inPair &&
				(victim == kMaxContexts || entries_[i].lastUsed < entries_[victim].lastUsed))
				victim = i;
		}
		if (victim == kMaxContexts)
		{
			victim = 0u;
			for (size_t i = 1; i < kMaxContexts; ++i)
			{
				if (entries_[i].lastUsed < entries_[victim].lastUsed)
					victim = i;
			}
		}
		entries_[victim] = Entry{};
		entries_[victim].key = key;
		entries_[victim].lastUsed = clock_;
		entries_[victim].valid = true;
		return &entries_[victim];
	}

	std::array<Entry, kMaxContexts> entries_{};
	size_t count_{ 0u };
	uint64_t clock_{ 0u };
};

inline AbConfig ParseAbConfig(std::string_view text)
{
	AbConfig cfg{};
	std::istringstream iss{ std::string(text) };
	std::string rawLine;
	uint32_t lineNo = 0;

	while (std::getline(iss, rawLine))
	{
		++lineNo;
		// Strip '#' comment
		const size_t hashPos = rawLine.find('#');
		const std::string line = TrimAscii(hashPos == std::string::npos ? std::string_view(rawLine) : std::string_view(rawLine).substr(0, hashPos));
		if (line.empty())
			continue;

		const size_t colon = line.find(':');
		if (colon == std::string::npos)
		{
			// Directive line: space-separated key=value tokens
			std::istringstream tokens(line);
			std::string tok;
			while (tokens >> tok)
			{
				const size_t eq = tok.find('=');
				if (eq == std::string::npos || eq == 0 || eq + 1 >= tok.size())
				{
					++cfg.parseErrors;
					cfg.warnings.push_back("line " + std::to_string(lineNo) + ": malformed directive '" + tok + "'");
					continue;
				}
				const std::string k = tok.substr(0, eq);
				const std::string v = tok.substr(eq + 1);
				uint32_t u = 0;
				bool b = false;
				if (k == "frames" && ParseU32Strict(v, u) && u > 0u) cfg.frames = u;
				else if (k == "warmup" && ParseU32Strict(v, u)) cfg.warmup = u;
				else if (k == "delay" && ParseU32Strict(v, u)) cfg.delay = u;
				else if (k == "passes" && ParseBool01(v, b)) cfg.passes = b;
				else
				{
					++cfg.parseErrors;
					cfg.warnings.push_back("line " + std::to_string(lineNo) + ": unknown or invalid directive '" + tok + "'");
				}
			}
			continue;
		}

		// Set line: "name: key=val,key=val"
		const std::string setName = TrimAscii(std::string_view(line).substr(0, colon));
		const std::string rest = TrimAscii(std::string_view(line).substr(colon + 1));
		if (setName.empty() || rest.empty())
		{
			++cfg.parseErrors;
			cfg.warnings.push_back("line " + std::to_string(lineNo) + ": empty set name or body");
			continue;
		}

		AbSet s{};
		s.name = setName;
		bool setBad = false;
		bool hasLayers = false;
		bool inLayers = false;
		std::string layersSpec;
		size_t pos = 0;
		while (pos <= rest.size())
		{
			const size_t comma = rest.find(',', pos);
			const std::string kv = TrimAscii(comma == std::string::npos
				? std::string_view(rest).substr(pos)
				: std::string_view(rest).substr(pos, comma - pos));
			if (!kv.empty())
			{
				const size_t eq = kv.find('=');
				if (inLayers && eq == std::string::npos)
				{
					if (!layersSpec.empty())
						layersSpec.push_back(',');
					layersSpec += kv;
				}
				else if (eq == std::string::npos || eq == 0)
				{
					inLayers = false;
					setBad = true;
					++cfg.parseErrors;
					cfg.warnings.push_back("line " + std::to_string(lineNo) + ": malformed token '" + kv + "'");
				}
				else
				{
					const std::string k = TrimAscii(std::string_view(kv).substr(0, eq));
					const std::string v = TrimAscii(std::string_view(kv).substr(eq + 1));
					inLayers = false;
					if (k == "layers")
					{
						hasLayers = true;
						inLayers = true;
						layersSpec = v;
					}
					else if (v.empty())
					{
						setBad = true;
						++cfg.parseErrors;
						cfg.warnings.push_back("line " + std::to_string(lineNo) + ": malformed token '" + kv + "'");
					}
					else
					{
						bool b = false;
						if (k == "route")
						{
							if (v == "stock") s.route = AbRoute::Stock;
							else if (v == "dot4") s.route = AbRoute::Dot4;
							else if (v == "native") s.route = AbRoute::Native;
							else if (v == "bridge") { s.route = AbRoute::Bridge; s.restartOnly = true; }
							else if (v == "hybrid") s.route = AbRoute::Hybrid;
							else
							{
								setBad = true;
								++cfg.parseErrors;
								cfg.warnings.push_back("line " + std::to_string(lineNo) + ": unknown route '" + v + "'");
							}
						}
						else if (k == "chain" && ParseBool01(v, b)) s.chain = b;
						else if (k == "flowtime" && ParseBool01(v, b)) s.flowTime = b;
						else
						{
							setBad = true;
							++cfg.parseErrors;
							cfg.warnings.push_back("line " + std::to_string(lineNo) + ": unknown or invalid key '" + kv + "'");
						}
					}
				}
			}
			if (comma == std::string::npos) break;
			pos = comma + 1;
		}

		if (!setBad && s.route == AbRoute::Hybrid)
		{
			if (!hasLayers)
			{
				setBad = true;
				++cfg.parseErrors;
				cfg.warnings.push_back("line " + std::to_string(lineNo) + ": set '" + s.name + "' uses route=hybrid without layers=...");
			}
			else
			{
				std::string err;
				if (!ParseHybridLayerList(layersSpec, s.w32Mask, s.w64Mask, err))
				{
					setBad = true;
					++cfg.parseErrors;
					cfg.warnings.push_back("line " + std::to_string(lineNo) + ": set '" + s.name + "' invalid layers: " + err);
				}
			}
		}
		else if (!setBad && hasLayers)
		{
			setBad = true;
			++cfg.parseErrors;
			cfg.warnings.push_back("line " + std::to_string(lineNo) + ": set '" + s.name + "' specifies layers=... without route=hybrid");
		}

		if (!setBad && s.chain && (s.route == AbRoute::Dot4 || s.route == AbRoute::Stock || s.route == AbRoute::Hybrid))
		{
			setBad = true;
			++cfg.parseErrors;
			cfg.warnings.push_back("line " + std::to_string(lineNo) + ": set '" + s.name + "' has chain=1 with route=" + AbRouteName(s.route) + " (requires route=native)");
		}
		if (setBad)
			continue;
		if (s.restartOnly)
		{
			cfg.skippedRestartOnly.push_back(s.name);
			cfg.warnings.push_back("set '" + s.name + "' uses route=bridge (restart-only); skipped from hot A/B");
			continue;
		}
		cfg.hotSets.push_back(std::move(s));
	}

	cfg.valid = (cfg.hotSets.size() >= 2u && cfg.frames >= 1u);
	return cfg;
}

// Builds mirrored ABBA schedule for a round: [0, 1, ..., M-1, M-1, ..., 1, 0].
inline std::vector<uint32_t> BuildAbbaOrder(size_t setCount)
{
	std::vector<uint32_t> order;
	if (setCount == 0u) return order;
	order.reserve(setCount * 2u);
	for (size_t i = 0; i < setCount; ++i)
		order.push_back(static_cast<uint32_t>(i));
	for (size_t i = setCount; i > 0; --i)
		order.push_back(static_cast<uint32_t>(i - 1u));
	return order;
}

struct AbState
{
	uint32_t delayRemaining{ 0u };
	uint32_t warmupRemaining{ 0u };
	uint32_t measuredInSlot{ 0u };
	uint32_t notReadyInSlot{ 0u };
	uint32_t schedulePos{ 0u };
	uint32_t roundIndex{ 0u };
	uint32_t activeSetIndex{ 0u };
	bool counting{ false };
	bool flushCsv{ false };
	std::vector<uint32_t> schedule;

	void Init(const AbConfig& cfg)
	{
		delayRemaining = cfg.delay;
		warmupRemaining = cfg.warmup;
		measuredInSlot = 0u;
		notReadyInSlot = 0u;
		schedulePos = 0u;
		roundIndex = 0u;
		schedule = BuildAbbaOrder(cfg.hotSets.size());
		activeSetIndex = schedule.empty() ? 0u : schedule[0];
		counting = false;
		flushCsv = false;
	}

	// Resets A/B schedule to a fresh round and drops in-progress counts when the XeFG context is recreated
	// (resolution change or MFG frame-count change) so CSV never mixes mismatched configurations.
	void OnContextReset(const AbConfig& cfg)
	{
		Init(cfg);
	}
};

struct AbStepResult
{
	uint32_t activeSetIndex{ 0u };
	bool counting{ false };
	bool flushCsv{ false };
	bool setNotReady{ false };
};

// Advances the A/B state machine strictly on pair boundaries (isPairStart == true, i.e. frame 1 of a pair).
// Frames 2..N of the same pair keep the exact latched activeSetIndex and counting decision.
inline AbStepResult NextState(AbState& st, const AbConfig& cfg, bool isPairStart, bool activeSetReady = true) noexcept
{
	AbStepResult res{};
	if (!cfg.valid || st.schedule.empty())
		return res;

	if (!isPairStart)
	{
		res.activeSetIndex = st.activeSetIndex;
		res.counting = st.counting;
		res.flushCsv = false;
		return res;
	}

	st.flushCsv = false;
	st.activeSetIndex = st.schedule[st.schedulePos];

	if (st.delayRemaining > 0u)
	{
		--st.delayRemaining;
		st.counting = false;
		res.activeSetIndex = st.activeSetIndex;
		res.counting = false;
		return res;
	}

	if (st.warmupRemaining > 0u)
	{
		--st.warmupRemaining;
		st.counting = false;
		res.activeSetIndex = st.activeSetIndex;
		res.counting = false;
		return res;
	}

	auto advanceSlot = [&]() {
		st.measuredInSlot = 0u;
		st.notReadyInSlot = 0u;
		st.warmupRemaining = cfg.warmup;
		++st.schedulePos;
		if (st.schedulePos >= st.schedule.size())
		{
			st.schedulePos = 0u;
			++st.roundIndex;
			st.flushCsv = true;
		}
	};

	if (!activeSetReady)
	{
		st.counting = false;
		res.activeSetIndex = st.activeSetIndex;
		res.counting = false;
		res.setNotReady = true;
		++st.notReadyInSlot;
		if (st.notReadyInSlot >= cfg.frames)
			advanceSlot();
		res.flushCsv = st.flushCsv;
		return res;
	}

	st.counting = true;
	res.activeSetIndex = st.activeSetIndex;
	res.counting = true;
	++st.measuredInSlot;
	if (st.measuredInSlot >= cfg.frames)
		advanceSlot();
	res.flushCsv = st.flushCsv;
	return res;
}

// ---- Static PSO pass-name intern table (v17r57c) ----
// Written only at CreateComputePipelineState (under caller mutex); read lock-free on render thread
// as stable const char* pointers so HarvestSlot remains strictly zero-allocation.
struct PassNameTable
{
	static constexpr uint32_t kCapacity = 256u;
	static constexpr uint32_t kNameBytes = 32u;
	static constexpr uint16_t kInvalidIndex = 0xFFFFu;

	std::array<uint64_t, kCapacity> hashes{};
	std::array<uint32_t, kCapacity> sizes{};
	std::array<std::array<char, kNameBytes>, kCapacity> names{};
	std::atomic<uint32_t> count{ 0u };

	void Reset() noexcept
	{
		count.store(0u, std::memory_order_release);
		hashes.fill(0u);
		sizes.fill(0u);
	}

	// Caller must serialize concurrent Intern calls with a mutex.
	// Returns a stable index in [0, kCapacity), or kInvalidIndex when full.
	uint16_t Intern(uint64_t hash64, uint32_t byteSize, const char* preferredName = nullptr) noexcept
	{
		const uint32_t cur = count.load(std::memory_order_relaxed);
		for (uint32_t i = 0u; i < cur; ++i)
		{
			if (hashes[i] == hash64 && sizes[i] == byteSize)
				return static_cast<uint16_t>(i);
		}
		if (cur >= kCapacity)
			return kInvalidIndex;
		hashes[cur] = hash64;
		sizes[cur] = byteSize;
		auto& dst = names[cur];
		dst.fill('\0');
		if (preferredName && preferredName[0] != '\0')
		{
			std::snprintf(dst.data(), dst.size(), "%s", preferredName);
		}
		else
		{
			const uint32_t h32 = static_cast<uint32_t>((hash64 >> 32) ^ (hash64 & 0xFFFFFFFFull));
			std::snprintf(dst.data(), dst.size(), "cs_%u_%08x", byteSize, h32);
		}
		count.store(cur + 1u, std::memory_order_release);
		return static_cast<uint16_t>(cur);
	}

	// Lock-free on render thread: names[idx] is immutable once count > idx.
	const char* NameAt(uint16_t idx) const noexcept
	{
		if (idx >= kCapacity || idx >= count.load(std::memory_order_acquire))
			return nullptr;
		return names[idx].data();
	}
};

// ---- Statistics & CSV formatters ----
struct AbSetStats
{
	std::string name;
	std::vector<double> realFrameMs;
	std::vector<double> genFrameMs;
	bool unavailable{ false };
	bool notReady{ false };
	uint64_t passOverflow{ 0u };
	// Round accounting (filled by AbRoundLedger; left at zero by callers that only format).
	uint32_t expected{ 0u };  // counted pairs planned for this set in the round
	uint32_t discarded{ 0u }; // samples declared lost/stale for this set
	uint32_t extra{ 0u };     // unexpected/duplicate/late samples not added
};

struct AbPassStats
{
	std::string setName;
	uint32_t frameIndex{ 1u }; // 1-based generated frame index within real-frame pair (1..N)
	std::string passName;
	double sumMs{ 0.0 };
	uint64_t calls{ 0u };
};

inline double PercentileMs(std::vector<double> v, double q)
{
	if (v.empty()) return 0.0;
	std::sort(v.begin(), v.end());
	if (q <= 0.0) return v.front();
	if (q >= 1.0) return v.back();
	const double pos = q * static_cast<double>(v.size() - 1u);
	const size_t lo = static_cast<size_t>(pos);
	const size_t hi = std::min(lo + 1u, v.size() - 1u);
	return v[lo] + (v[hi] - v[lo]) * (pos - static_cast<double>(lo));
}

// Status vocabulary stays inside the existing nine-column contract:
// - unavailable: the set/route was not usable in this round;
// - partial: the round closed with lost, missing or duplicate samples (not triage-valid);
// - not_ready: the set was never counted because it was not ready;
// - empty: no samples and no declared reason;
// - ok: every planned sample of the round is present exactly once.
inline const char* AbSetStatus(const AbSetStats& s) noexcept
{
	if (s.unavailable)
		return "unavailable";
	const size_t accounted = s.realFrameMs.size() + static_cast<size_t>(s.discarded);
	if (s.passOverflow || s.discarded || s.extra || (s.expected && accounted != s.expected))
		return "partial";
	if (s.notReady)
		return s.realFrameMs.empty() ? "not_ready" : "partial";
	if (s.realFrameMs.empty())
		return "empty";
	return "ok";
}

inline std::string FormatAbSummaryCsv(const std::vector<AbSetStats>& sets)
{
	std::string out = "set,frames,median_ms,mean_ms,min_ms,p90_ms,gen_median_ms,pass_overflow,status\n";
	for (const auto& s : sets)
	{
		if (s.realFrameMs.empty())
		{
			out += s.name + ",0,0.000,0.000,0.000,0.000,0.000," + std::to_string(s.passOverflow) + "," + AbSetStatus(s) + "\n";
			continue;
		}
		double sum = 0.0;
		double mn = s.realFrameMs[0];
		for (double x : s.realFrameMs)
		{
			sum += x;
			if (x < mn) mn = x;
		}
		const double mean = sum / static_cast<double>(s.realFrameMs.size());
		const double med = PercentileMs(s.realFrameMs, 0.50);
		const double p90 = PercentileMs(s.realFrameMs, 0.90);
		const double genMed = PercentileMs(s.genFrameMs, 0.50);
		char buf[256]{};
		std::snprintf(buf, sizeof(buf), "%s,%zu,%.3f,%.3f,%.3f,%.3f,%.3f,%llu,%s\n",
			s.name.c_str(), s.realFrameMs.size(), med, mean, mn, p90, genMed,
			static_cast<unsigned long long>(s.passOverflow), AbSetStatus(s));
		out += buf;
	}
	return out;
}

inline std::string FormatAbPassesCsv(const std::vector<AbPassStats>& passes)
{
	std::vector<const AbPassStats*> sorted;
	sorted.reserve(passes.size());
	for (const auto& p : passes)
		sorted.push_back(&p);
	std::sort(sorted.begin(), sorted.end(), [](const AbPassStats* a, const AbPassStats* b) {
		if (a->sumMs != b->sumMs) return a->sumMs > b->sumMs;
		if (a->setName != b->setName) return a->setName < b->setName;
		if (a->frameIndex != b->frameIndex) return a->frameIndex < b->frameIndex;
		return a->passName < b->passName;
	});
	std::string out = "set,frame_index,pass,calls,total_ms,mean_ms\n";
	for (const AbPassStats* p : sorted)
	{
		const double mean = (p->calls > 0u) ? (p->sumMs / static_cast<double>(p->calls)) : 0.0;
		char buf[256]{};
		std::snprintf(buf, sizeof(buf), "%s,%u,%s,%llu,%.4f,%.4f\n",
			p->setName.c_str(), p->frameIndex, p->passName.c_str(),
			static_cast<unsigned long long>(p->calls), p->sumMs, mean);
		out += buf;
	}
	return out;
}

// ---- Asynchronous round ledger ----
// NextState closes a round on the pair that completes its last measured slot. The GPU ring is
// harvested 16 pairs later, so the last kRingRealFrames samples of that round are still in
// flight when the schedule advances. The ledger keeps a small bounded set of rounds and routes
// each completed sample by (epoch, roundIndex, setId); it never appends a late sample to the
// round that happens to be current. A closed round is finalized only after every planned
// sample is completed or declared lost, or after a bounded drain deadline (incomplete round).
inline constexpr uint32_t kMaxPendingAbRounds = 8u;
inline constexpr uint32_t kAbRoundDrainDeadlinePairs = kRingRealFrames + 8u;

struct AbResetSummary
{
	uint32_t pendingRounds{ 0u };
	uint32_t expectedSamples{ 0u };
	uint32_t completedSamples{ 0u };
	uint32_t discardedSamples{ 0u };
	uint32_t missingSamples{ 0u };
};

struct AbRoundOutput
{
	uint32_t roundIndex{ 0u };
	uint32_t expected{ 0u };
	uint32_t completed{ 0u };
	uint32_t discarded{ 0u };
	uint32_t missing{ 0u };
	uint32_t extra{ 0u };
	uint32_t notReadyPairs{ 0u };
	bool incomplete{ false };
	bool contractViolation{ false };
	std::vector<AbSetStats> sets;
	std::vector<AbPassStats> passes;
};

class AbRoundLedger
{
public:
	void Init(const AbConfig& cfg)
	{
		setNames_.clear();
		setNames_.reserve(cfg.hotSets.size());
		for (const auto& s : cfg.hotSets)
			setNames_.push_back(s.name);
		setCount_ = static_cast<uint32_t>(setNames_.size());
		frames_ = cfg.frames;
		enabled_ = cfg.valid && setCount_ > 0u && frames_ > 0u;
		pairSeq_ = 0u;
		epoch_ = 0u;
		droppedSamples_ = 0u;
		droppedPairs_ = 0u;
		droppedRounds_ = 0u;
		ready_.clear();
		ready_.reserve(kMaxPendingAbRounds);
		for (auto& r : rounds_)
		{
			r.sets.reserve(setCount_);
			ResetRecord(r);
		}
	}

	bool IsEnabled() const noexcept { return enabled_; }
	uint32_t Epoch() const noexcept { return epoch_; }
	uint64_t DroppedSamples() const noexcept { return droppedSamples_; }
	uint64_t DroppedPairs() const noexcept { return droppedPairs_; }
	uint64_t DroppedRounds() const noexcept { return droppedRounds_; }
	uint32_t PendingRounds() const noexcept
	{
		uint32_t n = 0u;
		for (const auto& r : rounds_)
			if (r.used)
				++n;
		return n;
	}

	// Called on every pair start (frameIndex == 1). counting is the latched NextState decision;
	// notReady/unavailable describe why a pair was not counted. Warmup/delay pairs are neither.
	void OnPair(uint32_t roundIndex, uint32_t setId, bool counting, bool notReady, bool unavailable) noexcept
	{
		if (!enabled_)
			return;
		++pairSeq_;
		CollectReady();
		RoundRecord* rec = Find(roundIndex);
		if (!rec)
		{
			RoundRecord* free = FindFree();
			if (!free)
			{
				++droppedPairs_;
				return;
			}
			StartRecord(*free, roundIndex);
			rec = free;
		}
		if (setId >= rec->sets.size())
		{
			++droppedPairs_;
			rec->contractViolation = true;
			return;
		}
		SetRecord& sr = rec->sets[setId];
		if (counting)
		{
			++sr.stats.expected;
		}
		else if (notReady)
		{
			++sr.notReadyPairs;
			++rec->notReadyPairs;
			sr.stats.notReady = true;
			if (unavailable)
			{
				++sr.unavailablePairs;
				sr.stats.unavailable = true;
			}
		}
	}

	// Called once when NextState reports flushCsv; roundIndex is the round that just ended.
	void CloseRound(uint32_t roundIndex) noexcept
	{
		if (!enabled_)
			return;
		RoundRecord* rec = Find(roundIndex);
		if (!rec)
		{
			// The record was never opened (dropped) or this is a stale close after a reset.
			++droppedRounds_;
			return;
		}
		if (rec->closed)
			return;
		rec->closed = true;
		rec->closedAtPair = pairSeq_;
		const uint64_t planned = uint64_t(setCount_) * 2u * uint64_t(frames_);
		if (uint64_t(SumExpected(*rec)) + rec->notReadyPairs != planned)
			rec->contractViolation = true;
		CollectReady();
	}

	// Called from GpuProfiler's callback. The sample carries the round that emitted it.
	void OnSample(const CompletedFrameSample& s) noexcept
	{
		if (!enabled_)
			return;
		if (s.epoch != epoch_)
		{
			++droppedSamples_;
			return;
		}
		if (!s.counting)
			return;
		RoundRecord* rec = Find(s.roundIndex);
		if (!rec)
		{
			// Finalized, never opened or from another epoch: never migrate it to the current round.
			++droppedSamples_;
			return;
		}
		if (s.setId >= rec->sets.size())
		{
			++droppedSamples_;
			rec->contractViolation = true;
			return;
		}
		SetRecord& sr = rec->sets[s.setId];
		const size_t accounted = sr.stats.realFrameMs.size() + static_cast<size_t>(sr.stats.discarded);
		if (sr.stats.expected == 0u || accounted >= static_cast<size_t>(sr.stats.expected))
		{
			++sr.stats.extra;
			return;
		}
		if (s.realFrameId != 0u && s.realFrameId <= sr.lastRealFrameId)
		{
			++sr.stats.extra;
			return;
		}
		sr.lastRealFrameId = s.realFrameId;
		if (!s.complete)
		{
			++sr.stats.discarded;
			CollectReady();
			return;
		}
		sr.stats.realFrameMs.push_back(s.realFrameMs);
		for (uint32_t gi = 0u; gi < s.genFrameCount && gi < kMaxExecsPerRealFrame; ++gi)
			sr.stats.genFrameMs.push_back(s.genFrameMs[gi]);
		sr.stats.passOverflow += s.passOverflow;
		for (uint32_t pi = 0u; pi < s.passCount; ++pi)
		{
			const char* pName = s.passes[pi].name ? s.passes[pi].name : "unnamed";
			const uint32_t pFrameIdx = s.passes[pi].frameIndex;
			auto it = std::find_if(rec->passes.begin(), rec->passes.end(),
				[&](const AbPassStats& ps) {
					return ps.setName == sr.stats.name && ps.frameIndex == pFrameIdx && ps.passName == pName;
				});
			if (it == rec->passes.end())
				rec->passes.push_back({ sr.stats.name, pFrameIdx, pName, s.passes[pi].ms, 1u });
			else
			{
				it->sumMs += s.passes[pi].ms;
				++it->calls;
			}
		}
		CollectReady();
	}

	// Context recreation: drop every pending round/sample as incomplete and start a new epoch.
	// Late callbacks carrying the old epoch are rejected by OnSample.
	AbResetSummary ResetIncomplete() noexcept
	{
		AbResetSummary sum{};
		for (auto& r : rounds_)
		{
			if (!r.used)
				continue;
			++sum.pendingRounds;
			const uint32_t expected = SumExpected(r);
			const uint32_t completed = SumCompleted(r);
			const uint32_t discarded = SumDiscarded(r);
			sum.expectedSamples += expected;
			sum.completedSamples += completed;
			sum.discardedSamples += discarded;
			const uint32_t accounted = completed + discarded;
			sum.missingSamples += expected > accounted ? expected - accounted : 0u;
			ResetRecord(r);
		}
		ready_.clear();
		pairSeq_ = 0u;
		++epoch_;
		return sum;
	}

	// Moves the oldest finalized round out of the ledger. Rounds are emitted in schedule order.
	bool PopFinalized(AbRoundOutput& out)
	{
		if (!enabled_)
			return false;
		CollectReady();
		if (ready_.empty())
			return false;
		out = std::move(ready_.front());
		ready_.erase(ready_.begin());
		return true;
	}

private:
	struct SetRecord
	{
		AbSetStats stats;
		uint32_t notReadyPairs{ 0u };
		uint32_t unavailablePairs{ 0u };
		uint64_t lastRealFrameId{ 0u };
	};

	struct RoundRecord
	{
		bool used{ false };
		bool closed{ false };
		uint32_t roundIndex{ 0u };
		uint64_t openedAtPair{ 0u };
		uint64_t closedAtPair{ 0u };
		uint32_t notReadyPairs{ 0u };
		bool contractViolation{ false };
		std::vector<SetRecord> sets;
		std::vector<AbPassStats> passes;
	};

	static uint32_t SumExpected(const RoundRecord& r) noexcept
	{
		uint32_t n = 0u;
		for (const auto& s : r.sets) n += s.stats.expected;
		return n;
	}
	static uint32_t SumCompleted(const RoundRecord& r) noexcept
	{
		uint32_t n = 0u;
		for (const auto& s : r.sets) n += static_cast<uint32_t>(s.stats.realFrameMs.size());
		return n;
	}
	static uint32_t SumDiscarded(const RoundRecord& r) noexcept
	{
		uint32_t n = 0u;
		for (const auto& s : r.sets) n += s.stats.discarded;
		return n;
	}
	static uint32_t SumExtra(const RoundRecord& r) noexcept
	{
		uint32_t n = 0u;
		for (const auto& s : r.sets) n += s.stats.extra;
		return n;
	}

	RoundRecord* Find(uint32_t roundIndex) noexcept
	{
		for (auto& r : rounds_)
			if (r.used && r.roundIndex == roundIndex)
				return &r;
		return nullptr;
	}

	RoundRecord* FindFree() noexcept
	{
		for (auto& r : rounds_)
			if (!r.used)
				return &r;
		return nullptr;
	}

	RoundRecord* OldestUsed() noexcept
	{
		RoundRecord* best = nullptr;
		for (auto& r : rounds_)
		{
			if (!r.used)
				continue;
			if (!best || r.roundIndex < best->roundIndex)
				best = &r;
		}
		return best;
	}

	void StartRecord(RoundRecord& r, uint32_t roundIndex)
	{
		ResetRecord(r);
		r.used = true;
		r.roundIndex = roundIndex;
		r.openedAtPair = pairSeq_;
		r.sets.resize(setCount_);
		// The standard profile is 240 frames/slot. Clamp the eager reserve so a malformed
		// frames= value cannot request a huge allocation up front; the vectors still grow on
		// demand if a larger round is really measured.
		const size_t reservePairs = static_cast<size_t>(std::min<uint32_t>(frames_, 4096u)) * 2u;
		for (uint32_t i = 0u; i < setCount_; ++i)
		{
			r.sets[i].stats.name = setNames_[i];
			r.sets[i].stats.realFrameMs.reserve(reservePairs);
			r.sets[i].stats.genFrameMs.reserve(reservePairs * kMaxExecsPerRealFrame);
		}
		r.passes.reserve(std::min<size_t>(setCount_, 64u) * CompletedFrameSample::kMaxCompletedPasses);
	}

	void ResetRecord(RoundRecord& r) noexcept
	{
		r.used = false;
		r.closed = false;
		r.roundIndex = 0u;
		r.openedAtPair = 0u;
		r.closedAtPair = 0u;
		r.notReadyPairs = 0u;
		r.contractViolation = false;
		r.sets.clear();
		r.passes.clear();
	}

	// Finalize the oldest closed round when it is drained, past the drain deadline, or when
	// every slot is occupied and a new round must start. Missing samples are never invented.
	void CollectReady()
	{
		while (true)
		{
			RoundRecord* oldest = OldestUsed();
			if (!oldest || !oldest->closed)
				return;
			const uint32_t accounted = SumCompleted(*oldest) + SumDiscarded(*oldest);
			const bool drained = accounted >= SumExpected(*oldest);
			const bool expired = pairSeq_ - oldest->closedAtPair >= kAbRoundDrainDeadlinePairs;
			const bool noSlot = FindFree() == nullptr;
			if (!drained && !expired && !noSlot)
				return;
			PushFinalized(*oldest);
		}
	}

	void PushFinalized(RoundRecord& rec)
	{
		const uint32_t expected = SumExpected(rec);
		const uint32_t completed = SumCompleted(rec);
		const uint32_t discarded = SumDiscarded(rec);
		const uint32_t extra = SumExtra(rec);
		const uint32_t accounted = completed + discarded;

		AbRoundOutput out{};
		out.roundIndex = rec.roundIndex;
		out.expected = expected;
		out.completed = completed;
		out.discarded = discarded;
		out.extra = extra;
		out.missing = expected > accounted ? expected - accounted : 0u;
		out.notReadyPairs = rec.notReadyPairs;
		out.incomplete = !rec.closed || out.missing > 0u || discarded > 0u || extra > 0u;
		out.contractViolation = rec.contractViolation;
		out.sets.reserve(rec.sets.size());
		for (auto& sr : rec.sets)
		{
			AbSetStats s = std::move(sr.stats);
			if (rec.contractViolation)
				++s.extra; // never present a contract-broken round as ok
			out.sets.push_back(std::move(s));
		}
		out.passes = std::move(rec.passes);
		if (ready_.size() >= kMaxPendingAbRounds)
			ready_.erase(ready_.begin());
		ready_.push_back(std::move(out));
		ResetRecord(rec);
	}

	std::array<RoundRecord, kMaxPendingAbRounds> rounds_{};
	std::vector<std::string> setNames_;
	std::vector<AbRoundOutput> ready_;
	uint32_t setCount_{ 0u };
	uint32_t frames_{ 0u };
	uint32_t epoch_{ 0u };
	uint64_t pairSeq_{ 0u };
	uint64_t droppedSamples_{ 0u };
	uint64_t droppedPairs_{ 0u };
	uint64_t droppedRounds_{ 0u };
	bool enabled_{ false };
};

// Decision helper for the atomic summary write: success is only reported when the temporary
// file opened, every byte was written, the stream flushed/closed cleanly, and the rename
// succeeded. Used by FrameGenerator; the Win32 calls themselves need a Windows build.
struct AbWriteStatus
{
	bool opened{ false };
	bool wroteAll{ false };
	bool flushed{ false };
	bool closed{ false };
	bool renamed{ false };
};

inline bool AbReadyToRename(const AbWriteStatus& s) noexcept
{
	return s.opened && s.wroteAll && s.flushed && s.closed;
}

inline bool AbWriteSucceeded(const AbWriteStatus& s) noexcept
{
	return AbReadyToRename(s) && s.renamed;
}

} // namespace xefg_ab
