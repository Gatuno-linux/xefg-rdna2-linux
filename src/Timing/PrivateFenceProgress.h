// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <atomic>
#include <cstdint>

namespace D3D12QueueFence
{
// Only for a single, privately owned, strictly increasing queue timeline.
// Never transfer this watermark to another fence, even on the same queue.
class PrivateFenceProgress
{
	std::atomic<uint64_t> completed{0};
public:
	template<class Read>
	bool Reached(uint64_t target, Read read) noexcept
	{
		auto known = completed.load(std::memory_order_relaxed);
		if (known >= target)
			return true;
		const auto done = read();
		// Device removal releases deferred resources, but is not progress.
		if (done == UINT64_MAX)
			return true;
		while (known < done && !completed.compare_exchange_weak(
			known, done, std::memory_order_relaxed)) {}
		return done >= target;
	}
};
}
