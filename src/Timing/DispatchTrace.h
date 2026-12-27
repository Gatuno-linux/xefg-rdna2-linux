// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "AbPolicy.h"

namespace xefg_ab
{
// Telemetry only. Never feed a composite mask back into shader selection.
struct TripletTrace
{
	struct Sample
	{
		uint32_t mask, fallback, rejected, missing;
		bool success;
		bool operator==(const Sample&) const = default;
		bool Clean() const noexcept { return success && !fallback && !rejected && !missing; }
	};
	struct Decision { bool emit, observed; };
	uintptr_t context{};
	Sample previous[2]{};
	bool seen[2]{}, pending{}, firstFull{}, firstChanged{}, previousObserved{};

	Decision Observe(uintptr_t key, uint32_t index, Sample sample, bool transition) noexcept
	{
		if (!key || index < 1 || index > 2)
		{
			*this = {};
			return {true, false};
		}
		if (transition || key != context)
		{
			*this = {};
			context = key;
		}
		const auto i = index - 1;
		const bool changed = !seen[i] || !(previous[i] == sample);
		seen[i] = true;
		previous[i] = sample;
		if (index == 1)
		{
			firstChanged = changed || pending;
			pending = true;
			firstFull = sample.Clean() && sample.mask == kRdna2OfficialHybrid7W32Mask;
			return {firstChanged, false};
		}
		// Layers 15–17 are flow kernels. The observed second pass may omit all three.
		constexpr auto continuation = kRdna2OfficialHybrid7W32Mask & ~0x1C000u;
		const bool observed = pending && firstFull && sample.Clean() &&
			(sample.mask == continuation || sample.mask == kRdna2OfficialHybrid7W32Mask);
		const bool emit = changed || firstChanged || observed != previousObserved;
		previousObserved = observed;
		firstChanged = pending = false;
		return {emit, observed};
	}
};
}
