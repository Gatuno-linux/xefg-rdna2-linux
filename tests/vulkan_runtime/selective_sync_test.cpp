// SPDX-License-Identifier: GPL-3.0-or-later
#include "Timing/SelectivePso.h"
#include "Timing/PrivateFenceProgress.h"
#include "MfgPort/Cuda/cuda_layers.h"
#include <cassert>
#include <thread>

int main()
{
	using namespace xefg_ab;
	assert(!SelectiveProfile(true, ""));
	assert(!SelectiveProfile(false, "hybrid7"));
	assert(!SelectiveProfile(true, "stock"));
	assert(SelectiveProfile(true, "hybrid7"));
	static_assert(kRdna2OfficialHybrid7W32Mask == 0x1C238u);
	unsigned skipped = 0;
	for (size_t i = 0; i < std::size(xefg_cuda::kLayers); ++i)
	{
		const auto& layer = xefg_cuda::kLayers[i];
		for (auto size : {layer.bytes, layer.ownBytes})
		{
			if (!size) continue;
			assert(CandidateSize(xefg_cuda::kLayers, size, false));
			const bool candidate = CandidateSize(xefg_cuda::kLayers, size, true);
			if (0x1C238u & (1u << i)) assert(candidate);
			if (!candidate) ++skipped;
		}
	}
	assert(skipped > 0);
	struct Size { unsigned bytes, ownBytes; };
	constexpr Size collision[] = {{12, 0}, {9, 0}, {8, 0}, {7, 12}};
	static_assert(CandidateSize(collision, 12, true));
	static_assert(!CandidateSize(collision, 9, true));

	using D3D12QueueFence::PrivateFenceProgress;
	for (unsigned frames : {1u, 2u})
	{
		PrivateFenceProgress progress, replacement;
		uint64_t done = 0, reads = 0;
		auto read = [&] { ++reads; return done; };
		assert(!progress.Reached(1, read));
		done = frames * 100;
		for (uint64_t i = 1; i <= done; ++i) assert(progress.Reached(i, read));
		assert(reads == 2);
		assert(!progress.Reached(done + 1, read));
		done = UINT64_MAX;
		assert(replacement.Reached(1, read));
		done = 0;
		assert(!replacement.Reached(1, read));
	}
	PrivateFenceProgress shared;
	auto worker = [&](uint64_t n) {
		for (uint64_t i = 1; i <= n; ++i) assert(shared.Reached(i, [=]{ return i; }));
	};
	std::thread a(worker, 5000), b(worker, 10000);
	a.join(); b.join();
	assert(shared.Reached(10000, []{ return 0ull; }));
	std::printf("Selective PSO: %u excluded sizes (including aliases), private fences OK\n", skipped);
}
