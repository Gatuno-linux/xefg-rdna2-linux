// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "AbPolicy.h"
namespace xefg_ab
{
inline bool SelectiveProfile(bool official, std::string_view explicitProfile) noexcept
{
	return official && (explicitProfile == "hybrid7" || explicitProfile == "hybrid7-experimental");
}

// A size may occur in several layers. Only the digest can authorize an override.
template<class Layer, size_t N>
constexpr bool CandidateSize(const Layer (&layers)[N], size_t bytes, bool selective) noexcept
{
	static_assert(N <= 32);
	for (size_t i = 0; i < N; ++i)
	{
		if (selective && !(kRdna2OfficialHybrid7W32Mask & (1u << i)))
			continue;
		if (bytes == layers[i].bytes || (layers[i].ownBytes && bytes == layers[i].ownBytes))
			return true;
	}
	return false;
}
}
